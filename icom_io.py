"""4D-STEM 分块读写。内存中统一使用 (scan_y, scan_x, q_y, q_x)。"""
from __future__ import annotations

import json
import math
import operator
import os
import tempfile
from contextlib import ExitStack
from pathlib import Path

import h5py
import numpy as np


_AXES = "YXyx"
_BLOCK_BYTES = 32 * 1024**2
_CAL_KEYS = ("scan_x_A", "scan_y_A", "angle_mrad_per_px")
_LENGTH_A = {"Å": 1, "Å": 1, "angstrom": 1, "nm": 10, "pm": 0.01,
             "µm": 1e4, "μm": 1e4, "um": 1e4, "m": 1e10}


def _is_cube(obj):
    try:
        return (obj.shape is not None and len(obj.shape) == 4
                and min(obj.shape) > 0 and obj.dtype.kind in "buif")
    except (AttributeError, TypeError, ValueError, OSError):
        return False


def list_datasets(path):
    """列出 HDF5 中的四维实数数组，形状按文件中原始轴序。"""
    result = []

    def visit(name, obj):
        if isinstance(obj, h5py.Dataset) and _is_cube(obj):
            result.append((obj.name, obj.shape, obj.dtype))

    with h5py.File(path, "r") as f:
        f.visititems(visit)
    return result


