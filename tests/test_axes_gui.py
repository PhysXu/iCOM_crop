"""Automatic grouping, mirror abstention, user overrides and export through Qt."""
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import numpy as np
from PyQt5 import QtWidgets as W

from icom_crop import AxisDialog, MainWindow, make_app
from icom_core import Parameters
from icom_demo import generate_demo
from icom_orientation import assess_mirror


class TestMirror(unittest.TestCase):
    def test_no_gradients_or_uniaxial_structure_abstains(self):
        y, x = np.indices((64, 64))
        for signals in [(x*0., y*0.), (np.sin(x), y*0.)]:
            out = assess_mirror(None, Parameters(0., 0.), 0., signals,
                                None, {}, lambda v: None, None)
            self.assertIsNone(out.choice)
            self.assertEqual(out.reason, 'weak')

    def test_phase_gates_and_conflict(self):
        rng = np.random.default_rng(65)
        y, x = np.gradient(rng.standard_normal((64, 64)))
        p = Parameters(4., 4.)
        for phase, expected in [((.03, .96, .8, .81), None),
                                ((.03, .96, .02, .81), False),
                                ((.03, .96, .8, .01), False),
                                ((.96, .03, .8, .81), False)]:
            with patch('icom_orientation.parallax_scores', return_value=phase):
                out = assess_mirror(None, p, 4., (x, y), None, {}, lambda v: None, None)
                self.assertIs(out.choice, expected)
                if expected is None:
                    self.assertEqual(out.reason, 'conflict')


class TestAxisWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or make_app()

    def setUp(self):
        self.g = MainWindow(startup=False)
        self.errors = []
        self.g.warn = self.errors.append
        self.g.show()
        self.addCleanup(self.g.close)

    def wait(self):
        start = time.monotonic()
        while self.g.job:
            self.g.job.wait(15)
            self.app.processEvents()
            self.assertLess(time.monotonic()-start, 100.)
        self.app.processEvents()
        self.assertFalse(self.errors)

    def test_ambiguous_and_explicit_axes(self):
        g = self.g
        src = Path(g.temp.name)/'constant.npy'
        np.save(src, np.ones((20, 24, 12, 16), dtype='f'))
        g.open_path(str(src))
        self.wait()
        self.assertFalse(g.axis_review.detection.confident)
        self.assertEqual(g.axis_badge.text(), 'Check axes')
        self.assertEqual(g.axes.currentData(), 'YXyx')
        self.assertFalse(g.result.p.flip_y)
        self.assertIsNone(g.axis_review.mirror)
        g.canvas.set_roi((5, 3, 11, 8))
        g.axes.setCurrentIndex(g.axes.findData('yxYX'))
        g.change_axes()
        self.wait()
        self.assertEqual(g.info.shape, (12, 16, 20, 24))
        self.assertIsNone(g.canvas.roi)
        self.assertEqual(g.axis_badge.text(), 'Manual axes')
        self.assertIsNone(g.axis_review.mirror.choice)
        g.detect_button.click()
        self.wait()
        self.assertEqual(g.axes.currentData(), 'YXyx')
        self.assertFalse(g.axis_review.manual)

    def test_interleaved_mirrored_file_and_redetect(self):
        g = self.g
        src = Path(g.temp.name)/'interleaved.npy'
        generate_demo(g.demo_path)
        a = np.load(g.demo_path, mmap_mode='r')
        # Reversed detector Y, stored as qy, Y, qx, X.
        np.save(src, a[:, :, ::-1, :].transpose(2, 0, 3, 1))
        del a
        g.open_path(str(src))
        self.wait()
        self.assertEqual(g.axes.currentData(), 'yYxX')
        self.assertTrue(g.result.p.flip_y)
        self.assertTrue(g.axis_review.mirror.choice)
        self.assertAlmostEqual(g.result.p.rotation_deg, 32., delta=1.)
        self.assertAlmostEqual(g.result.p.shear, 2/3, delta=.08)
        roi = (5, 3, 17, 12)
        g.canvas.set_roi(roi)
        g.scales['step_nm'].setValue(.021)
        for lang, title in [('zh', '轴序检测'), ('en', 'Axis detection')]:
            g.set_language(lang)
            dlg = AxisDialog(g)
            self.assertEqual(dlg.windowTitle(), title)
            self.assertEqual([w.rowCount() for w in dlg.findChildren(W.QTableWidget)], [6, 2])
            dlg.close()
        path = Path(g.temp.name)/'crop.npy'
        g.export(path)
        self.wait()
        original = np.load(src, mmap_mode='r')[:, 3:12, :, 5:17].transpose(1, 3, 0, 2)
        self.assertEqual(np.load(path).tobytes(), original.tobytes())
        del original
        g.axes.setCurrentIndex(g.axes.findData('yXxY'))
        g.change_axes()
        self.wait()
        self.assertTrue(g.axis_review.manual)
        self.assertFalse(g.result.p.flip_y)
        self.assertEqual(g.canvas.roi, (3, 5, 12, 17))
        self.assertEqual(g.scales['step_nm'].value(), .021)
        g.flip.click()
        g.apply()
        self.wait()
        self.assertTrue(g.result.p.flip_y)
        self.assertTrue(g.manual_flip)
        g.detect_button.click()
        self.wait()
        self.assertFalse(g.manual_flip)
        self.assertEqual(g.axes.currentData(), 'yYxX')
        self.assertTrue(g.result.p.flip_y)
        self.assertEqual(g.canvas.roi, roi)
