"""Qt image widgets. All selection boundaries are integer scan coordinates."""
from __future__ import annotations

import math

import numpy as np
from PyQt5.QtCore import Qt, QRectF, QPointF, pyqtSignal
from PyQt5.QtGui import QImage, QPainter, QColor, QPen, QFont, QPainterPath
from PyQt5.QtWidgets import QWidget

MINT = '#45f2cf'
INK = '#121b26'


def gray_image(data, clip=.6):
    a = np.asarray(data)
    low, high = np.nanpercentile(a, (clip, 100-clip))
    if high <= low:
        low, high = np.nanmin(a), np.nanmax(a)
    if high <= low:
        pix = np.full(a.shape, 95, dtype='u1')
    else:
        pix = np.ascontiguousarray(np.clip((a-low)*(255./(high-low)), 0, 255), dtype='u1')
    return QImage(pix.data, pix.shape[1], pix.shape[0], pix.strides[0],
                  QImage.Format_Grayscale8).copy()


def small_font(size=11):
    f = QFont('Menlo')
    f.setStyleHint(QFont.Monospace)
    f.setPixelSize(size)
    return f


class DiskView(QWidget):
    picked = pyqtSignal(float, float)

    def __init__(self, lang='en'):
        super().__init__()
        self.setFixedSize(116, 116)
        self.image = QImage()
        self.mask = (0., 0., 0.)
        self.setCursor(Qt.CrossCursor)
        self.set_language(lang)

    def set_language(self, lang):
        self.lang = lang
        self.setToolTip('抽样平均衍射图，亮度按对数显示。点击可指定衍射中心。'
                        if lang == 'zh' else
                        'Mean diffraction pattern from sampled frames, shown on a log scale. '
                        'Click to set the diffraction center.')

    def target(self):
        w, h = self.image.width(), self.image.height()
        scale = min(self.width()/max(1, w), self.height()/max(1, h))
        return QRectF((self.width()-w*scale)/2, (self.height()-h*scale)/2,
                      w*scale, h*scale), scale

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(p.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 7, 7)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor(INK))
        if self.image.isNull():
            return
        target, scale = self.target()
        p.drawImage(target, self.image)
        cx, cy, r = self.mask
        c = target.topLeft() + QPointF((cx+.5)*scale, (cy+.5)*scale)
        p.setPen(QPen(QColor(MINT), 1.35))
        if r:
            p.drawEllipse(c, r*scale, r*scale)
        for color, width in [('#122a32', 2.6), (MINT, 1.2)]:
            p.setPen(QPen(QColor(color), width))
            for d in [QPointF(4, 0), QPointF(0, 4)]:
                p.drawLine(c-d, c+d)

    def mousePressEvent(self, e):
        target, scale = self.target()
        if not self.image.isNull() and target.contains(e.localPos()):
            pt = (e.localPos()-target.topLeft())/scale
            self.picked.emit(pt.x()-.5, pt.y()-.5)


