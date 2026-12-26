"""iCOM Crop — a desktop 4D-STEM real-space crop tool. Run with python icom_crop.py [file.npy]."""
from __future__ import annotations

import math
import os
from dataclasses import asdict, replace
from pathlib import Path
import sys
import tempfile
import traceback

import numpy as np
from scipy.ndimage import gaussian_filter
from PyQt5 import QtWidgets as W
from PyQt5.QtCore import Qt, QThread, QTimer, pyqtSignal, QLocale, QRectF, QPointF, QSignalBlocker, QSettings
from PyQt5.QtGui import QPainterPath, QColor, QIcon, QPainter, QPen, QPixmap, QKeySequence, QPalette

from icom_core import Calibration, Parameters
from icom_axes import detect_axes
from icom_axis_dialog import AxisReview, AxisDialog, indices
from icom_i18n import HELP, apply_labels, static_bindings, translate
from icom_demo import generate_demo, generate_nbed_demo
from icom_import import choose_source, axis_options
from icom_io import Source, save_crop
from icom_preview import prepare, reconstruct, file_stamp, reverse
from icom_view import DiskView, ScanView, gray_image

STYLE = """
QWidget { color: #1d3042; font-size: 13px; }
QWidget#window { background:#edf1f4; }
QFrame#panel, QFrame#top { background:white; border:1px solid #dce3e8; border-radius:10px; }
QFrame#top { border:0; border-bottom:1px solid #dde4eb; border-radius:0; }
QLabel#brand { font-size:20px; font-weight:700; color:#102534; }
QLabel#title { font-size:15px; font-weight:600; color:#152b3b; }
QLabel#strong { font-weight:600; }
QLabel#muted, QLabel#status { color:#586e7e; font-size:12px; }
QLabel#tag { color:#007867; background:#dff6f1; padding:3px 7px; border-radius:5px; font-size:12px; }
QFrame#rule { background:#e3e9ee; border:0; }
QPushButton { background:#fff; border:1px solid #d1dce2; border-radius:6px; padding:5px 10px;
              min-height:18px; font-weight:500; }
QPushButton:hover { background:#edf8f6; color:#00695d; border-color:#82b9b1; }
QPushButton:pressed { background:#d4efea; }
QPushButton#link { padding:3px 5px; color:#007a6b; border:0; background:transparent; }
QPushButton#link:hover { background:#e5f4f2; }
QPushButton#primary { color:white; background:#007d70; border-color:#007d70; font-weight:600; }
QPushButton#primary:hover { background:#006959; }
QPushButton#apply { background:#e3f4f0; border-color:#b4e2d9; color:#006b5d; font-weight:600; }
QPushButton#apply:hover { background:#cbece5; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#apply:disabled, QPushButton#link:disabled
  { color:#97a6b1; background:#f0f3f6; border-color:#e2e8ec; }
QComboBox, QSpinBox, QDoubleSpinBox { padding:4px 5px; border:1px solid #cfd9e0; background:#fbfcfd;
           selection-background-color:#087f73; selection-color:white; border-radius:5px; min-height:19px; }
QComboBox::drop-down { border:none; width:21px; background:transparent; }
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    background:transparent; width:17px; border:0; margin:1px; }
QDoubleSpinBox::up-arrow, QSpinBox::up-arrow { image:url("ICONDIR/up.svg"); height:6px; width:9px; }
QDoubleSpinBox::down-arrow, QSpinBox::down-arrow { image:url("ICONDIR/down.svg"); height:6px; width:9px; }
QComboBox::down-arrow { image:url("ICONDIR/down.svg"); height:8px; width:12px; }
QDoubleSpinBox::up-button:hover,QSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover, QSpinBox::down-button:hover {
   background:#d9f3ee; border-radius:3px; }
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border:1px solid #008573; background:white; }
QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled { color:#8d9ca8; background:#eff3f5; }
QCheckBox { spacing:5px; }
QProgressBar { background:#dce4eb; border-radius:3px; border:0; }
QProgressBar::chunk { background:#008775; border-radius:3px; }
QScrollArea { background:transparent; border:0; }
QScrollBar:vertical { background:transparent; width:7px; }
QScrollBar::handle:vertical { background:#cbd6dc; border-radius:3px; min-height:22px; }
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical { height:0; }
QToolTip { color:#122c33; background:#fff; border:1px solid #cad9dd; padding:4px; }
"""


def size_text(n):
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if n < 1024 or unit == 'TiB':
            return f'{n:.1f} {unit}' if n < 100 else f'{n:.0f} {unit}'
        n /= 1024


def logo():
    pm = QPixmap(80, 80)
    pm.fill(Qt.transparent)
    g = QPainter(pm)
    g.setRenderHint(g.Antialiasing)
    g.setBrush(QColor('#0b7368'))
    g.setPen(Qt.NoPen)
    g.drawRoundedRect(QRectF(0, 0, 80, 80), 18, 18)
    g.setBrush(Qt.NoBrush)
    g.setPen(QPen(QColor('#c6fff4'), 4.5, Qt.SolidLine, Qt.RoundCap))
    for _ in range(4):
        g.drawLine(16, 16, 16, 30)
        g.drawLine(16, 16, 30, 16)
        g.translate(80, 0)
        g.rotate(90)
    g.setBrush(QColor('#f3fffa'))
    g.setPen(Qt.NoPen)
    g.drawEllipse(QRectF(29, 29, 22, 22))
    g.end()
    return pm


def label(text, name=''):
    q = W.QLabel(text)
    q.setTextFormat(Qt.PlainText)
    q.setObjectName(name)
    return q


def button(text, handler, name='', hint=''):
    q = W.QPushButton(text)
    q.setObjectName(name)
    q.setCursor(Qt.PointingHandCursor)
    q.clicked.connect(handler)
    if hint:
        q.setToolTip(hint)
    return q


def row(*items, gap=8):
    line = W.QHBoxLayout()
    line.setSpacing(gap)
    line.setContentsMargins(0, 0, 0, 0)
    for item in items:
        if item is None:
            line.addStretch()
        elif isinstance(item, int):
            line.addSpacing(item)
        elif isinstance(item, W.QLayout):
            line.addLayout(item)
        elif isinstance(item, tuple):
            line.addWidget(*item)
        else:
            line.addWidget(item)
    return line


def panel(name='panel', margin=15, gap=10):
    frame = W.QFrame()
    frame.setObjectName(name)
    v = W.QVBoxLayout(frame)
    v.setContentsMargins(margin, margin, margin, margin)
    v.setSpacing(gap)
    return frame, v


def line():
    sep = W.QFrame()
    sep.setObjectName('rule')
    sep.setFixedHeight(1)
    return sep


