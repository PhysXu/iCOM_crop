"""Application-owned text. Never translate filenames, array data or user input."""
from __future__ import annotations

from PyQt5 import QtWidgets as W
from PyQt5.QtCore import QSignalBlocker

from icom_messages import english_message

# The keys are the original Chinese UI strings. Store the original binding once,
# so repeated language changes do not depend on matching already translated text.
ENGLISH = {
    '打开四维衍射数据': 'Open 4D data',
    '处理模式': 'Analysis mode',
    '自动识别': 'Auto',
    '4D-NBED · 小会聚角': '4D-NBED',
    '自动识别依据明场盘大小和分离的衍射盘。切换处理模式会重新读取数据，保留裁剪框。':
        'Auto uses the bright-field disk size and isolated diffraction disks. Changing mode reloads the scan and keeps the crop.',
    '按文件存储顺序标记四个轴。Y、X 为扫描轴，qy、qx 为衍射轴。':
        'Select the stored axis order. Y and X are scan axes. qy and qx are detector axes.',
    '示例': 'Examples',
    '双层晶格  ·  4D-STEM': 'Bilayer lattice  ·  4D-STEM',
    '分离衍射盘  ·  4D-NBED': 'Separated disks  ·  4D-NBED',
    '打开数据…': 'Open data…',
    '轴序': 'Axes',
    '自动检测轴序': 'Auto Detect Axes',
    '重新检测轴序和镜像，替换当前的手动设置。': 'Detect axes and mirror again. This replaces manual settings.',
    '待检测': 'Waiting',
    '检测详情': 'Detection details',
    '正在检测扫描轴和衍射轴…': 'Detecting scan and detector axes…',
    '正在比较镜像…': 'Comparing mirror settings…',
    '帮助': 'Help',
    '更新 iCOM': 'Update iCOM',
    '使用当前参数计算预览，保持选区': 'Apply the current parameters and keep the crop.',
    '去背景': 'High-pass',
    '仅对显示图减去 σ = 4 个扫描像素的高斯背景，不影响估角或四维数据。':
        'Subtract a Gaussian background (σ = 4 scan pixels) for display only. The angle and 4D data stay unchanged.',
    '反色': 'Invert',
    '实空间': 'Real space',
    '适应': 'Fit',
    '在图上拖动以框选': 'Drag to select',
    '裁剪区域': 'Crop',
    '全选': 'Select all',
    '清除': 'Clear',
    '宽': 'Width',
    '高': 'Height',
    '另存四维数据…': 'Save 4D data as…',
    '就绪': 'Ready',
    '取消': 'Cancel',
    '平均衍射图': 'Mean pattern',
    '识别明场盘': 'Detect BF disk',
    '中心 X': 'Center X',
    '中心 Y': 'Center Y',
    '积分半径': 'COM radius',
    '全部': 'All',
    '积分半径，单位为探测器像素。0 表示使用整张衍射图。':
        'COM integration radius in detector pixels. Set to 0 to use the entire pattern.',
    '未识别': 'Unknown',
    '从明场盘边缘自动估计，可手动校正角采样。这里使用实际盘半径，与 COM 积分半径独立。':
        'Radius of the bright-field disk in detector pixels. Correct this estimate for angular calibration. The COM radius is separate.',
    '明场盘半径 (px)': 'BF radius (px)',
    '跨文件沿用': 'Reuse inputs',
    '下次打开文件时沿用以下三项输入。每个文件都重新识别明场盘。':
        'Keep these three inputs when opening another file. The app detects the BF disk separately for each scan.',
    '实验参数': 'Calibration',
    '清空': 'Clear',
    '加速电压 (kV)': 'Voltage (kV)',
    '会聚半角 (mrad)': 'Semi-angle (mrad)',
    '扫描步长 (nm)': 'Step (nm)',
    '未填': 'Unset',
    '计算相对论电子波长。已有角度标定时，电压不影响离焦换算。':
        'Accelerating voltage determines the relativistic electron wavelength. With a calibrated angular scale, it does not affect the defocus conversion.',
    '输入明场盘边缘对应的半角。角采样 = 会聚半角 / 明场盘半径。':
        'Enter the convergence semi-angle at the BF disk edge. Angular pitch = semi-angle / BF radius.',
    '每个扫描像素对应的长度，单位 nm。假设 X、Y 方向步长相同。':
        'Scan pitch in nm per pixel. X and Y are assumed to have the same pitch.',
    '扫描与衍射夹角': 'Scan rotation',
    '仅估角': 'Angle only',
    '由未补偿 COM 求旋度最小的角度，再以 ADF 相关性选定方向':
        'Minimize the curl of uncorrected COM and use ADF correlation to choose the direction.',
    '衍射坐标转到扫描坐标，X 向右、Y 向下，正角为顺时针。':
        'Detector to scan coordinates. X increases rightward, Y downward and positive angles clockwise.',
    '角度 (°)': 'Angle (°)',
    '切换 180°': 'Switch 180°',
    '联合拟合时同时反转离焦符号以保持视差位移，手动模式只改角度。':
        'After a joint fit this also reverses the defocus sign to preserve shifts. In manual mode it changes only the angle.',
    '镜像 qy': 'Mirror qy',
    '在旋转前翻转探测器 Y 分量。改变后请重新估角。':
        'Reflect detector Y before rotation. Refit the angle after changing this option.',
    '用 ADF 相关性判断方向': 'Check polarity with ADF',
    '自动拟合': 'Auto fit',
    '离焦补偿': 'Defocus',
    '剪切 b': 'Shear b',
    'b 表示每个衍射像素对应的扫描位移。设为 0 可关闭补偿。':
        'Shear b is the shift in scan pixels per detector pixel. Zero turns correction off.',
    '离焦量 Δf (nm)': 'Defocus Δf (nm)',
    '按 Δf = −C10 输入有符号离焦量。按回车或点击“更新 iCOM”应用，设为 0 关闭补偿。':
        'Enter signed defocus (Δf = −C10). Press Return or click Update iCOM to apply. Zero turns correction off.',
    '归零': 'Zero',
    '盘缘位移 = b × 明场盘半径。无物理标定时，无法从像素位移唯一换算为 nm。':
        'Disk-edge shift = b × BF radius. Enter the semi-angle and scan step to convert shear to nm.',
    '归一化与异常点抑制': 'Normalize and suppress outliers',
    '补偿前用相邻帧填补稀疏的帧强度异常，再按积分区域归一化。估角与显示时抑制稀疏 COM 异常点。仅用于预览。':
        'Replace isolated dropouts using neighboring frames, normalize before correction and suppress isolated COM spikes. Source values are preserved.',
    '拟合离焦与夹角': 'Fit defocus and angle',
    '用加权最小旋度求角度，以邻像素相位和 65 个焦面的非迭代重构拟合离焦剪切 b。':
        'Estimate rotation by minimizing weighted curl. Fit shear using neighboring views and 65 test planes.',
    '拟合曲线': 'Fit curve',
    '拖动框选，或输入起点和宽高': 'Drag or enter bounds',
    '更新 iCOM  ·  参数已修改': 'Update iCOM  ·  Changes pending',
    '参数已修改，当前图仍为上次结果': 'Preview has pending changes',
    '待更新': 'Pending',
    '分区验证通过': 'Regional checks passed',
    '离焦未定': 'Undetermined',
    '未补偿': 'Uncorrected',
    '手动设置': 'Manual',
    '半角': 'semi-angle',
    '步长': 'step',
    '明场盘半径': 'BF radius',
    '分离衍射盘': 'Separated disks',
    '双层晶格': 'Bilayer lattice',
    '内置合成数据': 'Built-in synthetic data',
    '正在取消，请稍候…': 'Cancelling…',
    '已取消。': 'Cancelled.',
    '操作未完成。': 'Operation failed.',
    '正在生成示例…': 'Generating example…',
    '正在定位明场盘…': 'Finding the BF disk…',
    '正在拟合离焦与夹角…': 'Fitting defocus and rotation…',
    '正在计算 COM 与 iCOM…': 'Computing COM and iCOM…',
    '正在打开数据…': 'Opening data…',
    '正在更新虚拟探测器…': 'Updating virtual detectors…',
    '正在估角并更新预览…': 'Estimating rotation and updating preview…',
    '正在计算 iCOM…': 'Computing iCOM…',
    '正在更新预览…': 'Updating preview…',
    '正在保存…': 'Saving…',
    '左键框选或移动    ·    Shift 拖动重画    ·    滚轮缩放    ·    右键平移    ·    Esc 清除':
        'Drag to select or move    ·    Shift-drag to redraw    ·    Scroll to zoom    ·    Right-drag to pan    ·    Esc to clear',
    '读取期间源文件发生变化，请重新打开。': 'The source changed during loading. Open it again.',
    '请选择 .npy、.h5 或 .hdf5 扩展名。': 'Use a .npy, .h5 or .hdf5 extension.',
    '不能覆盖源文件，请另选保存路径。': 'Choose a different destination to protect the source file.',
    '源文件自打开后已改变。请重新打开并核对选区。': 'The source file has changed. Reopen it and check the crop.',
    '非迭代离焦拟合': 'Non-iterative defocus fit',
    '关闭': 'Close',
    '确认替换': 'Confirm replacement',
    'iCOM Crop 使用说明': 'Using iCOM Crop',
}