def _positive(value):
    try:
        value = float(value)
        if math.isfinite(value) and value > 0:
            return value
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def _nion_sidecar(path):
    """仅解析邻近同名的常规小文件，标定缺失时不影响读取 NPY。"""
    sidecar = Path(path).with_suffix(".json")
    limit = 2 * 1024**2
    try:
        if not sidecar.is_file() or sidecar.stat().st_size > limit:
            return {}
        with sidecar.open("rb") as stream:
            data = stream.read(limit + 1)
        obj = json.loads(data) if len(data) <= limit else None
        return obj if isinstance(obj, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def _nested(obj, *keys):
    for key in keys:
        obj = obj.get(key) if isinstance(obj, dict) else None
    return obj


def _nion_calibration(info, axes):
    result = {}
    spatial = info.get("spatial_calibrations")
    if isinstance(spatial, list) and len(spatial) == 4:
        for axis in "XY":
            item = spatial[axes.index(axis)]
            unit = _LENGTH_A.get(str(_nested(item, "units")).strip())
            raw_scale = _nested(item, "scale")
            scale = _positive(raw_scale) if type(raw_scale) in (float, int) else None
            if unit and scale and math.isfinite(scale * unit):
                result[f"scan_{axis.lower()}_A"] = scale * unit
    ronch = _nested(info, "metadata", "hardware_source", "ImageRonchigram")
    for field, key, factor in (("C10", "defocus_nm", -1e9), ("probe_ha", "semiangle_mrad", 1e3)):
        value = _nested(ronch, field)
        if type(value) in (float, int):
            try:
                scaled = value * factor
            except OverflowError:
                continue
            if math.isfinite(scaled) and (field == "C10" or scaled > 0):
                result[key] = scaled
    return result


def find_haadf(source):
    """配对 Nion Swift 同目录、同前后缀、同 scan_id 的原始 HAADF 图。"""
    if not getattr(source, "_scan_id", None) or source.axes != _AXES:
        return None
    path = Path(source.path)
    if path.suffix.lower() != ".npy" or "EELS-Image" not in path.stem:
        return None
    other = path.with_name(path.name.replace("EELS-Image", "HAADF", 1))
    if _nested(_nion_sidecar(other), "metadata", "scan", "scan_id") != source._scan_id:
        return None
    try:
        if other.is_file():
            ref = np.load(other, mmap_mode="r", allow_pickle=False)
            if isinstance(ref, np.ndarray) and ref.shape == source.shape[:2] and ref.dtype.kind in "buif":
                return str(other)
    except (OSError, ValueError, TypeError, EOFError, OverflowError):
        pass
    return None


def _calibration(data, axes):
    # 显式单位优先。只识别 HyperSpy 的等间距轴，不把 1/Å 当成角度。
    result = {}
    for key in _CAL_KEYS:
        value = _positive(data.attrs.get(key))
        if value is not None:
            result[key] = value
    angles = {"mrad": 1, "rad": 1000, "µrad": 0.001, "μrad": 0.001}
    scales = {}
    for i, axis in enumerate(axes):
        group = data.parent.get(f"axis-{i}")
        if not isinstance(group, h5py.Group):
            continue
        attrs = group.attrs
        if attrs.get("_type", "UniformDataAxis") != "UniformDataAxis":
            continue
        scale = _positive(attrs.get("scale"))
        units = attrs.get("units")
        if isinstance(units, bytes):
            units = units.decode("utf-8", "replace")
        factor = (_LENGTH_A if axis.isupper() else angles).get(str(units).strip())
        if scale and factor:
            scales[axis] = scale * factor
    for axis in "XY":
        if axis in scales:
            result.setdefault(f"scan_{axis.lower()}_A", scales[axis])
    if "x" in scales and "y" in scales and math.isclose(scales["x"], scales["y"]):
        result.setdefault("angle_mrad_per_px", scales["x"])
    return result


def _raw_array(path, shape, dtype, offset, gap, axes):
    shape = tuple(map(operator.index, shape))
    offset, gap = operator.index(offset), operator.index(gap)
    dtype = np.dtype(dtype)
    if len(shape) != 4 or min(shape) < 1 or dtype.kind not in "buif":
        raise ValueError("RAW 需要四个正整数维度和实数类型。")
    if offset < 0 or gap < 0:
        raise ValueError("文件头和帧尾的字节数不能为负。")
    if gap and set(axes[:2]) != {"Y", "X"}:
        raise ValueError("有帧尾时，RAW 存储顺序的前两轴必须为扫描轴。")
    item = dtype.itemsize
    stride = shape[2] * shape[3] * item + gap
    expected = offset + shape[0] * shape[1] * stride
    actual = os.path.getsize(path)
    if actual not in {expected, expected - gap}:
        raise ValueError(f"RAW 文件为 {actual:,} 字节，按所填参数应为 {expected:,} 字节。"
                         "请核对维度、类型和文件头、帧尾大小。")
    buffer = np.memmap(path, mode="r", dtype=np.uint8, offset=offset)
    strides = (shape[1] * stride, stride, shape[3] * item, item)
    return np.ndarray(shape, dtype=dtype, buffer=buffer, strides=strides)


def _bounds(roi, shape):
    x0, y0, x1, y1 = map(operator.index, roi)
    if not (0 <= x0 < x1 <= shape[1] and 0 <= y0 < y1 <= shape[0]):
        raise ValueError("裁剪区必须有正的宽和高，并位于扫描范围内。")
    return x0, y0, x1, y1


class Source:
    """只读数据源，须在 with 中使用。axes 按文件中从第 0 到第 3 轴标记。"""

    def __init__(self, path, dataset=None, axes="YXyx", raw_shape=None,
                 raw_dtype="<f4", offset=0, frame_gap=0):
        if sorted(axes) != sorted(_AXES):
            raise ValueError("轴序须各包含一次 Y、X（扫描）和 y、x（衍射）。")
        self.path = os.fspath(path)
        self.dataset = dataset
        self.axes = axes
        self._perm = tuple(axes.index(a) for a in _AXES)
        self._raw = (raw_shape, raw_dtype, offset, frame_gap)
        self._data = self._h5 = None

    def __enter__(self):
        if self._data is not None:
            raise RuntimeError("数据源已打开。")
        self.calibration = {}
        self._scan_id = None
        try:
            if self._raw[0] is not None:
                data = _raw_array(self.path, *self._raw, self.axes)
            elif Path(self.path).suffix.lower() == ".npy":
                data = np.load(self.path, mmap_mode="r", allow_pickle=False)
                info = _nion_sidecar(self.path)
                self.calibration = _nion_calibration(info, self.axes)
                scan_id = _nested(info, "metadata", "scan", "scan_id")
                if isinstance(scan_id, str) and scan_id.strip():
                    self._scan_id = scan_id
            elif h5py.is_hdf5(self.path):
                if not self.dataset:
                    choices = list_datasets(self.path)
                    if not choices:
                        raise ValueError("文件中没有可用的四维实数数据集。")
                    if len(choices) > 1:
                        raise ValueError("文件中有多个四维数组，请先选择数据集。")
                    self.dataset = choices[0][0]
                self._h5 = h5py.File(self.path, "r")
                data = self._h5.get(self.dataset)
                if not isinstance(data, h5py.Dataset):
                    raise ValueError("未找到选择的 HDF5 数据集。")
                self.dataset = data.name
                self.calibration = _calibration(data, self.axes)
            else:
                raise ValueError("无法识别文件。请为 RAW 数据指定形状和类型。")
            if not _is_cube(data):
                raise ValueError("请输入非空的四维实数数组。")
            self.shape = tuple(data.shape[i] for i in self._perm)
            self.dtype = data.dtype
            self._data = data
            return self
        except BaseException:
            self.close()
            raise

    def close(self):
        self._data = None
        if self._h5 is not None:
            self._h5.close()
            self._h5 = None

    def __exit__(self, *args):
        self.close()

    def read(self, y0, y1, x0, x1):
        """读取半开区间，保留全部衍射像素、数据类型和原值。"""
        if self._data is None:
            raise RuntimeError("数据源未打开。")
        x0, y0, x1, y1 = _bounds((x0, y0, x1, y1), self.shape)
        slices = {"Y": slice(y0, y1), "X": slice(x0, x1)}
        index = tuple(slices.get(a, slice(None)) for a in self.axes)
        return self._data[index].transpose(self._perm)


def _check_cancel(cancel):
    if cancel is not None and cancel():
        raise InterruptedError("已取消保存。")


def save_crop(source, path, roi, metadata=None, progress=None, cancel=None):
    """流式导出原始数据。临时文件与目标同目录，成功后以原子替换提交。"""
    path = Path(path)
    original = Path(source.path)
    if (original.resolve() == path.resolve()
            or (path.exists() and path.samefile(original))):
        raise ValueError("不能覆盖原始数据，请另选保存路径。")
    suffix = path.suffix.lower()
    if suffix not in (".h5", ".hdf5", ".npy"):
        raise ValueError("请使用 .npy、.h5 或 .hdf5 扩展名。")
    x0, y0, x1, y1 = _bounds(roi, source.shape)
    width, height = x1 - x0, y1 - y0
    shape = (height, width, *source.shape[2:])
    frames = max(1, _BLOCK_BYTES // (math.prod(shape[2:]) * source.dtype.itemsize))
    rows = max(1, frames // width)
    _check_cancel(cancel)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".icom-", delete=False) as f:
        tmp = Path(f.name)
    try:
        with ExitStack() as stack:
            if suffix == ".npy":
                # 逐块写入，避免对目标文件做大型内存映射。
                stream = stack.enter_context(tmp.open("wb"))
                np.lib.format.write_array_header_1_0(
                    stream, dict(descr=source.dtype.str, shape=shape, fortran_order=False))
            else:
                h5 = stack.enter_context(h5py.File(tmp, "w"))
                out = h5.create_dataset("data", shape=shape, dtype=source.dtype)
                meta = {**source.calibration, **(metadata or {})}
                out.attrs.update(axes=_AXES, source_file=original.name,
                                 source_axes=source.axes, roi_xyxy=(x0, y0, x1, y1),
                                 metadata_json=json.dumps(meta, ensure_ascii=False))
                if source.dataset:
                    out.attrs["source_dataset"] = source.dataset
                for key in _CAL_KEYS:
                    if key in meta and _positive(meta[key]) is not None:
                        out.attrs[key] = float(meta[key])
            done = 0
            for y in range(0, height, rows):
                end_y = min(height, y + rows)
                for x in range(0, width, frames):
                    _check_cancel(cancel)
                    end_x = min(width, x + frames)
                    block = source.read(y0 + y, y0 + end_y, x0 + x, x0 + end_x)
                    if suffix == ".npy":
                        stream.write(memoryview(np.ascontiguousarray(block)).cast("B"))
                    else:
                        out[y:end_y, x:end_x] = block
                    done += (end_y - y) * (end_x - x)
                    if progress is not None:
                        progress(done / (width * height))
                    del block
        _check_cancel(cancel)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