class Number(W.QDoubleSpinBox):
    accepted = pyqtSignal()

    def __init__(self, low=0, high=100000, decimals=3, step=1, special=''):
        super().__init__()
        self.setRange(low, high)
        self.setDecimals(decimals)
        self.setSingleStep(step)
        self.setKeyboardTracking(False)
        self.setLocale(QLocale.c())
        self.setMinimumWidth(65)
        self.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Fixed)
        self.setAlignment(Qt.AlignLeft)
        if special:
            self.setSpecialValueText(special)

    def textFromValue(self, value):
        return f'{value:.{self.decimals()}f}'.rstrip('0').rstrip('.')

    def keyPressEvent(self, event):
        super().keyPressEvent(event)
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers():
            self.accepted.emit()

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class Curve(W.QWidget):
    def __init__(self, fit, calibration, lang="en"):
        self.lang = lang
        super().__init__()
        self.fit = fit
        self.scale = calibration.nm_per_shear
        self.setMinimumSize(480, 236)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(p.Antialiasing)
        p.fillRect(self.rect(), QColor('white'))
        f = self.fit
        left, right = f.grid[0], f.grid[-1]
        low, high = min(0., min(f.scores)), 1.06
        panel = QRectF(53, 20, self.width()-79, self.height()-75)
        def pos(x, y):
            return QPointF(panel.left()+panel.width()*(x-left)/(right-left),
                           panel.bottom()-panel.height()*(y-low)/(high-low))
        for level in np.linspace(low, 1., 5):
            p.setPen(QColor('#deeaeb'))
            p.drawLine(pos(left, level), pos(right, level))
            p.setPen(QColor('#45606c'))
            p.drawText(QRectF(1, pos(left, level).y()-10, 46, 20), Qt.AlignCenter, f'{level:.2f}')
        scale = self.scale or 1.
        digits = max(0, min(6, 2 - math.floor(math.log10((right-left)*scale))))
        for value in np.linspace(left, right, 5):
            at = pos(value, low)
            val = value * scale
            tick = f'{val:.{digits}f}' if abs(val) < 1.e5 else f'{val:.2g}'
            p.drawText(QRectF(at.x()-39, panel.bottom()+4, 78, 20), Qt.AlignCenter, tick)
        unit = '离焦量 Δf  (nm)' if self.scale else '离焦剪切 b  (扫描 px / 衍射 px)'
        if self.lang == 'en':
            unit = 'Defocus Δf (nm)' if self.scale else 'Shear b (scan px / detector px)'
        p.drawText(QRectF(0, self.height()-27, self.width(), 21), Qt.AlignCenter, unit)
        path = QPainterPath()
        path.moveTo(pos(left, f.scores[0]))
        for x, y in zip(f.grid[1:], f.scores[1:]):
            path.lineTo(pos(x, y))
        p.setPen(QPen(QColor('#008574'), 2.4))
        p.drawPath(path)
        p.setPen(QPen(QColor('#c76a16'), 1.4, Qt.DashLine))
        p.drawLine(pos(f.shear, low), pos(f.shear, 1.))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#c76a16'))
        p.drawEllipse(pos(f.shear, 1.), 4.5, 4.5)


class FocusDialog(W.QDialog):
    def __init__(self, f, parent):
        super().__init__(parent)
        en = parent.lang == 'en'
        self.setWindowTitle(parent.t('非迭代离焦拟合'))
        self.resize(652, 546)
        cal = parent.calibration()
        scale = cal.nm_per_shear
        peak = f'Δf  {f.shear*scale:+.3f} nm' if scale else f'b  {f.shear:+.4f}'
        initial = f'{f.initial_shear*scale:+.3f} nm' if scale else f'b  {f.initial_shear:+.4f}'
        v = W.QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(10)
        agreement = 'Agreement' if en else '视差拟合度'
        v.addLayout(row(label(f'{peak}     θ  {f.angle:+.3f}°', 'brand'),
                        None, label(f'{agreement}  {f.agreement:.3f}', 'tag')))
        v.addWidget(label(f'Initial estimate  {initial}    ·    Curl contrast  {f.curl_contrast:.3f}' if en else
                          f'视差初值  {initial}    ·    最小旋度方向性  {f.curl_contrast:.3f}'))
        if scale:
            v.addWidget(label((f'Semi-angle {cal.semiangle_mrad:g} mrad    ·    Step {cal.step_nm:g} nm'
                               f'    ·    BF radius {cal.disk_radius:.3f} px    ·    Δf = −C10') if en else
                              (f'会聚半角 {cal.semiangle_mrad:g} mrad    ·    步长 {cal.step_nm:g} nm'
                               f'    ·    明场盘半径 {cal.disk_radius:.3f} px    ·    Δf = −C10'), 'muted'))
        v.addWidget(label(f'Normalized score    /    {len(f.grid)} planes    /    {f.n_views} detector views    /    {f.n_frequencies} frequencies' if en else
                          f'归一化重构得分    /    {len(f.grid)} 个焦面    /    {f.n_views} 个虚拟探测像素    /    {f.n_frequencies} 个频率', 'muted'))
        v.addWidget(Curve(f, cal, parent.lang), 1)
        x, y, w, h = f.scan_region
        region = 'Scan region' if en else '拟合范围'
        detail = label(f'{region}  X [{x}, {x+w})    Y [{y}, {y+h})    ·    {parent.t(f.direction)}', 'muted')
        detail.setWordWrap(True)
        v.addWidget(detail)
        if en:
            note = ('Weak parallax near focus makes the sign uncertain. ' if f.near_focus else
                    'Agreement measures how closely the phase shifts follow a single defocus model. ')
            note += ('The orange line marks the fitted peak. The score measures longitudinal power '
                     'after subtracting transverse leakage.')
        else:
            note = ('近焦模式下视差较弱，使用零附近的重构峰，离焦正负号可能不稳定。' if f.near_focus else
                    '视差拟合度衡量相邻衍射像素的相位差与单一离焦模型的一致性。')
            note += '橙线为局部抛物线拟合峰值。曲线显示纵向积分功率减去横向泄漏。'
        info = label(note, 'muted')
        info.setWordWrap(True)
        v.addWidget(info)
        v.addLayout(row(None, button(parent.t('关闭'), self.accept)))


class Job(QThread):
    status = pyqtSignal(str, int)

    def __init__(self, owner, work):
        super().__init__(owner)
        self.work = work
        self.result = self.error = self.last = None

    def report(self, msg, value):
        item = (msg, int(value*100))
        if item != self.last:
            self.status.emit(*item)
            self.last = item

    def run(self):
        try:
            self.result = self.work(self.report, self.isInterruptionRequested)
        except Exception as exc:
            self.error = exc
            if not isinstance(exc, (InterruptedError, ValueError, OSError)):
                traceback.print_exc()