STATUS_PREFIXES = {
    '已保存   ': 'Saved   ',
    '正在读取衍射数据和计算虚拟 ADF   ': 'Reading patterns and computing virtual ADF   ',
    '正在另存原始四维数据   ': 'Saving original 4D data   ',
}


def translate(text, lang):
    if lang == 'zh':
        return text
    if text in ENGLISH:
        return ENGLISH[text]
    for prefix, translated in STATUS_PREFIXES.items():
        if text.startswith(prefix):
            return translated + text[len(prefix):]
    return english_message(text)


def static_bindings(window):
    """Capture only app-owned captions before the first scan is opened."""
    bindings = []
    for w in window.findChildren(W.QWidget) + window.findChildren(W.QAction):
        if isinstance(w, (W.QLabel, W.QAbstractButton, W.QAction)) and w.text() in ENGLISH:
            bindings.append((w.setText, w.text()))
        if w.toolTip() in ENGLISH:
            bindings.append((w.setToolTip, w.toolTip()))
        if isinstance(w, W.QWidget) and w.accessibleName() in ENGLISH:
            bindings.append((w.setAccessibleName, w.accessibleName()))
        if isinstance(w, W.QAbstractSpinBox) and w.specialValueText() in ENGLISH:
            bindings.append((w.setSpecialValueText, w.specialValueText()))
    return bindings


