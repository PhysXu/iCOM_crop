"""运行方式（在项目目录） python -m unittest discover -s tests"""
import builtins
import io as streams
import itertools
import json
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import PropertyMock, patch

import h5py
import numpy as np

import icom_io as io


class DataIOTest(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.folder = Path(td.name)
        self.path = self.folder / "扫描.npy"
        self.a = np.arange(5 * 7 * 2 * 3, dtype=">u2").reshape(5, 7, 2, 3)
        self.roi = (2, 1, 7, 4)
        self.crop = self.a[1:4, 2:7]
        np.save(self.path, self.a)

    def assertSame(self, x, y):
        self.assertEqual(x.shape, y.shape)
        self.assertEqual(x.dtype, y.dtype)
        self.assertEqual(x.tobytes(), y.tobytes())

    def test_all_axis_orders(self):
        for order in itertools.permutations("YXyx"):
            axes = "".join(order)
            with self.subTest(axes=axes):
                perm = ["YXyx".index(a) for a in order]
                np.save(self.path, np.asfortranarray(self.a.transpose(perm)))
                with io.Source(self.path, axes=axes) as src:
                    self.assertEqual(src.shape, self.a.shape)
                    self.assertSame(src.read(1, 4, 2, 7), self.crop)

    def test_streaming(self):
        # 强制分别测试每块不足一行、恰好两行、全部扫描行三种情形。
        for frames in (2, 10, 100):
            for ext in (".npy", ".h5"):
                dst = self.folder / f"导出{ext}"
                np.save(self.path, self.a.transpose(2, 0, 3, 1))
                steps = []
                meta = {"scan_x_A": 0.5, "scan_y_A": 0.4,
                        "angle_mrad_per_px": 0.1, "defocus_nm": -50}
                with io.Source(self.path, axes="yYxX") as src:
                    with patch.object(io, "_BLOCK_BYTES", self.a[0, 0].nbytes * frames):
                        io.save_crop(src, dst, self.roi, meta, progress=steps.append)
                self.assertEqual(steps[-1], 1.0)
                self.assertTrue(all(0 < x <= 1 for x in steps))
                self.assertEqual(sorted(set(steps)), steps)
                with io.Source(dst) as src:
                    self.assertSame(src.read(0, 3, 0, 5), self.crop)
                    self.assertFalse(hasattr(src, "calibration"))
                if ext == ".h5":
                    with h5py.File(dst, "r") as h5:
                        attrs = h5["data"].attrs
                        self.assertEqual(attrs["axes"], "YXyx")
                        self.assertEqual(tuple(attrs["roi_xyxy"]), self.roi)
                        self.assertEqual(json.loads(attrs["metadata_json"]), meta)

    def test_hdf5_selection_ignores_attributes(self):
        p = self.path.with_suffix(".hspy")
        with h5py.File(p, "w") as h5:
            h5.create_dataset("empty", shape=(0, 7, 2, 3), dtype="f4")
            h5.create_dataset("null", dtype="i4")
            h5.create_dataset("complex", shape=self.a.shape, dtype=np.complex64)
            h5.create_dataset("reconstruction", data=self.a[:, :, 0, 0])
            h5.create_dataset("other", data=self.a)
            data = h5.create_dataset("exp/data", data=self.a.transpose(1, 0, 2, 3))
            data.attrs.update(scan_x_A=7.5, scan_y_A=15, angle_mrad_per_px=100)
            for i, (unit, scale) in enumerate([("nm", .12), ("pm", 50),
                                                ("mrad", .3), ("rad", .0003)]):
                h5.create_group(f"exp/axis-{i}").attrs.update(units=unit, scale=scale)
        with ExitStack() as guards:
            for cls in (h5py.Group, h5py.Dataset):
                guards.enter_context(patch.object(
                    cls, "attrs", new_callable=PropertyMock,
                    side_effect=AssertionError("读取了输入文件的 HDF5 属性")))
            self.assertEqual([k for k, _, _ in io.list_datasets(p)], ["/exp/data", "/other"])
            with self.assertRaises(ValueError), io.Source(p):
                pass
            with io.Source(p, dataset="/exp/data", axes="XYyx") as src:
                self.assertFalse(hasattr(src, "calibration"))
                self.assertSame(src.read(1, 4, 2, 7), self.crop)
                io.save_crop(src, self.folder / "result.npy", self.roi)
        self.assertSame(np.load(self.folder / "result.npy"), self.crop)

    def test_no_neighbouring_file_probes(self):
        p = self.folder / "Spectrum-Image-EELS-Image-test-scan.npy"
        ref = self.folder / "Spectrum-Image-HAADF-test-scan.npy"
        np.save(p, self.a)
        np.save(ref, np.ones(self.a.shape[:2]))
        for path in (p, ref):
            path.with_suffix(".json").write_text(json.dumps({
                "metadata": {"scan": {"scan_id": "scan1"}},
                "spatial_calibrations": [{"scale": 0.123, "units": "nm"}] * 4
            }))

        def guard(func):
            def checked(path, *args, **kwargs):
                if isinstance(path, (str, bytes, os.PathLike)):
                    target = Path(os.fsdecode(path))
                    if target.parent == self.folder and target != p:
                        self.fail(f"探测了未指定的文件 {target.name}")
                    if target == self.folder and func in (listdir, scandir):
                        self.fail("扫描了文件所在的目录")
                return func(path, *args, **kwargs)
            return checked

        listdir, scandir = os.listdir, os.scandir
        with ExitStack() as guards:
            for obj, names in ((builtins, ["open"]), (streams, ["open"]),
                               (os, ["open", "stat", "listdir", "scandir"]),
                               (Path, ["is_file", "exists"])):
                for name in names:
                    guards.enter_context(patch.object(obj, name, guard(getattr(obj, name))))
            with io.Source(p) as src:
                self.assertFalse(hasattr(src, "calibration"))
                self.assertSame(src.read(1, 4, 2, 7), self.crop)

    def test_byte_exact_nonfinite_and_permuted_axes(self):
        # 保留不同 NaN 的符号和载荷、正负无穷、负零以及负强度。
        for order in (">", "<"):
            a = self.a.astype(order + "f4")
            a.view(order + "u4")[1, 2] = [[0x7fc000ab, 0xffc01234, 0x7f800000],
                                         [0xff800000, 0x80000000, 0xc2480000]]
            stored = a.transpose(3, 1, 0, 2)
            h5_path = self.folder / "input.h5"
            np.save(self.path, np.asfortranarray(stored))
            with h5py.File(h5_path, "w") as h5:
                h5.create_dataset("data", data=stored)
            for source in (self.path, h5_path):
                for ext in (".npy", ".h5"):
                    out = self.folder / f"result{ext}"
                    with self.subTest(order=order, src=source.suffix, dst=ext):
                        with io.Source(source, axes="xXYy") as src:
                            with patch.object(io, "_BLOCK_BYTES", 1):
                                io.save_crop(src, out, self.roi)
                        if ext == ".npy":
                            actual = np.load(out, allow_pickle=False)
                        else:
                            with h5py.File(out, "r") as h5:
                                actual = h5["data"][:]
                        self.assertSame(actual, a[1:4, 2:7])

    def test_raw(self):
        p = self.path.with_suffix(".raw")
        a = self.a.transpose(1, 0, 3, 2)
        frames = [frame.tobytes() for row in a for frame in row]
        for trailer in (b"", b"end"):
            p.write_bytes(b"abc" + b"end".join(frames) + trailer)
            with io.Source(p, axes="XYxy", raw_shape=a.shape, raw_dtype=a.dtype,
                           offset=3, frame_gap=3) as src:
                self.assertSame(src.read(1, 4, 2, 7), self.crop)
            with self.assertRaises(ValueError), io.Source(p, raw_shape=a.shape):
                pass

    def test_reject_invalid_inputs(self):
        with self.assertRaises(ValueError), io.Source(self.path, axes="YXxx"):
            pass
        with io.Source(self.path) as src:
            for roi in [(-1, 0, 1, 1), (1, 1, 1, 1), (0, 0, 8, 5)]:
                with self.assertRaises(ValueError):
                    io.save_crop(src, self.folder / "bad.h5", roi)
        for a in [self.a[0], self.a.astype(complex)]:
            np.save(self.path, a)
            with self.assertRaises(ValueError), io.Source(self.path):
                pass

    def test_cancel_preserves_existing_dest_and_source(self):
        alias = self.folder / "alias.npy"
        os.link(self.path, alias)
        with io.Source(self.path) as src:
            for path in (self.path, alias):
                with self.assertRaises(ValueError):
                    io.save_crop(src, path, self.roi)
            for ext in (".hdf5", ".npy"):
                dest = self.folder / f"target{ext}"
                dest.write_bytes(b"original")
                steps = []
                with patch.object(io, "_BLOCK_BYTES", 1), self.assertRaises(InterruptedError):
                    io.save_crop(src, dest, self.roi, progress=steps.append,
                                 cancel=lambda: bool(steps))
                self.assertTrue(0 < steps[-1] < 1)
                self.assertEqual(dest.read_bytes(), b"original")
                self.assertFalse(list(self.folder.glob(".icom-*")))
        self.assertSame(np.load(self.path), self.a)
