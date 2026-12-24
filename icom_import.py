"""4D-STEM 数据导入。返回可直接传给 icom_io.Source 的参数。"""

from itertools import permutations
from pathlib import Path

import h5py
import numpy as np
from PyQt5 import QtWidgets as W
from PyQt5.QtCore import Qt

from icom_io import list_datasets


_NAMES = dict(Y='Y', X='X', y='qy', x='qx')


def axis_options():
    """按存储顺序标注每个轴。优先列出扫描轴、衍射轴相邻的布局。"""
    common = ['YXyx', 'XYxy', 'YXxy', 'XYyx', 'yxYX', 'xyXY', 'xyYX', 'yxXY']
    all_axes = map(''.join, permutations('YXyx'))
    return [(', '.join(_NAMES[k] for k in a), a)
            for a in common + [a for a in all_axes if a not in common]]


def _buttons(dialog, layout):
    buttons = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
    zh = dialog.lang == 'zh'
    ok = buttons.button(W.QDialogButtonBox.Ok)
    ok.setText('打开' if zh else 'Open')
    buttons.button(W.QDialogButtonBox.Cancel).setText('取消' if zh else 'Cancel')
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    return ok


def _choose_dataset(parent, datasets):
    dialog = W.QDialog(parent)
    dialog.lang = getattr(parent, 'lang', 'en')
    zh = dialog.lang == 'zh'
    dialog.setWindowTitle('选择四维数据集' if zh else 'Select a 4D dataset')
    dialog.resize(680, 320)
    layout = W.QVBoxLayout(dialog)
    tree = W.QTreeWidget()
    tree.setRootIsDecorated(False)
    tree.setHeaderLabels(['数据集路径', '形状（文件顺序）', '类型'] if zh else
                         ['Dataset path', 'Shape (file order)', 'Data type'])
    tree.header().setStretchLastSection(False)
    tree.header().setSectionResizeMode(0, W.QHeaderView.Stretch)
    for i in (1, 2):
        tree.header().setSectionResizeMode(i, W.QHeaderView.ResizeToContents)
    tree.setTextElideMode(Qt.ElideMiddle)
    for name, shape, dtype in datasets:
        item = W.QTreeWidgetItem(tree, [name, ' × '.join(map(str, shape)), str(dtype)])
        item.setToolTip(0, name)
    tree.setCurrentItem(tree.topLevelItem(0))
    tree.itemDoubleClicked.connect(dialog.accept)
    layout.addWidget(tree)
    _buttons(dialog, layout)
    if dialog.exec_() == W.QDialog.Accepted:
        return tree.currentItem().text(0)
    return None