def apply_labels(window):
    for setter, source in window.bindings:
        setter(window.t(source))
    for combo in (window.regime, window.mode):
        with QSignalBlocker(combo):
            for i in range(combo.count()):
                key = combo.itemData(i) if combo is window.mode else window.regime_titles[i]
                combo.setItemText(i, window.t(key))
    for view in (window.canvas, window.disk):
        view.set_language(window.lang)


HELP = (
    "1. Open a 4D array and check Axes. Y and X are scan axes. qy and qx are detector axes. "
    "Click the mean pattern to set the center. A COM radius of zero uses the whole detector.\n\n"
    "2. Enter the convergence semi-angle in mrad and the scan step in nm. Check the BF radius to display defocus in nm. "
    "Voltage sets the electron wavelength. Reuse inputs keeps the three settings across scans.\n\n"
    "3. Enter signed Δf (nm) or shear b and press Return or Update iCOM. Zero disables compensation. "
    "Fit defocus and angle reruns the automatic fit. Changing units keeps the same pixel shifts.\n\n"
    "4. Positive angles rotate clockwise from detector to scan coordinates. ADF correlation selects one of two minimum-curl "
    "directions separated by 180°. After a joint fit, Switch 180° also reverses the defocus sign.\n\n"
    "5. Drag to select a crop. Drag the edges to resize and use the arrow keys to move it. "
    "X and Y start at zero. Save 4D data as… keeps every original pattern and its data type.\n\n"
    "6. For separated diffraction disks, select 4D-NBED. The app checks parallax, two fitting radii, scan regions and ADF polarity. "
    "If defocus is undetermined, use the virtual ADF preview to crop. A zero setting means no correction was applied.\n\n"
    "7. The app detects planes and compares mirror settings on open. If uncertain it keeps the stored order "
    "and leaves the mirror off. Check Detection details. Change Axes or Mirror qy and refit manually. "
    "Auto Detect Axes restores automatic settings."
)
