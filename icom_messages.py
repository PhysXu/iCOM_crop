"""English display text for diagnostics. Backend records stay in their original form."""
from __future__ import annotations

import re


_DETECTORS = {
    "虚拟 ADF": "Virtual ADF",
    "ADF 内环": "Inner ADF",
    "ADF 外环": "Outer ADF",
    "虚拟 BF": "Virtual BF",
    "Bragg 暗场": "Bragg dark field",
    "未补偿 iCOM": "Uncorrected iCOM",
    "内环": "Inner",
    "外环": "Outer",
}

_READ_FAILURE = "文件读取失败，请检查文件格式和读取权限。"
_NO_CORRECTION = "离焦未定，未应用补偿。"
_MESSAGES = {
    **_DETECTORS,
    # Import, data access and export
    "未找到文件，请检查路径和读取权限。":
        "File not found. Check the path and read permissions.",
    _READ_FAILURE: "Could not read the file. Check the format and read permissions.",
    "无法识别该文件。请选择 .npy、HDF5 格式文件或 .raw、.bin、.dat。":
        "Unknown file format. Choose a .npy, HDF5, .raw, .bin or .dat file.",
    "RAW 需要四个正整数维度和实数类型。":
        "Enter four positive integer dimensions and a real data type for the RAW file.",
    "文件头和帧尾的字节数不能为负。":
        "File header and frame trailer sizes must be nonnegative.",
    "有帧尾时，RAW 存储顺序的前两轴必须为扫描轴。":
        "For RAW files with frame trailers, the first two axes must be the scan axes.",
    "包含帧尾时，前两轴须是扫描轴 Y 和 X。":
        "With frame trailers, the first two axes must be the scan axes Y and X.",
    "文件大小匹配。请确认各轴顺序及尺寸。":
        "File size matches. Check the axis order and dimensions.",
    "裁剪区必须有正的宽和高，并位于扫描范围内。":
        "The crop must lie within the scan and have positive width and height.",
    "轴序须各包含一次 Y、X（扫描）和 y、x（衍射）。":
        "Include each axis once. Y and X are scan axes, y and x are diffraction axes.",
    "数据源已打开。": "The data source is already open.",
    "数据源未打开。": "Open a data source first.",
    "文件中没有可用的四维实数数据集。":
        "The file contains no usable 4D dataset of real numbers.",
    "文件中有多个四维数组，请先选择数据集。":
        "This file contains multiple 4D arrays. Select a dataset first.",
    "未找到选择的 HDF5 数据集。": "Could not find the selected HDF5 dataset.",
    "无法识别文件。请为 RAW 数据指定形状和类型。":
        "Unknown file format. For RAW data, specify the shape and data type.",
    "请输入非空的四维实数数组。": "Select a nonempty 4D array of real numbers.",
    "已取消保存。": "Save canceled.",
    "不能覆盖原始数据，请另选保存路径。":
        "Choose a different output path to protect the original data.",
    "请使用 .npy、.h5 或 .hdf5 扩展名。": "Use a .npy, .h5 or .hdf5 extension.",

    # Calibration and iCOM reconstruction
    "实验参数须为非负有限数值，0 表示未填写。":
        "Enter finite, nonnegative experimental parameters. Use 0 for an unknown value.",
    "剪切量须为有限数值。": "Enter a finite shear value.",
    "离焦量须为有限数值。": "Enter a finite defocus value.",
    "换算离焦量需要填写扫描步长、会聚半角和明场盘半径。":
        "To convert defocus, enter the scan step, convergence semi-angle and bright-field disk radius.",
    "请输入有限数值。": "Enter finite values.",
    "衍射中心必须在探测器范围内。": "The diffraction center must lie inside the detector.",
    "积分半径不能为负，扫描像素纵横比必须为正。":
        "Use a nonnegative integration radius and a positive scan pixel aspect ratio.",
    "计算已取消。": "Calculation canceled.",
    "积分区域内没有衍射像素，请增大半径。":
        "No detector pixels fall inside the integration area. Increase the radius.",
    "最大补偿位移达到或超过扫描视场。请检查单位、离焦量或缩小积分半径。":
        "The largest shift reaches or exceeds the scan field of view. "
        "Check the units and defocus, or reduce the integration radius.",
    "所选衍射范围没有正强度信号。请核对轴顺序、中心和积分半径。":
        "The selected detector region has no positive intensity. "
        "Check the axis order, center and integration radius.",
    "估角至少需要 4 × 4 个扫描点。":
        "Angle estimation requires at least 4 × 4 scan positions.",
    "方向性太弱，无法稳定估角。请检查数据与衍射积分区域。":
        "The directional signal is too weak for a reliable angle. Check the data and integration area.",
    "需要非空的二维平均衍射图。": "Provide a nonempty 2D mean diffraction pattern.",
    "未知的处理模式。": "Unknown processing mode.",

    # Orientation and 180° ambiguity
    "手动设置方向": "Direction set manually",
    "已手动选择另一支": "Opposite branch selected manually",
    "方向性不足，角度未定": "Weak directional signal. Angle undetermined",
    "参考方向冲突": "Reference directions disagree",
    "参考信号不足": "Weak reference signal",
    "参考方向冲突，方向与离焦符号未定":
        "References disagree. Direction and defocus sign undetermined",
    "参考信号不足，方向与离焦符号未定":
        "Weak reference signal. Direction and defocus sign undetermined",
    "虚拟 ADF 双环证据不足，方向与离焦符号未定":
        "Insufficient evidence from the two ADF rings. Direction and defocus sign undetermined",
    "虚拟 ADF 双环方向冲突，方向与离焦符号未定":
        "The two ADF rings disagree. Direction and defocus sign undetermined",
    "虚拟 ADF 证据不足，方向与离焦符号未定":
        "Insufficient virtual ADF signal. Direction and defocus sign undetermined",
    "两个 ADF 环未能一致确定方向，离焦符号未定。":
        "The two ADF rings did not establish a consistent direction. The defocus sign is undetermined.",

    # Joint fit and NBED validation
    _NO_CORRECTION: "Defocus undetermined. No correction applied.",
    "未识别明场盘，请指定中心和盘半径后重新拟合。":
        "No bright-field disk detected. Set the center and disk radius, then fit again.",
    "主拟合": "Main fit",
    "缩小积分半径": "Reduced-radius fit",
    "明场盘内相邻探测像素不足，请检查中心、盘半径和积分区。":
        "Too few adjacent detector pixels in the bright-field disk. "
        "Check the center, disk radius and integration area.",
    "联合拟合需要至少 32 × 32 个扫描点。":
        "Joint fitting requires at least 32 × 32 scan positions.",
    "未识别明场盘，请先指定有效积分半径。":
        "No bright-field disk detected. Set a valid integration radius first.",
    "可用扫描频率太少。": "Too few usable spatial frequencies in the scan.",
    "COM 旋度对角度不敏感，无法可靠拟合。请检查积分范围及镜像。":
        "The COM curl varies too little with angle for a reliable fit. "
        "Check the integration area and mirror setting.",
    "无法检测到稳定的邻像素视差。":
        "No stable parallax detected between adjacent detector pixels.",
    "重构曲线无明确内部峰值，结果未应用。请检查明场盘和扫描轴序。":
        "The reconstruction curve has no clear interior peak. No correction applied. "
        "Check the bright-field disk and scan axis order.",
    "视差过弱，近焦曲线也没有稳定的中心峰，请核对积分区域。":
        "Parallax is weak and the near-focus curve has no stable central peak. "
        "Check the integration area.",
    "重构曲线存在相近的多个峰，无法可靠确定离焦补偿。":
        "Several peaks have similar scores. The defocus estimate is unreliable.",
    "衍射数据中没有可用于拟合的结构信号。":
        "The diffraction data show too little structure for fitting.",
    "相邻视图相位可能缠绕或不符合单一离焦模型。":
        "Phase differences between adjacent views may wrap or deviate from a single-defocus model.",
    "视差弱且 COM 方向性不足，未应用离焦补偿。":
        "Parallax and COM directionality are weak. No defocus correction applied.",
    "有效结构近似单向，无法同时区分旋转与镜像。":
        "The structure is nearly one-dimensional. Rotation and reflection are ambiguous.",
    "相邻明场视图的相干信号不足，离焦不可辨。":
        "Adjacent bright-field views lack sufficient coherence to determine defocus.",
    "明场盘内缺少随扫描变化的结构信号。":
        "The bright-field disk shows too little structure that varies with scan position.",
    "最小旋度角不稳定，请检查镜像与扫描轴序。":
        "The minimum-curl angle is unstable. Check the mirror setting and scan axis order.",
    "未检出足够视差，无法区分近焦与弱信号。":
        "Too little parallax to distinguish near focus from a weak signal.",
    "相邻相位可能缠绕或补偿位移过大。":
        "Phase differences may wrap, or the correction shift may be too large.",
    "相邻视图的相位差与单一离焦模型不一致。":
        "Phase differences between adjacent views disagree with a single-defocus model.",
    "正反镜像拟合同样显著，无法可靠定角。":
        "Both mirror settings fit equally well. The angle is uncertain.",
    "补偿峰接近零位移，未检出可分辨的离焦。":
        "The peak is near zero shift. No measurable defocus detected.",
    "离焦曲线缺少稳定的内部峰，或峰位与相位斜率不符。":
        "The defocus curve has no stable interior peak, or the peak disagrees with the phase slope.",
    "请先指定明场盘半径。": "Set the bright-field disk radius first.",
    "分区验证至少需要两个 32 × 32 的扫描区域。":
        "Validation requires at least two scan regions of 32 × 32 positions each.",
}