class MainWindow(W.QWidget):
    def __init__(self, path=None, startup=True, settings=None):
        super().__init__()
        self.setObjectName('window')
        self.setWindowTitle('iCOM Crop   ·   4D-STEM')
        self.setAcceptDrops(True)
        self.setWindowIcon(QIcon(logo()))
        self.setMinimumSize(1020, 645)
        rect = W.QApplication.primaryScreen().availableGeometry()
        self.resize(min(1220, rect.width()-44), min(858, rect.height()-40))
        self.job = self.info = self.result = self.axis_review = None
        self.manual_flip = False
        self.closing = self.syncing = self.is_demo = False
        self.temp = tempfile.TemporaryDirectory(prefix='icom-')
        self.demo_path = str(Path(self.temp.name)/'lattice.npy')
        self.nbed_path = str(Path(self.temp.name)/'separated.npy')
        self.directory = str(Path.home())
        self.fields = {}
        self.settings = settings
        self.lang = 'zh' if settings is not None and settings.value('language') == 'zh' else 'en'
        self._hint = '就绪'
        self._layout()
        self.bindings = static_bindings(self)
        self.set_language(self.lang)
        self.language.currentIndexChanged.connect(lambda: self.set_language(self.language.currentData()))
        self._enable()
        W.QShortcut(QKeySequence.Open, self, activated=self.open_file)
        W.QShortcut(QKeySequence.SaveAs, self, activated=self.save_as)
        W.QShortcut(QKeySequence.Save, self, activated=self.save_as)
        W.QShortcut(QKeySequence('Ctrl+Return'), self, activated=self.apply)
        W.QShortcut(QKeySequence('Ctrl+0'), self, activated=self.canvas.fit)
        if startup:
            QTimer.singleShot(0, (lambda: self.open_path(path)) if path else self.demo)

    def t(self, text):
        return translate(text, self.lang)

    def set_language(self, lang):
        """Relabel existing widgets without reloading the scan or resetting editors."""
        if lang not in ('en', 'zh'):
            raise ValueError('Unknown interface language')
        if self.settings is not None and self.lang != lang:
            self.settings.setValue('language', lang)
        self.lang = lang
        with QSignalBlocker(self.language):
            self.language.setCurrentIndex(self.language.findData(lang))
        self.language.setToolTip('Interface language' if lang == 'en' else '界面语言')
        self.language.setAccessibleName(self.language.toolTip())
        self.syncing = True
        try:
            apply_labels(self)
            if self.info:
                self._file_labels()
                self._fit_labels()
        finally:
            self.syncing = False
        if self.result:
            self.changed()
            self.render()
            self.on_roi(self.canvas.roi)
        self.hint(self._hint)

    def _preview_options(self):
        with QSignalBlocker(self.mode):
            self.mode.clear()
            for name in ['iCOM', '未补偿 iCOM'] + [key for key, _ in self.info.refs]:
                self.mode.addItem(self.t(name), name)

    def _layout(self):
        outer = W.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.top, bar = panel('top', 0)
        bar.setContentsMargins(18, 11, 17, 11)
        mark = label('')
        mark.setPixmap(logo().scaled(36, 36, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.file = label('打开四维衍射数据', 'strong')
        self.facts = label('NumPy   /   HDF5   /   RAW', 'muted')
        for q in (self.file, self.facts):
            q.setMinimumWidth(60)
            q.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        desc = W.QWidget()
        dv = W.QVBoxLayout(desc)
        dv.setContentsMargins(0, 0, 0, 0)
        dv.setSpacing(2)
        dv.addWidget(self.file)
        dv.addWidget(self.facts)
        self.language = W.QComboBox()
        self.language.addItem('English', 'en')
        self.language.addItem('简体中文', 'zh')
        self.language.setMinimumWidth(104)
        self.regime = W.QComboBox()
        self.regime.setSizeAdjustPolicy(W.QComboBox.AdjustToContents)
        self.regime_titles = []
        self.regime.setAccessibleName('处理模式')
        for title, code in [('自动识别', 'auto'), ('4D-STEM', 'stem'), ('4D-NBED · 小会聚角', 'nbed')]:
            self.regime_titles.append(title)
            self.regime.addItem(title, code)
        self.regime.setToolTip('自动识别依据明场盘大小和分离的衍射盘。切换处理模式会重新读取数据，保留裁剪框。')
        self.regime.currentIndexChanged.connect(self.change_regime)
        self.axes = W.QComboBox()
        for name, code in axis_options():
            self.axes.addItem(name, code)
        self.axes.setMinimumWidth(132)
        self.axes.setToolTip('按文件存储顺序标记四个轴。Y、X 为扫描轴，qy、qx 为衍射轴。')
        self.axes.activated.connect(self.change_axes)
        examples = W.QPushButton('示例')
        examples.setObjectName('link')
        menu = W.QMenu(examples)
        menu.addAction('双层晶格  ·  4D-STEM', self.demo)
        menu.addAction('分离衍射盘  ·  4D-NBED', self.demo_nbed)
        examples.setMenu(menu)
        bar.addLayout(row(mark, label('iCOM Crop', 'brand'), 4,
                          button('打开数据…', self.open_file), self.regime, 3, (desc, 1),
                          examples, button('帮助', self.help, 'link'), self.language, gap=6))
        outer.addWidget(self.top)
        self.axes_bar, layout = panel('top', 0)
        layout.setContentsMargins(19, 7, 17, 8)
        self.detect_button = button('自动检测轴序', self.redetect, 'apply', '重新检测轴序和镜像，替换当前的手动设置。')
        self.axis_badge = label('待检测', 'tag')
        self.axis_text = label('', 'muted')
        self.axis_text.setMinimumWidth(50)
        self.axis_text.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        self.axis_details = button('检测详情', self.axis_dialog, 'link')
        layout.addLayout(row(label('轴序', 'strong'), self.axes, self.detect_button,
                             6, self.axis_badge, (self.axis_text, 1), self.axis_details, gap=10))
        outer.addWidget(self.axes_bar)
        self.content = W.QWidget()
        body = W.QHBoxLayout(self.content)
        body.setContentsMargins(14, 13, 14, 0)
        body.setSpacing(13)
        settings, sv = panel(margin=1, gap=0)
        settings.setFixedWidth(356)
        scroll = W.QScrollArea()
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(W.QFrame.NoFrame)
        interior = W.QWidget()
        interior.setStyleSheet('QWidget#side {background:white; border-radius:9px;}')
        scroll.viewport().setAutoFillBackground(False)
        interior.setObjectName('side')
        left = W.QVBoxLayout(interior)
        left.setContentsMargins(15, 12, 15, 9)
        left.setSpacing(7)
        self._controls(left)
        scroll.setWidget(interior)
        scroll.viewport().setAutoFillBackground(False)
        sv.addWidget(scroll)
        self.apply_button = button('更新 iCOM', self.apply, 'apply', '使用当前参数计算预览，保持选区')
        self.apply_button.setMinimumHeight(25)
        sv.addWidget(line())
        applyrow = row((self.apply_button, 1))
        applyrow.setContentsMargins(14, 10, 14, 11)
        sv.addLayout(applyrow)
        body.addWidget(settings)
        rhs = W.QVBoxLayout()
        rhs.setSpacing(11)
        viewer, v = panel(margin=0, gap=0)
        self.mode = W.QComboBox()
        self.mode.setSizeAdjustPolicy(W.QComboBox.AdjustToContents)
        self.mode.setMinimumWidth(154)
        self.mode.currentIndexChanged.connect(self.render)
        self.highpass = W.QCheckBox('去背景')
        self.highpass.setToolTip('仅对显示图减去 σ = 4 个扫描像素的高斯背景，不影响估角或四维数据。')
        self.highpass.setChecked(True)
        self.highpass.toggled.connect(self.render)
        self.inverse = W.QCheckBox('反色')
        self.inverse.toggled.connect(self.render)
        self.canvas = ScanView()
        self.canvas.regionChanged.connect(self.on_roi)
        self.zoomtext = label('1.0×', 'muted')
        self.zoomtext.setAlignment(Qt.AlignCenter)
        self.zoomtext.setMinimumWidth(40)
        self.canvas.zoomed.connect(lambda z: self.zoomtext.setText(f'{z:.1f}×'))
        head = row(label('实空间', 'title'), self.mode, 3, self.highpass, self.inverse,
                   None, button('−', lambda: self.canvas.zoom_to(1/1.25)), self.zoomtext,
                   button('＋', lambda: self.canvas.zoom_to(1.25)), button('适应', self.canvas.fit))
        head.setContentsMargins(15, 9, 12, 9)
        v.addLayout(head)
        self.advisory = label('', 'status')
        self.advisory.setWordWrap(True)
        self.advisory.setContentsMargins(12, 6, 12, 6)
        self.advisory.setStyleSheet('background:#fff3dd;color:#83440a;')
        self.advisory.hide()
        v.addWidget(self.advisory)
        v.addWidget(self.canvas, 1)
        self.point = label('', 'muted')
        self.canvas.hovered.connect(self.point.setText)
        self.summary = label('', 'muted')
        foot = row(self.summary, None, self.point)
        foot.setContentsMargins(15, 8, 14, 8)
        v.addLayout(foot)
        rhs.addWidget(viewer, 1)
        crop, col = panel(margin=13, gap=9)
        self.out_text = label('在图上拖动以框选', 'muted')
        self.out_text.setMinimumWidth(120)
        self.out_text.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        col.addLayout(row(label('裁剪区域', 'title'), (self.out_text, 1),
                          button('全选', self.select_all, 'link'),
                          button('清除', lambda: self.canvas.set_roi(None), 'link')))
        self.boxes = []
        coords = []
        for title in ['X', 'Y', '宽', '高']:
            q = W.QSpinBox()
            q.setMinimumWidth(59)
            q.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Fixed)
            q.setKeyboardTracking(False)
            q.valueChanged.connect(self.edit_roi)
            self.boxes.append(q)
            coords.extend([label(title, 'muted'), (q, 1)])
        self.save = button('另存四维数据…', self.save_as, 'primary')
        self.save.setMinimumHeight(24)
        col.addLayout(row(*coords, 4, self.save))
        rhs.addWidget(crop)
        body.addLayout(rhs, 1)
        outer.addWidget(self.content, 1)
        self.status = label('就绪', 'status')
        self.status.setMinimumWidth(100)
        self.status.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        self.progress = W.QProgressBar()
        self.progress.setFixedSize(156, 6)
        self.progress.setTextVisible(False)
        self.stop = button('取消', self.cancel, 'link')
        bottom = row((self.status, 1), self.progress, self.stop)
        bottom.setContentsMargins(18, 4, 17, 5)
        bottom.setSizeConstraint(W.QLayout.SetDefaultConstraint)
        self.status.setMinimumHeight(23)
        outer.addLayout(bottom)

    def _number(self, key, *args, **kwargs):
        q = self.fields[key] = Number(*args, **kwargs)
        q.valueChanged.connect(self.changed)
        return q

    def _controls(self, v):
        v.addLayout(row(label('平均衍射图', 'title'), None, button('识别明场盘', self.detect_disk, 'link')))
        self.disk = DiskView()
        self.disk.picked.connect(self.pick_center)
        params = W.QVBoxLayout()
        params.setSpacing(6)
        for name, title in [('center_x', '中心 X'), ('center_y', '中心 Y'), ('radius_px', '积分半径')]:
            q = self._number(name, step=.5)
            if name == 'radius_px':
                q.setSpecialValueText('全部')
                q.setToolTip('积分半径，单位为探测器像素。0 表示使用整张衍射图。')
            params.addLayout(row(label(title, 'muted'), (q, 1)))
        v.addLayout(row(self.disk, params, gap=12))
        self.bf_radius = Number(decimals=6, step=.1, special='未识别')
        self.bf_radius.setToolTip('从明场盘边缘自动估计，可手动校正角采样。这里使用实际盘半径，与 COM 积分半径独立。')
        self.bf_radius.valueChanged.connect(self.scale_changed)
        v.addLayout(row(label('明场盘半径 (px)'), (self.bf_radius, 1)))
        v.addWidget(line())
        self.keep_scales = W.QCheckBox('跨文件沿用')
        self.keep_scales.setToolTip('下次打开文件时沿用以下三项输入。每个文件都重新识别明场盘。')
        v.addLayout(row(label('实验参数', 'title'), None, self.keep_scales,
                        button('清空', self.clear_scales, 'link')))
        self.scales = {}
        inputs = W.QGridLayout()
        inputs.setHorizontalSpacing(6)
        inputs.setVerticalSpacing(4)
        for i, (key, name, unit, places, increment, tip) in enumerate((
                ('voltage_kv', '加速电压', 'kV', 3, 1., '计算相对论电子波长。已有角度标定时，电压不影响离焦换算。'),
                ('semiangle_mrad', '会聚半角', 'mrad', 5, .1, '输入明场盘边缘对应的半角。角采样 = 会聚半角 / 明场盘半径。'),
                ('step_nm', '扫描步长', 'nm', 8, .001, '每个扫描像素对应的长度，单位 nm。假设 X、Y 方向步长相同。'))):
            q = self.scales[key] = Number(decimals=places, step=increment, special='未填')
            q.setAccessibleName(f'{name} ({unit})')
            q.setToolTip(tip)
            q.valueChanged.connect(self.scale_changed)
            inputs.addWidget(label(f'{name} ({unit})', 'muted'), 0, i)
            inputs.addWidget(q, 1, i)
            inputs.setColumnStretch(i, 1)
        v.addLayout(inputs)
        self.scale_note = label('', 'muted')
        self.scale_note.setWordWrap(True)
        v.addWidget(self.scale_note)
        v.addWidget(line())
        v.addLayout(row(label('扫描与衍射夹角', 'title'), None, button('仅估角', self.auto, 'link',
                              '由未补偿 COM 求旋度最小的角度，再以 ADF 相关性选定方向')))
        q = self._number('rotation_deg', -180, 180, 3, .5)
        q.setWrapping(True)
        q.setToolTip('衍射坐标转到扫描坐标，X 向右、Y 向下，正角为顺时针。')
        v.addLayout(row(label('角度 (°)'), (q, 1), button('切换 180°', self.turn, hint='联合拟合时同时反转离焦符号以保持视差位移，手动模式只改角度。')))
        self.flip = W.QCheckBox('镜像 qy')
        self.flip.setToolTip('在旋转前翻转探测器 Y 分量。改变后请重新估角。')
        self.flip.toggled.connect(self.mirror_changed)
        self.evidence = label('用 ADF 相关性判断方向', 'muted')
        self.evidence.setWordWrap(True)
        self.evidence.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        v.addLayout(row(self.flip, (self.evidence, 1)))
        v.addWidget(line())
        self.focus_state = label('自动拟合', 'tag')
        v.addLayout(row(label('离焦补偿', 'title'), None, self.focus_state))
        self.focus_unit = label('剪切 b')
        self.focus_stack = W.QStackedWidget()
        self.focus_stack.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Fixed)
        q = self._number('shear', -1e15, 1e15, 12, .01)
        q.setToolTip('b 表示每个衍射像素对应的扫描位移。设为 0 可关闭补偿。')
        q.accepted.connect(self.apply)
        self.focus_stack.addWidget(q)
        self.defocus = Number(-1e18, 1e18, 5, .1)
        self.defocus.setAccessibleName('离焦量 Δf (nm)')
        self.defocus.setToolTip('按 Δf = −C10 输入有符号离焦量。按回车或点击“更新 iCOM”应用，设为 0 关闭补偿。')
        self.defocus.valueChanged.connect(self.edit_defocus)
        self.defocus.accepted.connect(self.apply)
        self.focus_stack.addWidget(self.defocus)
        v.addLayout(row(self.focus_unit, (self.focus_stack, 1),
                        button('归零', lambda: self.fields['shear'].setValue(0))))
        self.edge = label('', 'muted')
        self.edge.setWordWrap(True)
        self.edge.setToolTip('盘缘位移 = b × 明场盘半径。无物理标定时，无法从像素位移唯一换算为 nm。')
        v.addWidget(self.edge)
        self.clean = W.QCheckBox('归一化与异常点抑制')
        self.clean.setChecked(True)
        self.clean.setToolTip('补偿前用相邻帧填补稀疏的帧强度异常，再按积分区域归一化。估角与显示时抑制稀疏 COM 异常点。仅用于预览。')
        self.clean.toggled.connect(self.changed)
        v.addWidget(self.clean)
        self.joint = button('拟合离焦与夹角', self.fit_both, 'primary',
                            '用加权最小旋度求角度，以邻像素相位和 65 个焦面的非迭代重构拟合离焦剪切 b。')
        self.details = button('拟合曲线', self.fit_dialog, 'link')
        v.addLayout(row((self.joint, 1), self.details))
        self.fit_note = label('', 'muted')
        self.fit_note.setWordWrap(True)
        v.addWidget(self.fit_note)
        v.addStretch()

    def hint(self, msg):
        self._hint = msg
        self.status.setText(self.t(msg))
        self.status.setToolTip(self.status.text())

    def _enable(self):
        free = self.job is None
        self.top.setEnabled(free)
        self.content.setEnabled(free and self.info is not None)
        self.axes_bar.setEnabled(free and self.info is not None)
        self.save.setEnabled(free and self.canvas.roi is not None)
        self.stop.setVisible(not free)
        self.progress.setVisible(not free)

    def run_job(self, title, work, done):
        if self.job:
            return
        self.hint(title)
        self.progress.setValue(0)
        self.job = Job(self, work)
        self._enable()
        self.job.status.connect(self.report)
        self.on_done = done
        self.job.finished.connect(self.finish_job)
        self.job.start()

    def report(self, msg, value):
        self.hint(msg)
        self.progress.setValue(value)

    def cancel(self):
        if self.job:
            self.job.requestInterruption()
            self.hint('正在取消，请稍候…')

    def finish_job(self):
        job, self.job = self.job, None
        job.wait()
        job.deleteLater()
        self._enable()
        if self.closing:
            self.close()
            return
        if self.info:
            self.axes.setCurrentIndex(self.axes.findData(self.info.spec['axes']))
        if job.error is not None:
            if self.info:
                with QSignalBlocker(self.regime):
                    self.regime.setCurrentIndex(self.regime.findData(self.info.mode))
            if isinstance(job.error, InterruptedError):
                self.hint('已取消。')
            else:
                self.hint('操作未完成。')
                self.warn(job.error)
        else:
            self.on_done(job.result)
        self.on_done = None

    def closeEvent(self, event):
        if self.job:
            self.closing = True
            self.cancel()
            event.ignore()
        else:
            self.temp.cleanup()
            event.accept()

    def warn(self, error):
        box = W.QMessageBox(W.QMessageBox.Warning, 'iCOM Crop', '', parent=self)
        box.setTextFormat(Qt.PlainText)
        box.setText(self.t(str(error)))
        box.addButton('OK' if self.lang == 'en' else '确定', W.QMessageBox.AcceptRole)
        box.exec_()

    def dragEnterEvent(self, event):
        if not self.job and event.mimeData().hasUrls() and event.mimeData().urls()[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if not self.job:
            self.open_path(event.mimeData().urls()[0].toLocalFile())
            event.acceptProposedAction()

    def open_file(self):
        if self.job:
            return
        path, _ = W.QFileDialog.getOpenFileName(
            self, self.t('打开四维衍射数据'), self.directory,
            '4D data (*.npy *.h5 *.hdf5 *.emd *.hspy *.mat *.raw *.bin *.dat);;All files (*)'
            if self.lang == 'en' else '四维数据 (*.npy *.h5 *.hdf5 *.emd *.hspy *.mat *.raw *.bin *.dat);;所有文件 (*)')
        if path:
            self.open_path(path)

    def open_path(self, path):
        try:
            spec = choose_source(self, Path(path).expanduser().absolute())
            if spec:
                manual = spec.pop("_manual_axes", False)
                self.load(spec, manual=manual)
        except (OSError, ValueError) as e:
            self.warn(e)

    def demo(self):
        self.load(dict(path=self.demo_path, axes='YXyx'), True)

    def demo_nbed(self):
        self.load(dict(path=self.nbed_path, axes='YXyx'), True)

    def axis_dialog(self):
        if self.info and self.axis_review and not self.job:
            AxisDialog(self).exec_()

    def mirror_changed(self):
        if not self.syncing:
            self.manual_flip = True
            self.changed()

    def axis_status(self):
        if not self.axis_review:
            return
        r = self.axis_review
        state, line = r.status(self.info.spec['axes'], self.flip.isChecked(),
                               self.manual_flip, self.lang == 'en')
        warn = not r.manual and not r.detection.confident
        if not self.manual_flip and (r.mirror is None or r.mirror.choice is None):
            warn = True
        self.axis_badge.setText(state)
        self.axis_badge.setStyleSheet('background:#fff3dd;color:#83440a;' if warn else '')
        self.axis_text.setText(line)
        self.axis_text.setToolTip(line)

    def change_axes(self):
        if (self.info and not self.job and
                (self.axes.currentData() != self.info.spec['axes'] or
                 (not self.axis_review.detection.confident and not self.axis_review.manual))):
            self.load(dict(self.info.spec, axes=self.axes.currentData()), self.is_demo,
                      preserve=True, manual=True)

    def redetect(self):
        if self.info and not self.job:
            self.load(self.info.spec, self.is_demo, preserve=True, rescan=True)

    def change_regime(self):
        if self.info and not self.job and self.regime.currentData() != self.info.mode:
            self.load(self.info.spec, self.is_demo, preserve=True, manual=self.axis_review.manual,
                      keep_mirror=self.manual_flip)

    def load(self, spec, demo=False, preserve=False, manual=False, rescan=False, keep_mirror=False):
        mode = 'auto' if demo and not preserve else self.regime.currentData()
        old_info = self.info if preserve else None
        prior = self.axis_review if old_info and not rescan else None
        override = self.flip.isChecked() if keep_mirror else False

        def work(report, cancel):
            if demo and not Path(spec['path']).exists():
                report('正在生成示例…', 0.)
                generate = generate_nbed_demo if spec['path'] == self.nbed_path else generate_demo
                generate(spec['path'])
            stamp = file_stamp(spec['path'])
            if old_info:
                check_unchanged(old_info)
            if prior:
                detection = prior.detection
            else:
                def detecting(v):
                    report('正在检测扫描轴和衍射轴…', .18*v)
                detecting(0.)
                with Source(**spec) as stored:
                    detection = detect_axes(stored, detecting, cancel)
            active = dict(spec, axes=spec['axes'] if manual else detection.axes)
            with Source(**active) as source:
                report('正在定位明场盘…', .18)
                def reading(v):
                    report(f'正在读取衍射数据和计算虚拟 ADF   {v:.0%}', .18+.43*v)
                info = prepare(source, active, reading, cancel, mode)
                test_mirror = not keep_mirror and (manual or detection.confident)
                def rendering(v):
                    msg = ('正在比较镜像…' if test_mirror and .45 < v <= .55 else
                           '正在拟合离焦与夹角…' if .45 < v < .70 else '正在计算 COM 与 iCOM…')
                    report(msg, .61+.39*v)
                initial = replace(info.initial, flip_y=override)
                result = reconstruct(source, info, initial, rendering, cancel,
                                     auto=True, focus=True, detect_mirror=test_mirror)
                if stamp != file_stamp(source.path):
                    raise ValueError('读取期间源文件发生变化，请重新打开。')
                review = AxisReview(detection, manual, prior.mirror if keep_mirror else result.mirror)
                return info, result, demo, preserve, review, keep_mirror
        self.run_job('正在打开数据…', work, self.loaded)

    def loaded(self, outcome):
        previous = self.info
        (self.info, result, self.is_demo, preserve,
         self.axis_review, self.manual_flip) = outcome
        old_roi = self.canvas.roi
        transpose = False
        if preserve:
            old_axes, axes = previous.spec['axes'], self.info.spec['axes']
            preserve = indices(old_axes) == indices(axes)
            transpose = preserve and old_axes.index('Y') != axes.index('Y')
        self.syncing = True
        info = self.info
        path = Path(info.spec['path'])
        if not self.is_demo:
            self.directory = str(path.parent)
        self._file_labels()
        with QSignalBlocker(self.regime):
            self.regime.setCurrentIndex(self.regime.findData(info.mode))
        h, w, ny, nx = info.shape
        self.axes.setCurrentIndex(self.axes.findData(info.spec['axes']))
        self.disk.image = gray_image(np.log1p(info.avg), 0.1)
        self.fields['center_x'].setMaximum(nx-1)
        self.fields['center_y'].setMaximum(ny-1)
        self.fields['radius_px'].setMaximum(math.hypot(nx, ny))
        if (previous and not self.keep_scales.isChecked()
                and (previous.stamp != info.stamp or previous.spec['path'] != info.spec['path']
                     or previous.spec.get('dataset') != info.spec.get('dataset'))):
            self.clear_scales()
        self.bf_radius.setMaximum(math.hypot(nx, ny))
        self.bf_radius.setValue(info.disk[2])
        self._preview_options()
        self.highpass.setChecked(True)
        self.inverse.setChecked(False)
        self.clean.setChecked(result.filtered)
        self.syncing = False
        self.show_result(result, reset=not preserve or transpose)
        if transpose and old_roi:
            x, y, xx, yy = old_roi
            self.canvas.set_roi((y, x, yy, xx))
        self._enable()

    def _file_labels(self):
        info = self.info
        path = Path(info.spec['path'])
        en = self.lang == 'en'
        demo = self.t('分离衍射盘' if str(path) == self.nbed_path else '双层晶格')
        name = (('Example  ·  ' if en else '模拟示例  ·  ') + demo) if self.is_demo else path.name
        self.setWindowTitle(f'{name}   ·   iCOM Crop')
        self.file.setText(name)
        self.file.setToolTip(self.t('内置合成数据') if self.is_demo else str(path) + ('  '+info.spec.get('dataset','')))
        h, w, ny, nx = info.shape
        method = '4D-NBED' if info.nbed else '4D-STEM'
        scan, pattern = ('Scan', 'DP') if en else ('扫描', '衍射')
        self.facts.setText(f'{method}  /  {scan} {h} × {w}  /  {pattern} {ny} × {nx}  /  {info.dtype}  /  '
                           + size_text(math.prod(info.shape)*info.dtype.itemsize))
        self.facts.setToolTip(self.facts.text())

    def show_result(self, result, reset=False, manual=False):
        self.syncing = True
        self.result = result
        for key, q in self.fields.items():
            q.setValue(getattr(result.p, key))
        self.flip.setChecked(result.p.flip_y)
        fallback = self.info.nbed and bool(result.notice)
        if fallback and not manual:
            self.mode.setCurrentIndex(self.mode.findData(self.info.fallback))
        else:
            self.mode.setCurrentIndex(0)
        self._fit_labels()
        self.syncing = False
        self.changed()
        self.render(reset=reset)
        self.on_roi(self.canvas.roi)
        self.hint('左键框选或移动    ·    Shift 拖动重画    ·    滚轮缩放    ·    右键平移    ·    Esc 清除')

    def _fit_labels(self):
        en = self.lang == 'en'
        result = self.result
        fit = result.fit
        fallback = self.info.nbed and bool(result.notice)
        self.advisory.setVisible(fallback)
        message = ('Defocus undetermined. No correction applied. ' if en else '离焦未定，未应用补偿。')
        self.advisory.setText(message + self.t(result.notice) if fallback else '')
        self.focus_state.setStyleSheet('background:#fff3dd;color:#83440a;' if fallback else '')
        evidence = ('Virtual ADF uses scattering outside the BF disk in this scan. The selected direction '
                    'assumes positive correlation between projected potential and scattering.' if en else
                    '虚拟 ADF 来自同一数组的明场盘外散射。假设样品投影势与散射强度正相关，用带通相关系数选择方向。')
        self.evidence.setToolTip(self.t(result.direction) + '\n' + evidence)
        self.details.setEnabled(fit is not None)
        if fit and self.info.nbed and fit.resolved:
            msg = (f'Both radii and regions passed  ·  Agreement {fit.agreement:.3f}' if en else
                   f'双半径与分区检查通过  ·  视差拟合度 {fit.agreement:.3f}')
        elif fit and fit.near_focus:
            msg = 'Near focus. Weak parallax makes the sign uncertain.' if en else '近焦  ·  视差弱，离焦符号需谨慎解读'
        elif fit:
            msg = (f'Minimum curl  ·  Agreement {fit.agreement:.3f}' if en else
                   f'最小旋度  ·  视差拟合度 {fit.agreement:.3f}')
        elif fallback:
            msg = ('Choose a preview or enter defocus manually. Zero means correction is off.' if en else
                   '可切换预览或手动输入离焦。0 仅表示关闭补偿。')
        elif result.notice:
            msg = 'No correction applied. Hover for details.' if en else '未补偿离焦，悬停查看原因'
        else:
            msg = 'Manual settings. Refit to restore automatic values.' if en else '当前使用手动参数，可重新拟合'
        self.fit_note.setText(msg)
        self.fit_note.setToolTip(self.t(result.notice) if result.notice else msg)
        self.fit_note.setStyleSheet('color:#95560d;' if result.notice or (fit and fit.near_focus) else 'color:#586e7e;')

    def render(self, *_, reset=False):
        if self.syncing or self.result is None:
            return
        i = self.mode.currentIndex()
        p = self.result.p
        if i < 2:
            a = self.result.corrected if i == 0 else self.result.plain
            if self.highpass.isChecked():
                a = a-gaussian_filter(a, 4)
            b = p.shear if i == 0 else 0.
            cal = self.calibration()
            nm = cal.defocus_nm(b)
            focus = f'Δf  {nm:+.3f} nm' if nm is not None else f'b  {b:+.4f}'
            if self.info.nbed and self.result.notice:
                focus = 'Δf unknown, uncorrected' if self.lang == 'en' else 'Δf 未定，未补偿'
            extra = '  ·  ' + self.t('镜像 qy') if p.flip_y else ''
            h, w = self.info.shape[:2]
            size = (f'{w*cal.step_nm:.3g} × {h*cal.step_nm:.3g} nm' if cal.step_nm else f'{w} × {h} px')
            self.summary.setText(f'θ  {p.rotation_deg:+.3f}°    ·    {focus}{extra}    ·    {size}')
        else:
            name, a = self.info.refs[i-2]
            description = {'虚拟 BF': '明场盘内', 'Bragg 暗场': '分离衍射盘内'}.get(name, '明场盘外')
            self.summary.setText(f'{self.t(name)}    ·    Fraction of total dose    ·    Scan axes only' if self.lang == 'en'
                                 else f'{name}    ·    {description}强度占总剂量的比例    ·    仅裁剪扫描轴')
        self.highpass.setEnabled(i < 2)
        img = gray_image(a)
        if self.inverse.isChecked():
            img.invertPixels()
        self.canvas.set_data(img, p, reset)

    def parameters(self):
        return Parameters(**{k: q.value() for k, q in self.fields.items()}, flip_y=self.flip.isChecked())

    def calibration(self):
        return Calibration(**{k: q.value() for k, q in self.scales.items()},
                           disk_radius=self.bf_radius.value())

    def clear_scales(self):
        for editor in self.scales.values():
            with QSignalBlocker(editor):
                editor.setValue(0)
        self.scale_changed()

    def scale_changed(self):
        if self.syncing or self.result is None:
            return
        # Re-label the same measured shear, keeping the scan image and ROI fixed.
        self.changed()
        self.render()
        self.on_roi(self.canvas.roi)

    def edit_defocus(self, nm):
        cal = self.calibration()
        if not self.syncing and cal.nm_per_shear:
            self.fields['shear'].setValue(cal.shear_for(nm))

    def display_calibration(self, shear):
        cal = self.calibration()
        wave, angle = cal.wavelength_pm, cal.angle_per_pixel_mrad
        wave = f'{wave:.4f} pm' if wave else '—'
        angle = f'{angle:.4f} mrad/px' if angle else '—'
        en = self.lang == 'en'
        self.scale_note.setText(f'λ  {wave}    ·    Angular pitch  {angle}' if en else
                                f'波长 {wave}    ·    角采样 {angle}')
        nm = cal.defocus_nm(shear)
        if nm is None:
            self.focus_stack.setCurrentWidget(self.fields['shear'])
            self.focus_unit.setText(self.t('剪切 b'))
            missing = [name for name, val in (('半角', cal.semiangle_mrad), ('步长', cal.step_nm),
                                              ('明场盘半径', cal.disk_radius)) if not val]
            fields = ', '.join(map(self.t, missing))
            self.edge.setText(f'For nm, enter {fields}.' if en else f'填写{"、".join(missing)}后显示离焦量 (nm)')
        else:
            # Never feed the rounded number shown by Qt back into a fitted shear.
            with QSignalBlocker(self.defocus):
                self.defocus.setValue(nm)
            self.focus_stack.setCurrentWidget(self.defocus)
            self.focus_unit.setText('Δf (nm)')
            self.edge.setText(f'Shear b  {shear:+.5f}    ·    Edge shift  {shear*cal.disk_radius:+.2f} px' if en else
                              f'剪切 b  {shear:+.5f}    ·    盘缘位移  {shear*cal.disk_radius:+.2f} px')

    def changed(self):
        if self.syncing:
            return
        p = self.parameters()
        self.display_calibration(p.shear)
        self.axis_status()
        self.disk.mask = (p.center_x, p.center_y, p.radius_px)
        self.disk.update()
        if self.result is not None:
            dirty = (self.result.p != p or self.clean.isChecked() != self.result.filtered
                     or (self.info.nbed and self.bf_radius.value() != round(self.info.disk[2], 6)))
            self.apply_button.setText(self.t('更新 iCOM  ·  参数已修改' if dirty else '更新 iCOM'))
            self.focus_state.setText(self.t('待更新' if dirty else
                                     '分区验证通过' if self.result.fit and self.info.nbed and self.result.resolved else
                                     '自动拟合' if self.result.fit else
                                     '离焦未定' if self.result.notice and self.info.nbed else
                                     '未补偿' if self.result.notice else '手动设置'))
            if dirty:
                self.evidence.setText(self.t('参数已修改，当前图仍为上次结果'))
                self.evidence.setStyleSheet('color:#95560d;')
            else:
                evidence = self.t(self.result.direction)
                if self.info.nbed and self.lang == 'en':
                    evidence = evidence.replace('Inner ADF', 'Inner').replace('Outer ADF', 'Outer').replace('r=', '')
                elif self.info.nbed:
                    evidence = evidence.replace('ADF 内环  r=', '内环 ').replace('ADF 外环  r=', '外环 ')
                self.evidence.setText(evidence)
                self.evidence.setStyleSheet('color:#007464;' if self.result.resolved else 'color:#95560d;')

    def pick_center(self, x, y):
        self.fields['center_x'].setValue(x)
        self.fields['center_y'].setValue(y)

    def detect_disk(self):
        x, y, r = self.info.detected or self.info.disk
        self.pick_center(x, y)
        self.fields['radius_px'].setValue(round(1.12*r, 3))
        self.bf_radius.setValue(r)

    def auto(self):
        self.refresh(True)

    def fit_both(self):
        self.refresh(True, focus=True)

    def fit_dialog(self):
        if self.result and self.result.fit:
            FocusDialog(self.result.fit, self).exec_()

    def turn(self):
        if (self.result.fit and self.parameters() == self.result.p and
                self.clean.isChecked() == self.result.filtered):
            self.refresh(False, swap=True)
            return
        q = self.fields['rotation_deg']
        q.setValue(reverse(q.value()))
        self.refresh(False)

    def apply(self):
        self.refresh(False)

    def refresh(self, auto, focus=False, swap=False):
        if self.job or not self.info:
            return
        # A shortcut or a non-focusable button may run before focusOutEvent.
        # Commit pending text in the visible editor before taking the snapshot.
        for editor in (*self.scales.values(), self.bf_radius, *self.fields.values(), self.defocus):
            if editor.isVisible() and editor.lineEdit().isModified():
                editor.interpretText()
        info, old, p, clean = self.info, self.result, self.parameters(), self.clean.isChecked()
        disk = (p.center_x, p.center_y, self.bf_radius.value())
        rebuild = info.nbed and disk != (info.initial.center_x, info.initial.center_y, round(info.disk[2], 6))
        def work(report, cancel):
            check_unchanged(info)
            with Source(**info.spec) as src:
                current = info
                if rebuild:
                    current = prepare(src, info.spec, lambda v: report('正在更新虚拟探测器…', .65*v),
                                      cancel, info.mode, disk_override=disk)
                def update(v):
                    report('正在拟合离焦与夹角…' if focus else
                           ('正在估角并更新预览…' if auto else '正在计算 iCOM…'),
                           .65 + .35*v if rebuild else v)
                preview = reconstruct(src, current, p, update, cancel, None if rebuild else old,
                                      auto, clean, focus=focus, strict=focus, swap=swap)
                check_unchanged(info)
                return current, preview
        def done(outcome):
            self.info, preview = outcome
            if rebuild:
                self._preview_options()
            self.show_result(preview, manual=not auto)
        self.run_job('正在更新预览…', work, done)

    def select_all(self):
        h, w = self.info.shape[:2]
        self.canvas.set_roi((0, 0, w, h))

    def on_roi(self, roi):
        if not self.info:
            return
        h, w, ny, nx = self.info.shape
        a, b, c, d = roi or (0, 0, w, h)
        for q, lo, hi, value in zip(self.boxes, (0, 0, 1, 1), (w-1, h-1, w-a, h-b), (a, b, c-a, d-b)):
            q.blockSignals(True)
            q.setRange(lo, hi)
            q.setValue(value)
            q.blockSignals(False)
        if roi:
            size = size_text((c-a)*(d-b)*nx*ny*self.info.dtype.itemsize)
            self.out_text.setText(f'[{d-b}, {c-a}, {ny}, {nx}]    ·    {self.info.dtype}    ·    {size}')
            step = self.calibration().step_nm
            span = f'   ·   {(c-a)*step:.5g} × {(d-b)*step:.5g} nm' if step else ''
            self.out_text.setToolTip(f'data[{b}:{d}, {a}:{c}, :, :]   ·   {self.info.dtype}{span}')
        else:
            self.out_text.setText(self.t('拖动框选，或输入起点和宽高'))
            self.out_text.setToolTip('')
        self.save.setEnabled(bool(roi) and self.job is None)

    def edit_roi(self):
        if self.info:
            x, y, w, h = (q.value() for q in self.boxes)
            self.canvas.set_roi((x, y, min(x+w, self.info.shape[1]), min(y+h, self.info.shape[0])))

    def save_as(self):
        if self.job or not self.info or not self.canvas.roi:
            return
        x, y, xx, yy = self.canvas.roi
        stem = 'demo' if self.is_demo else Path(self.info.spec['path']).stem
        dest = Path(self.directory)/f'{stem}_x{x}_y{y}_{xx-x}x{yy-y}.npy'
        path, kind = W.QFileDialog.getSaveFileName(
            self, self.t('另存四维数据…'), str(dest), 'NumPy (*.npy);;HDF5 (*.h5 *.hdf5)',
            options=W.QFileDialog.DontConfirmOverwrite)
        if not path:
            return
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix('.h5' if kind.startswith('HDF') else '.npy')
        if target.suffix.lower() not in ['.npy', '.h5', '.hdf5']:
            return self.warn('请选择 .npy、.h5 或 .hdf5 扩展名。')
        if target.exists():
            if target.samefile(self.info.spec['path']):
                return self.warn('不能覆盖源文件，请另选保存路径。')
            box = W.QMessageBox(W.QMessageBox.Question, self.t('确认替换'), '', parent=self)
            box.setTextFormat(Qt.PlainText)
            box.setText(('Replace the existing file?' if self.lang == 'en' else '是否替换已有文件？') + '\n' + str(target))
            replace = box.addButton('Replace' if self.lang == 'en' else '替换', W.QMessageBox.AcceptRole)
            cancel = box.addButton(self.t('取消'), W.QMessageBox.RejectRole)
            box.setDefaultButton(cancel)
            box.exec_()
            if box.clickedButton() is not replace:
                return
        self.export(target)

    def export(self, target):
        info, roi = self.info, self.canvas.roi
        cal = self.calibration()
        # HDF5 attributes describe the displayed result, never unapplied edits.
        if info.nbed:
            cal = Calibration(cal.voltage_kv, cal.semiangle_mrad, cal.step_nm, info.disk[2])
        metadata = dict(asdict(self.result.p), preview_cleanup=self.result.filtered,
                        direction=self.result.direction, synthetic=self.is_demo,
                        calibration=asdict(cal), wavelength_pm=cal.wavelength_pm,
                        angle_per_pixel_mrad=cal.angle_per_pixel_mrad,
                        processing_mode='4D-NBED' if info.nbed else '4D-STEM',
                        preview_image=self.mode.currentData(),
                        focus_status=('undetermined' if self.result.notice else
                                      'fitted' if self.result.fit else 'manual'),
                        focus_notice=self.result.notice,
                        defocus_nm=None if self.result.notice else cal.defocus_nm(self.result.p.shear),
                        convention='xy screen, clockwise detector to scan, b = scan pixels per detector pixel, df = -C10')
        if self.result.fit:
            metadata['focus_fit'] = asdict(self.result.fit)
            if cal.nm_per_shear is not None:
                metadata['focus_fit']['grid_nm'] = [cal.defocus_nm(b) for b in self.result.fit.grid]
        def work(report, cancel):
            check_unchanged(info)
            with Source(**info.spec) as src:
                def update(v):
                    report(f'正在另存原始四维数据   {v:.0%}', v)
                save_crop(src, target, roi, metadata, update, cancel)
            return Path(target)
        def done(path):
            self.hint(f'已保存   {path}')
            self.directory = str(path.parent)
        self.run_job('正在保存…', work, done)

    def help(self):
        box = W.QMessageBox(W.QMessageBox.Information, self.t('iCOM Crop 使用说明'), '', parent=self)
        box.setTextFormat(Qt.PlainText)
        box.setText(HELP if self.lang == 'en' else
            '1. 打开四维数组后自动拟合。核对扫描轴 Y、X 和衍射轴 qy、qx，默认两平面内部等距采样。'
            '点击平均衍射图可定心。积分半径为 0 时使用全盘。\n\n'
            '2. 输入会聚半角 (mrad) 和扫描步长 (nm)，核对明场盘半径，即可把离焦剪切 b 换算成 nm。'
            '加速电压 (kV) 用于计算电子波长。0 表示未填。勾选“跨文件沿用”可复用三项输入。\n\n'
            '3. 直接修改 Δf (nm)，按回车或点“更新 iCOM”。Δf = −C10，设 0 关闭补偿。'
            '点击“拟合离焦与夹角”可重新自动拟合。修改标定时保持像素剪切不变。\n\n'
            '4. 从衍射转到扫描，顺时针为正。最小旋度给出相差 180° 的方向，按投影势与虚拟 ADF 正相关选支。'
            '联合拟合后切换 180° 会同时反转离焦符号。\n\n'
            '5. 拖动框选，拖边框调整，方向键微调。X、Y 从 0 开始。另存只裁剪原始扫描轴，'
            '完整保留衍射图和数据类型。\n\n'
            '6. 小会聚角、衍射盘分离时选 4D-NBED。自动识别仅依据盘形，必要时手动切换。'
            '该模式验证视差、拟合半径、扫描分区和双环方向。未通过时自动显示虚拟 ADF，'
            '也可从实空间菜单切换预览。离焦未定时输入框的 0 表示未补偿。\n\n'
            '7. 打开文件时自动识别两组轴并比较镜像。证据不足时沿用原始顺序、关闭镜像。'
            '点“检测详情”核对。可手动修改轴序或镜像后重新拟合。“自动检测轴序”恢复自动设置。')
        box.addButton(self.t('关闭'), W.QMessageBox.AcceptRole)
        box.exec_()


def check_unchanged(info):
    if file_stamp(info.spec['path']) != info.stamp:
        raise ValueError('源文件自打开后已改变。请重新打开并核对选区。')


def make_app():
    W.QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    W.QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = W.QApplication([sys.argv[0]])
    app.setApplicationName('iCOM Crop')
    app.setApplicationVersion('1.3.1')
    app.setStyle('Fusion')
    palette = app.style().standardPalette()
    palette.setColor(QPalette.Highlight, QColor('#007f72'))
    palette.setColor(QPalette.HighlightedText, QColor('#ffffff'))
    palette.setColor(QPalette.Window, QColor('#f6f8fa'))
    app.setPalette(palette)
    app.setStyleSheet(STYLE.replace('ICONDIR', (Path(__file__).resolve().parent/'icons').as_posix()))
    return app


def smoke_test(app):
    """Exercise Qt, the actual load worker, fit, ROI and save without native dialogs."""
    gui = MainWindow(startup=False)
    gui.show()
    gui.warn = lambda msg: (_ for _ in ()).throw(RuntimeError(str(msg)))
    def wait():
        while gui.job:
            gui.job.wait(10)
            app.processEvents()
        app.processEvents()
    try:
        gui.demo()
        wait()
        if gui.calibration().nm_per_shear is not None:
            raise RuntimeError('未输入实验参数时不应有 nm 标定')
        for key, value in dict(voltage_kv=80., semiangle_mrad=25., step_nm=.025).items():
            gui.scales[key].setValue(value)
        gui.fit_both()
        wait()
        fit = gui.result.fit
        if not fit or not fit.resolved or abs(fit.angle-32) > 2 or abs(fit.shear-2/3) > .07:
            raise RuntimeError('示例离焦拟合异常')
        if (abs(gui.defocus.value() - fit.shear*gui.info.disk[2]) > 1e-4
                or abs(gui.calibration().wavelength_pm - 4.1757) > .001):
            raise RuntimeError('离焦换算或电子波长计算异常')
        dlg = FocusDialog(fit, gui)
        dlg.show()
        app.processEvents()
        dlg.grab()
        dlg.close()
        gui.canvas.set_roi((10, 6, 18, 17))
        if gui.lang != 'en' or gui.mode.itemText(1) != 'Uncorrected iCOM':
            raise RuntimeError('The default language should be English')
        gui.language.setCurrentIndex(gui.language.findData('zh'))
        if gui.mode.itemText(1) != '未补偿 iCOM' or gui.canvas.roi != (10, 6, 18, 17):
            raise RuntimeError('Language change failed to retain the crop')
        gui.language.setCurrentIndex(gui.language.findData('en'))
        if gui.result.fit is not fit or gui.lang != 'en' or gui.job:
            raise RuntimeError('Language change should retain the fitted result')
        if (not gui.axis_review.detection.confident or gui.result.p.flip_y
                or gui.axis_review.mirror.choice is not False):
            raise RuntimeError('Axis or mirror detection failed on the lattice example')
        review = AxisDialog(gui)
        review.show()
        app.processEvents()
        review.grab()
        review.close()
        gui.defocus.setValue(-3.125)
        gui.apply()
        wait()
        if (abs(gui.result.p.shear*gui.info.disk[2] + 3.125) > 1e-4
                or gui.canvas.roi != (10, 6, 18, 17)
                or np.array_equal(gui.result.plain, gui.result.corrected)):
            raise RuntimeError('手动调焦或保留选区异常')
        target = Path(gui.temp.name)/'test.npy'
        gui.export(target)
        wait()
        ref = np.load(gui.demo_path, mmap_mode='r')[6:17, 10:18]
        if not np.array_equal(np.load(target), ref):
            raise RuntimeError('导出内容不一致')
        del ref
        gui.demo_nbed()
        wait()
        if (not gui.info.nbed or not gui.result.notice or gui.result.p.shear
                or gui.mode.currentText() != 'Virtual ADF'):
            raise RuntimeError('4D-NBED 离焦可靠性判断或虚拟 ADF 回退异常')
    finally:
        gui.close()
    return 0


if __name__ == '__main__':
    if '--smoke-test' in sys.argv:
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        sys.exit(smoke_test(make_app()))
    app = make_app()
    path = next((arg for arg in sys.argv[1:] if not arg.startswith('-')), None)
    gui = MainWindow(path, settings=QSettings('iCOM Crop', 'iCOM Crop'))
    gui.show()
    sys.exit(app.exec_())
