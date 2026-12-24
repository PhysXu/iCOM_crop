"""Intensity-only plane grouping; generated arrays contain no acquisition data."""
from itertools import permutations
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, PropertyMock

import h5py
import numpy as np

from icom_axes import detect_axes
from icom_io import Source


def _stack(shape=(20, 20, 20, 20), radius=4., raster=False):
    h, w, m, n = shape
    rng = np.random.default_rng(513)
    i, j = np.ogrid[:m, :n]
    d = np.hypot(i-(m-1)/2, j-(n-1)/2)
    pattern = 2 + 160/(1 + np.exp((d-radius)*3))
    dose = rng.normal(1, .003, (h, w))
    if raster:
        dose += rng.normal(0, .025, (h, 1))
    return (dose[:, :, None, None]*pattern).astype("f4")


class AxisTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.npy"

    def detect(self, values, **kwargs):
        np.save(self.path, values)
        with Source(self.path, axes="xyXY") as src:
            result = detect_axes(src, **kwargs)
            self.assertEqual(src.axes, "xyXY")
            self.assertEqual(src.stored.shape, values.shape)
        cvs = [c.cv for c in result.candidates]
        self.assertEqual(len(cvs), 6)
        self.assertEqual(cvs, sorted(cvs))
        return result

    def test_equal_axes_all_24_permutations(self):
        values = _stack()
        for p in permutations(range(4)):
            with self.subTest(order=p):
                r = self.detect(values.transpose(p))
                scan = tuple(i for i in range(4) if p[i] < 2)
                det = tuple(i for i in range(4) if p[i] >= 2)
                self.assertTrue(r.confident)
                self.assertEqual(r.candidates[0].scan, scan)
                self.assertEqual(r.candidates[0].detector, det)
                self.assertAlmostEqual(r.candidates[0].radius, 4., delta=.2)
                self.assertEqual(tuple(r.axes[i] for i in scan+det), tuple("YXyx"))
                self.assertIsNone(r.fast_axis)

    def test_interleaved_sampling_and_fast_axis_only_a_hint(self):
        values = _stack((64, 64, 48, 48), 9, raster=True)
        for p, order in [((1, 2, 0, 3), "YyXx"), ((2, 3, 1, 0), "yxYX")]:
            with self.subTest(order=p):
                progress = []
                r = self.detect(values.transpose(p).copy(), progress=progress.append)
                self.assertTrue(r.confident)
                self.assertEqual(r.axes, order)
                self.assertEqual(r.fast_axis, p.index(1))
                self.assertEqual(progress, sorted(set(progress)))
                self.assertEqual(progress[-1], 1.)
                self.assertAlmostEqual(r.candidates[0].radius, 9., delta=.2)

    def test_chunked_hdf5_disregards_attributes(self):
        path = self.path.with_suffix(".h5")
        data = _stack((50, 54, 35, 40), 5, raster=True).transpose(2, 0, 3, 1)
        with h5py.File(path, "w") as h:
            d = h.create_dataset("d", data=data, chunks=(35, 5, 40, 6))
            d.attrs["axes"] = "YXyx"
        with patch.object(h5py.Dataset, "attrs", new_callable=PropertyMock,
                          side_effect=AssertionError("read metadata")):
            with Source(path, dataset="/d") as src:
                r = detect_axes(src)
        self.assertTrue(r.confident)
        self.assertEqual(r.axes, "yYxX")
        self.assertEqual(r.fast_axis, 3)

    def test_padded_raw_never_reassigns_frame_axes(self):
        path = self.path.with_suffix(".raw")
        a = _stack().astype(">f4")
        for data, expected in [(a, True), (a.transpose(2, 3, 0, 1), False)]:
            with path.open("wb") as stream:
                for frame in data.reshape(-1, 20, 20):
                    stream.write(frame.tobytes() + b"tail")
            with Source(path, axes="XYxy", raw_shape=a.shape,
                        raw_dtype=a.dtype, frame_gap=4) as src:
                result = detect_axes(src)
            self.assertEqual(result.confident, expected)
            self.assertEqual(result.axes, "YXyx")
            self.assertIsNone(result.fast_axis)

    def test_nonfinite_and_negative_values_leave_input_intact(self):
        a = _stack()
        a[0, 0, 0, :4] = [np.nan, np.inf, -np.inf, -1]
        self.assertTrue(self.detect(a).confident)
        self.assertEqual(np.load(self.path).tobytes(), a.tobytes())

    def test_no_disk_or_unstable_dose_abstains(self):
        values = _stack()
        bad_dose = values.copy()
        bad_dose[:10] *= .1
        for a in (values*0, np.ones_like(values), np.full_like(values, np.nan),
                  np.random.default_rng(1).random(values.shape),
                  bad_dose, values[:1], values * values.transpose(2, 3, 0, 1)):
            r = self.detect(a.transpose(2, 3, 0, 1))
            self.assertFalse(r.confident)
            self.assertIsNone(r.fast_axis)
            self.assertEqual(r.axes, "YXyx")

    def test_cancel_before_and_during_read(self):
        events = []
        with self.assertRaises(InterruptedError):
            self.detect(_stack(), cancel=lambda: True)
        with self.assertRaises(InterruptedError):
            self.detect(_stack(), progress=events.append, cancel=lambda: any(events))
        self.assertLess(events[-1], 1.)


if __name__ == "__main__":
    unittest.main()