def _size(n):
    return n + (" byte" if n == "1" else " bytes")


def english_message(text: str) -> str:
    """Translate complete diagnostics only. Preserve unknown text and file paths."""
    if text in _MESSAGES:
        return _MESSAGES[text]
    if text.startswith(_READ_FAILURE + "\n"):
        return _MESSAGES[_READ_FAILURE] + text[len(_READ_FAILURE):]
    if text.startswith(_NO_CORRECTION):
        return _MESSAGES[_NO_CORRECTION] + " " + english_message(text[len(_NO_CORRECTION):])

    match = re.fullmatch(r"RAW 文件为 ([0-9,]+) 字节，按所填参数应为 ([0-9,]+) 字节。"
                         r"请核对维度、类型和文件头、帧尾大小。", text)
    if match:
        actual, expected = map(_size, match.groups())
        return (f"The RAW file contains {actual}. The current settings require {expected}. "
                "Check the dimensions, data type, file header and frame trailer sizes.")
    match = re.fullmatch(r"当前参数对应 ([0-9,]+) 字节，与文件大小不符。", text)
    if match:
        return f"The settings require {_size(match[1])}, which differs from the file size."

    match = re.fullmatch(r"(主拟合|缩小积分半径|扫描分区 (\d+))(.*)", text, re.DOTALL)
    if match:
        name, number, tail = match.groups()
        label = f"Scan region {number}" if number else _MESSAGES[name]
        if not tail:
            return label
        if tail == "与主拟合的夹角或离焦不一致。":
            return f"{label} disagrees with the main fit on angle or defocus."
        for start, status in (("未通过。", "failed"), ("已跳过。", "skipped"), ("跳过。", "skipped")):
            if tail.startswith(start):
                reason = english_message(tail[len(start):])
                return f"{label} {status}." + (" " + reason if reason else "")

    # Preserve the backend's score precision and spacing in both long and short labels.
    parts = re.split(r"( *· *)", text)
    for i in range(0, len(parts), 2):
        match = re.fullmatch(r"(.+?)( +(?:r=)?[+−-]?[0-9]+(?:\.[0-9]+)?)", parts[i])
        if not match or match[1] not in _DETECTORS:
            return text
        parts[i] = _DETECTORS[match[1]] + match[2]
    return "".join(parts)
