"""Read-only diagnostic view. All indices refer to stored dimensions."""
from __future__ import annotations

from dataclasses import dataclass
import math

from PyQt5 import QtWidgets as W
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor

from icom_axes import AxisDetection
from icom_orientation import MirrorReport

_NAMES = dict(Y='Y', X='X', y='qy', x='qx')


def indices(axes, scan=True):
    return tuple(i for i, a in enumerate(axes) if a.isupper() == scan)


def pair(values):
    return ', '.join(map(str, values))


def reason(report, en):
    words = {
        'weak': ('Weak evidence', '证据不足'),
        'conflict': ('Conflicting evidence', '证据冲突'),
        'phase': ('Parallax', '视差'),
        'curl': ('COM curl', 'COM 旋度'),
        'both': ('Curl + parallax', '旋度和视差'),
    }
    return words[report.reason][0 if en else 1]


@dataclass(frozen=True)
class AxisReview:
    detection: AxisDetection
    manual: bool
    mirror: MirrorReport | None

    def status(self, axes, flip, manual_flip, en):
        state = (('Manual axes' if en else '手动轴序') if self.manual else
                 ('Planes detected' if en else '已识别平面') if self.detection.confident else
                 ('Check axes' if en else '请核对轴序'))
        s, q = pair(indices(axes)), pair(indices(axes, False))
        planes = f'Scan {s}   /   Detector {q}' if en else f'扫描 {s}   /   衍射 {q}'
        mirror = ('Mirror on' if flip else 'Mirror off') if en else ('镜像开' if flip else '镜像关')
        if manual_flip:
            source = 'Manual' if en else '手动'
        elif self.mirror is None or self.mirror.choice is None:
            source = 'Uncertain' if en else '未确定'
        else:
            source = reason(self.mirror, en)
        return state, f'{planes}      ·      {mirror}   /   {source}'


def _text(s, kind='muted'):
    w = W.QLabel(s)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(kind)
    w.setWordWrap(True)
    return w


def _table(headers, rows, highlight=None):
    table = W.QTableWidget(len(rows), len(headers))
    table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
    table.setSelectionMode(W.QAbstractItemView.NoSelection)
    table.setFocusPolicy(Qt.NoFocus)
    table.setHorizontalHeaderLabels(headers)
    table.setStyleSheet('QTableWidget {background:white; border:1px solid #dce3e8;}'
                        'QHeaderView::section {background:#eaf0f4; border:0; color:#375066;}')
    table.setShowGrid(False)
    table.verticalHeader().hide()
    table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
    table.horizontalHeader().setFixedHeight(28)
    table.verticalHeader().setDefaultSectionSize(25)
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            item = W.QTableWidgetItem(value)
            item.setTextAlignment(Qt.AlignCenter)
            if i == highlight:
                item.setBackground(QColor('#d8f5ee'))
                item.setForeground(QColor('#00685d'))
            table.setItem(i, j, item)
    table.setFixedHeight(30 + sum(table.rowHeight(i) for i in range(len(rows))))
    return table


