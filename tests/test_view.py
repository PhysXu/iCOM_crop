"""离屏测试 Qt 实空间选区，坐标采用 [x0, x1) × [y0, y1)。"""
import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt5.QtGui import QMouseEvent, QWheelEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from icom_view import ScanView, gray_image


class ScanViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.view = ScanView()
        self.addCleanup(self.view.close)
        self.view.resize(664, 448)
        self.image = gray_image(np.arange(40 * 60).reshape(40, 60))
        self.scale = SimpleNamespace(scan_x_A=0.5, scan_y_A=0.5)
        self.view.set_data(self.image, self.scale, reset=True)
        self.view.show()
        self.app.processEvents()
        self.changes = []
        self.view.regionChanged.connect(self.changes.append)

    def drag(self, start, end, button=Qt.LeftButton, mods=Qt.NoModifier):
        # 离屏平台不移动系统鼠标，直接发送按钮状态完整的 Qt 事件。
        events = [
            (QEvent.MouseButtonPress, start, button, button),
            (QEvent.MouseMove, end, Qt.NoButton, button),
            (QEvent.MouseButtonRelease, end, button, Qt.NoButton),
        ]
        for kind, pos, changed, held in events:
            self.app.sendEvent(self.view, QMouseEvent(kind, pos, changed, held, mods))
        self.app.processEvents()

    def test_both_drag_directions_and_escape(self):
        # 使用当前图像的实际显示区域，独立验证两轴的取整与顺序。
        r = self.view.target()
        a = r.topLeft() + QPointF(0.205 * r.width(), 0.255 * r.height())
        b = r.topLeft() + QPointF(0.745 * r.width(), 0.815 * r.height())
        for start, end in [(a, b), (b, a)]:
            self.drag(start, end)
            self.assertEqual(self.view.roi, (12, 10, 45, 33))
            self.assertEqual(self.changes[-1], self.view.roi)
            QTest.keyClick(self.view, Qt.Key_Escape)
            self.assertIsNone(self.view.roi)
            self.assertIsNone(self.changes[-1])

    def test_move_arrows_and_clipping(self):
        v = self.view
        v.set_roi((10, 8, 40, 28))
        self.drag(v.screen(25, 18), v.screen(27, 15))
        self.assertEqual(v.roi, (12, 5, 42, 25))
        self.drag(v.screen(25, 17), v.screen(-3, 48))
        self.assertEqual(v.roi, (0, 20, 30, 40))
        for key in (Qt.Key_Left, Qt.Key_Down):
            QTest.keyClick(v, key)
            self.assertEqual(v.roi, (0, 20, 30, 40))
        QTest.keyClick(v, Qt.Key_Up)
        QTest.keyClick(v, Qt.Key_Right)
        self.assertEqual(v.roi, (1, 19, 31, 39))

    def test_handles_and_shift_redraw(self):
        v = self.view
        v.set_roi((10, 8, 40, 28))
        self.drag(v.screen(10, 8), v.screen(4, 6))
        self.assertEqual(v.roi, (4, 6, 40, 28))
        self.drag(v.screen(40, 17), v.screen(47, 12))
        self.assertEqual(v.roi, (4, 6, 47, 28))
        self.drag(v.screen(8.1, 10.2), v.screen(22.7, 19.3), mods=Qt.ShiftModifier)
        self.assertEqual(v.roi, (8, 10, 23, 20))
        self.drag(v.screen(23, 20), v.screen(1, 2))
        self.assertEqual(v.roi, (8, 10, 9, 11))

    def test_edge_pixels_and_outside_click(self):
        v = self.view
        self.drag(v.screen(-1, 8), v.screen(25, 20))
        self.assertIsNone(v.roi)
        QTest.mouseClick(v, Qt.LeftButton, pos=v.screen(0.5, 0.5).toPoint())
        self.assertEqual(v.roi, (0, 0, 1, 1))
        self.drag(v.screen(59.9, 39.9), v.screen(62, 44))
        self.assertEqual(v.roi, (59, 39, 60, 40))
        self.drag(v.screen(0, 0), v.screen(61, 41))
        self.assertEqual(v.roi, (0, 0, 60, 40))

    def test_escape_during_drag_cancels_release(self):
        v = self.view
        v.set_roi((10, 8, 40, 28))
        QTest.mousePress(v, Qt.LeftButton, pos=v.screen(15, 15).toPoint())
        QTest.keyClick(v, Qt.Key_Escape)
        QTest.mouseRelease(v, Qt.LeftButton, pos=v.screen(20, 30).toPoint())
        self.assertIsNone(v.roi)

    def test_fractional_scale_at_exact_column_boundaries(self):
        # 显示宽度 448，对应 216 列。鼠标恰在第 27 和第 135 列的左边界。
        v = self.view
        v.resize(512, 512)
        params = SimpleNamespace(scan_x_A=0.45, scan_y_A=0.45)
        v.set_data(gray_image(np.zeros((180, 216))), params, reset=True)
        self.drag(QPointF(100, 100), QPointF(324, 324))
        self.assertEqual(v.roi, (27, 19, 135, 128))

    def test_zoom_pan_and_new_preview(self):
        v = self.view
        roi = (17, 12, 43, 26)
        v.set_roi(roi)
        anchor = v.screen(28, 18)
        wheel = QWheelEvent(anchor, anchor, QPoint(), QPoint(0, 240), Qt.NoButton,
                            Qt.NoModifier, Qt.NoScrollPhase, False)
        self.app.sendEvent(v, wheel)
        self.assertGreater(v.zoom, 1)
        self.assertLess((anchor - v.screen(28, 18)).manhattanLength(), 1e-6)
        self.drag(anchor, anchor + QPointF(14, 7), button=Qt.RightButton)
        self.assertLess((anchor + QPointF(14, 7) - v.screen(28, 18)).manhattanLength(), 1e-6)
        self.assertEqual(self.changes, [roi])
        self.drag(v.screen(43, 26), v.screen(40, 24))
        v.fit()
        v.set_data(self.image, SimpleNamespace(scan_x_A=0.3, scan_y_A=0.6))
        self.assertEqual(v.roi, (17, 12, 40, 24))
        self.assertAlmostEqual(v.target().width() / v.target().height(), 0.75)
        self.drag(v.screen(20.5, 12.5), v.screen(31.5, 29.5), mods=Qt.ShiftModifier)
        self.assertEqual(v.roi, (20, 12, 32, 30))
        v.set_data(self.image, self.scale, reset=True)
        self.assertIsNone(v.roi)