class _RawDialog(W.QDialog):
    def __init__(self, parent, path, size):
        super().__init__(parent)
        self.lang = getattr(parent, 'lang', 'en')
        zh = self.lang == 'zh'
        self.setWindowTitle('导入 RAW 数据' if zh else 'Import RAW data')
        self.setMinimumWidth(460)
        self.size_bytes = size
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)
        unit = '字节' if zh else ('byte' if size == 1 else 'bytes')
        label = W.QLabel(f'{size:,} {unit}   ·   {path.name}')
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
        form = W.QFormLayout()
        form.setVerticalSpacing(10)
        form.setFieldGrowthPolicy(W.QFormLayout.AllNonFixedFieldsGrow)
        layout.addLayout(form)

        self.axes = W.QComboBox()
        self.manual_axes = False
        for title, code in axis_options():
            self.axes.addItem(title, code)
        form.addRow('文件轴序' if zh else 'Axis order in file', self.axes)

        def number(value, minimum=0):
            spin = W.QSpinBox()
            spin.setRange(minimum, 2**31 - 1)
            spin.setButtonSymbols(W.QAbstractSpinBox.NoButtons)
            spin.setValue(value)
            return spin

        dims = W.QGridLayout()
        dims.setHorizontalSpacing(7)
        dims.setVerticalSpacing(4)
        self.dims = [number(128, 1) for _ in range(4)]
        self.labels = [W.QLabel() for _ in self.dims]
        for i, spin in enumerate(self.dims):
            dims.addWidget(self.labels[i], 0, i)
            dims.addWidget(spin, 1, i)
        form.addRow('各轴尺寸' if zh else 'Dimensions', dims)
        self.dtype = W.QComboBox()
        self.dtype.addItems(['float32', 'uint16', 'uint8', 'int16', 'uint32',
                             'int32', 'float64', 'float16', 'int8', 'uint64', 'int64'])
        self.order = W.QComboBox()
        self.order.addItem('小端' if zh else 'Little-endian', '<')
        self.order.addItem('大端' if zh else 'Big-endian', '>')
        types = W.QHBoxLayout()
        types.setSpacing(7)
        types.addWidget(self.dtype)
        types.addWidget(self.order)
        form.addRow('数据类型' if zh else 'Data type', types)
        self.offset = number(0)
        self.gap = number(0)
        form.addRow('文件头字节数' if zh else 'File header (bytes)', self.offset)
        form.addRow('每帧尾字节数' if zh else 'Frame trailer (bytes)', self.gap)

        self.status = W.QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.ok = _buttons(self, layout)
        for box in [self.axes, self.dtype, self.order]:
            box.currentIndexChanged.connect(self._check)
        for spin in [*self.dims, self.offset, self.gap]:
            spin.valueChanged.connect(self._check)
        self.axes.activated.connect(self._selected)
        self._check()

    def _selected(self):
        self.manual_axes = True

    def spec(self):
        dtype = np.dtype(self.dtype.currentText()).newbyteorder(self.order.currentData())
        return dict(axes=self.axes.currentData(), raw_dtype=dtype.str,
                    raw_shape=tuple(s.value() for s in self.dims),
                    offset=self.offset.value(), frame_gap=self.gap.value())

    def _check(self):
        spec = self.spec()
        zh = self.lang == 'zh'
        for label, axis in zip(self.labels, spec['axes']):
            label.setText(_NAMES[axis])
        a, b, c, d = spec['raw_shape']
        gap = spec['frame_gap']
        item = np.dtype(spec['raw_dtype']).itemsize
        self.order.setEnabled(item > 1)
        expected = spec['offset'] + a * b * (c * d * item + gap)
        if gap and set(spec['axes'][:2]) != {'X', 'Y'}:
            error = ('包含帧尾时，前两轴须是扫描轴 Y 和 X。' if zh else
                     'With frame trailers, the first two axes must be the scan axes Y and X.')
        elif self.size_bytes not in (expected, expected - gap):
            error = (f'当前参数对应 {expected:,} 字节，与文件大小不符。' if zh else
                     f'These settings require {expected:,} bytes, which differs from the file size.')
        else:
            error = ''
        self.status.setStyleSheet('color: #ad4525;' if error else 'color: #00786a;')
        matched = ('文件大小匹配。请确认各轴顺序及尺寸。' if zh else
                   'File size matches. Check the axis order and dimensions.')
        self.status.setText(error or matched)
        self.ok.setEnabled(not error)


def choose_source(parent, path):
    """选择导入参数。取消返回 None，不支持的文件抛出 ValueError。"""
    path = Path(path)
    if not path.is_file():
        raise ValueError('未找到文件，请检查路径和读取权限。')
    spec = dict(path=str(path), axes='YXyx')
    ext = path.suffix.lower()
    if ext == '.npy':
        return spec
    try:
        if h5py.is_hdf5(path):
            datasets = list_datasets(path)
            if not datasets:
                raise ValueError('文件中没有可用的四维实数数据集。')
            name = datasets[0][0] if len(datasets) == 1 else _choose_dataset(parent, datasets)
            return dict(spec, dataset=name) if name else None
        if ext in {'.raw', '.bin', '.dat'}:
            dialog = _RawDialog(parent, path, path.stat().st_size)
            if dialog.exec_() == W.QDialog.Accepted:
                return dict(spec, **dialog.spec(), _manual_axes=dialog.manual_axes)
            return None
    except OSError as exc:
        raise ValueError(f'文件读取失败，请检查文件格式和读取权限。\n{exc}') from exc
    raise ValueError('无法识别该文件。请选择 .npy、HDF5 格式文件或 .raw、.bin、.dat。')