class AxisDialog(W.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        en = parent.lang == 'en'
        title = 'Axis detection' if en else '轴序检测'
        self.setWindowTitle(title)
        self.resize(708, min(690, W.QApplication.primaryScreen().availableGeometry().height()-45))
        review = parent.axis_review
        result, mirror = review.detection, review.mirror
        axes = parent.info.spec['axes']
        order = ', '.join(_NAMES[k] for k in axes)
        dims = ' × '.join(str(parent.info.shape['YXyx'.index(c)]) for c in axes)
        outer = W.QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 12)
        scroll = W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(W.QFrame.NoFrame)
        interior = W.QWidget()
        v = W.QVBoxLayout(interior)
        v.setContentsMargins(5, 3, 10, 3)
        v.setSpacing(9)
        v.addWidget(_text(title, 'brand'))
        v.addWidget(_text((f'Stored shape   {dims}     ·     Current axes   {order}' if en else
                           f'存储形状   {dims}     ·     当前轴序   {order}'), 'strong'))
        v.addWidget(_text('Indices start at 0. Each row covers four possible X/Y and qx/qy orders. '
                          'Look for a circular bright-field edge and low variation in total frame intensity.' if en else
                          '维度编号从 0 开始。每行包含四种平面内轴序。检查明场盘圆形边缘和逐帧总强度的稳定性。'))
        rows, highlight = [], None
        for i, c in enumerate(result.candidates):
            if c.scan == indices(axes):
                highlight = i
            cv = f'{c.cv:.2%}' if math.isfinite(c.cv) else '—'
            radius = f'{c.radius:.2f}' if c.radius else '—'
            rows.append([pair(c.scan), pair(c.detector), cv, radius])
        v.addWidget(_table(['Scan axes', 'Detector axes', 'Sampled CV', 'BF radius (px)'] if en else
                           ['扫描轴', '衍射轴', '抽样总强度 CV', '明场盘半径 (px)'], rows, highlight))
        if result.confident:
            order_hint = ', '.join(_NAMES[c] for c in result.axes)
            msg = (f'Suggested order   {order_hint}. The order within each pair follows the file.' if en else
                   f'建议轴序   {order_hint}。每对轴的内部顺序沿用文件存储顺序。')
        else:
            msg = ('Inconclusive. Auto keeps the stored order. Check both planes before saving.' if en else
                   '分组证据不足。自动模式保留原始顺序，保存前请人工核对。')
        if result.fast_axis is not None:
            msg += (f' Axis {result.fast_axis} may be the fast scan axis.' if en else
                    f' 轴 {result.fast_axis} 可能是快扫轴。')
        v.addWidget(_text(msg))
        v.addWidget(_text('Mirror qy' if en else '镜像 qy', 'title'))
        if mirror is not None:
            rows = []
            for i, label in enumerate(['Off', 'On'] if en else ['关', '开']):
                c = mirror.curl[i]
                rows.append([label, '—' if c is None else f'{c:.3f}', f'{mirror.votes[i]} / 4',
                             f'{mirror.phase[i]:.3f}' if mirror.phase is not None else '—'])
            v.addWidget(_table(['Mirror', 'Curl fraction', 'Region votes', 'Parallax score'] if en else
                               ['镜像', '旋度占比', '分区支持', '视差一致度'], rows, mirror.choice))
            pick = (('Uncertain' if en else '未确定') if mirror.choice is None else
                    ('On' if mirror.choice else 'Off') if en else ('开' if mirror.choice else '关'))
            detail = (f'Automatic estimate   {pick}   ·   {reason(mirror, en)}' if en else
                      f'自动判断   {pick}   ·   {reason(mirror, en)}')
            if mirror.phase is not None:
                _, _, rms, support = mirror.phase
                detail += (f'   ·   RMS phase {rms:.2f} rad   ·   Angular support {support:.2f}' if en else
                           f'   ·   相位均方根 {rms:.2f} rad   ·   方向覆盖 {support:.2f}')
            if parent.manual_flip:
                detail += '   ·   Manual override' if en else '   ·   已手动覆盖'
            v.addWidget(_text(detail, 'strong'))
            v.addWidget(_text('Lower curl and higher parallax agreement favor a setting. Weak shifts or limited '
                              'angular coverage can invalidate a high score. These values describe the initial fit.' if en else
                              '旋度占比越低、视差一致度越高，支持越强。视差过弱或方向覆盖不足时高分也会被舍弃。这里显示初次检测的结果。'))
        else:
            v.addWidget(_text('Check the scan and detector axes before evaluating the mirror.' if en else
                              '请先核对扫描轴和衍射轴，再判断镜像。'))
        v.addWidget(_text('A scan alone cannot establish absolute axis names. Change Axes to reorder the exported '
                          'dimensions. Mirror qy only changes the reconstruction.' if en else
                          '单次扫描不能确定绝对轴名。修改轴序会改变导出的维度排列。镜像 qy 仅影响重构。'))
        v.addStretch()
        scroll.setWidget(interior)
        outer.addWidget(scroll)
        close = W.QPushButton(parent.t('关闭'))
        close.clicked.connect(self.accept)
        outer.addWidget(close, 0, Qt.AlignRight)