class ScanView(QWidget):
    regionChanged = pyqtSignal(object)
    hovered = pyqtSignal(str)
    zoomed = pyqtSignal(float)

    def __init__(self, lang='en'):
        super().__init__()
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(350, 270)
        self.image = QImage()
        self.roi = self.drag = None
        self.nx = self.ny = 1
        self.sx = self.sy = 0.
        self.zoom = 1.
        self.offset = QPointF()
        self.set_language(lang)

    def set_language(self, lang):
        self.lang = lang
        self.empty_hint = '将四维数据文件拖到这里' if lang == 'zh' else 'Drop a 4D data file here'
        self.update()

    def set_data(self, image, params, reset=False):
        self.image = image
        self.nx, self.ny = image.width(), image.height()
        self.sx, self.sy = 1., params.aspect
        if reset:
            self.set_roi(None)
            self.fit()
        self.update()

    def set_roi(self, roi):
        if roi != self.roi:
            self.roi = roi
            self.regionChanged.emit(roi)
            self.update()

    def fit(self):
        self.offset = QPointF()
        self.zoom = 1.
        self.zoomed.emit(self.zoom)
        self.update()

    def box(self):
        return QRectF(44, 15, self.width()-64, self.height()-48)

    def target(self):
        space = self.box()
        w, h = self.nx*(self.sx or 1.), self.ny*(self.sy or 1.)
        scale = min(space.width()/w, space.height()/h)*self.zoom
        rect = QRectF(0, 0, w*scale, h*scale)
        rect.moveCenter(space.center()+self.offset)
        return rect

    def screen(self, x, y):
        a = self.target()
        return a.topLeft()+QPointF(x*a.width()/self.nx, y*a.height()/self.ny)

    def coords(self, pos):
        a = self.target()
        x = self.nx*(pos.x()-a.left())/a.width()
        y = self.ny*(pos.y()-a.top())/a.height()
        return max(0., min(self.nx, round(x, 10))), max(0., min(self.ny, round(y, 10)))

    def _limit_pan(self):
        r, space = self.target(), self.box()
        for size, view, get, set_ in ((r.width(), space.width(), self.offset.x, self.offset.setX),
                                      (r.height(), space.height(), self.offset.y, self.offset.setY)):
            limit = max(0., (size-view)/2)
            set_(max(-limit, min(get(), limit)))

    def resizeEvent(self, event):
        self._limit_pan()

    def zoom_to(self, factor, pos=None):
        old = self.zoom
        self.zoom = max(1., min(48., self.zoom*factor))
        about = (pos if pos is not None else self.box().center()) - self.box().center()
        self.offset = about+(self.offset-about)*(self.zoom/old)
        self._limit_pan()
        self.zoomed.emit(self.zoom)
        self.update()

    def wheelEvent(self, e):
        if not self.image.isNull() and not self.drag:
            self.zoom_to(1.2**(max(-4., min(4., e.angleDelta().y()/120))), e.position())
        e.accept()

    @staticmethod
    def _ticks(n, length):
        wanted = max(1, n*76/length)
        decade = 10**math.floor(math.log10(wanted))
        step = next(m*decade for m in (1, 2, 5, 10) if m*decade >= wanted)
        return range(0, n+1, step)

    def _rulers(self, p, area):
        p.setFont(small_font())
        p.setPen(QColor('#a0b0bf'))
        rect = self.target()
        for x in self._ticks(self.nx, rect.width()):
            u = self.screen(x, 0).x()
            if area.left()-.1 <= u <= area.right()+.1:
                p.drawLine(QPointF(u, area.bottom()+2), QPointF(u, area.bottom()+6))
                p.drawText(QRectF(u-24, area.bottom()+7, 48, 18), Qt.AlignCenter, str(x))
        for y in self._ticks(self.ny, rect.height()):
            v = self.screen(0, y).y()
            if area.top()-.1 <= v <= area.bottom()+.1:
                p.drawLine(QPointF(area.left()-2, v), QPointF(area.left()-6, v))
                p.drawText(QRectF(area.left()-44, v-10, 34, 20),
                           Qt.AlignVCenter | Qt.AlignRight, str(y))

    def _handles(self):
        if not self.roi:
            return {}
        a, b, c, d = self.roi
        return {key: self.screen(x, y) for key, x, y in [
            ('lt', a, b), ('rt', c, b), ('rb', c, d), ('lb', a, d),
            ('l', a, (b+d)/2), ('r', c, (b+d)/2), ('t', (a+c)/2, b), ('b', (a+c)/2, d)]}

    def _selection(self, p, area):
        a, b, c, d = self.roi
        roi = QRectF(self.screen(a, b), self.screen(c, d))
        shade = QPainterPath()
        shade.addRect(area)
        shade.addRect(roi)
        p.save()
        p.setClipRect(area)
        p.fillPath(shade, QColor(2, 9, 17, 106))
        p.restore()
        p.setPen(QPen(QColor(MINT), 1.6))
        p.drawRect(roi)
        for pt in self._handles().values():
            p.fillRect(QRectF(pt-QPointF(3.5, 3.5), pt+QPointF(3.5, 3.5)), QColor(MINT))
        txt = f'{c-a} × {d-b}'
        tw = p.fontMetrics().horizontalAdvance(txt)+16
        left = max(area.left(), min(roi.left(), area.right()-tw))
        y = roi.top()-29 if roi.top() >= area.top()+29 else area.top()+7
        if roi.intersects(area):
            badge = QRectF(left, y, tw, 21)
            p.fillRect(badge, QColor(MINT))
            p.setPen(QColor('#092925'))
            p.drawText(badge, Qt.AlignCenter, txt)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(INK))
        if self.image.isNull():
            p.setPen(QColor('#a9bccd'))
            p.drawText(self.rect(), Qt.AlignCenter, self.empty_hint)
            return
        area = self.target().intersected(self.box())
        p.save()
        p.setClipRect(self.box())
        p.setRenderHint(QPainter.SmoothPixmapTransform,
                        self.target().width()/self.nx < 8.)
        p.drawImage(self.target(), self.image)
        p.restore()
        self._rulers(p, area)
        p.setRenderHint(p.Antialiasing)
        p.setFont(small_font(12))
        if self.roi:
            p.setClipRect(area.adjusted(-4, -4, 4, 4))
            self._selection(p, area)

    def _hit(self, pos):
        for name, pt in self._handles().items():
            if (pt-pos).manhattanLength() < 9:
                return name
        if self.roi:
            a, b, c, d = self.roi
            if QRectF(self.screen(a, b), self.screen(c, d)).contains(pos):
                return 'move'
        return 'new'

    def mousePressEvent(self, e):
        if self.image.isNull():
            return
        pos = e.localPos()
        if e.button() in (Qt.MiddleButton, Qt.RightButton):
            self.drag = ('pan', pos, self.offset)
            self.setCursor(Qt.ClosedHandCursor)
        elif e.button() == Qt.LeftButton:
            mode = 'new' if e.modifiers() & Qt.ShiftModifier else self._hit(pos)
            if mode == 'new' and not self.target().intersected(self.box()).contains(pos):
                return
            self.drag = (mode, self.coords(pos), self.roi)

    def mouseMoveEvent(self, e):
        if self.image.isNull():
            return
        pos = e.localPos()
        x, y = self.coords(pos)
        inside = self.target().intersected(self.box()).contains(pos)
        self.hovered.emit(f'X  {min(int(x), self.nx-1)}     Y  {min(int(y), self.ny-1)}' if inside else '')
        if not self.drag:
            cursor = {'move': Qt.SizeAllCursor, 'l': Qt.SizeHorCursor, 'r': Qt.SizeHorCursor,
                      'b': Qt.SizeVerCursor, 't': Qt.SizeVerCursor, 'lt': Qt.SizeFDiagCursor,
                      'rb': Qt.SizeFDiagCursor, 'rt': Qt.SizeBDiagCursor, 'lb': Qt.SizeBDiagCursor}
            self.setCursor(cursor.get(self._hit(pos), Qt.CrossCursor if inside else Qt.ArrowCursor))
            return
        mode, start, orig = self.drag
        if mode == 'pan':
            self.offset = orig + pos-start
            self._limit_pan()
            self.update()
            return
        u, v = start
        if mode == 'new':
            a = min(self.nx-1, math.floor(min(u, x)))
            b = min(self.ny-1, math.floor(min(v, y)))
            c, d = max(a+1, math.ceil(max(u, x))), max(b+1, math.ceil(max(v, y)))
        elif mode == 'move':
            a, b, c, d = orig
            dx = max(-a, min(round(x-u), self.nx-c))
            dy = max(-b, min(round(y-v), self.ny-d))
            a, b, c, d = a+dx, b+dy, c+dx, d+dy
        else:
            a, b, c, d = orig
            if 'l' in mode:
                a = min(c-1, round(x))
            if 'r' in mode:
                c = max(a+1, round(x))
            if 't' in mode:
                b = min(d-1, round(y))
            if 'b' in mode:
                d = max(b+1, round(y))
        self.set_roi((a, b, c, d))

    def mouseReleaseEvent(self, e):
        if self.drag:
            self.mouseMoveEvent(e)
        self.drag = None
        self.unsetCursor()

    def leaveEvent(self, event):
        self.hovered.emit('')

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.drag = None
            self.set_roi(None)
        elif self.roi and e.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            a, b, c, d = self.roi
            u = (e.key() == Qt.Key_Right) - (e.key() == Qt.Key_Left)
            v = (e.key() == Qt.Key_Down) - (e.key() == Qt.Key_Up)
            if a+u >= 0 and c+u <= self.nx and b+v >= 0 and d+v <= self.ny:
                self.set_roi((a+u, b+v, c+u, d+v))
        else:
            super().keyPressEvent(e)
