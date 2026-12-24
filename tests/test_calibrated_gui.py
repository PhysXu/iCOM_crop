"""Headless calibration, signed focus editing and raw ROI export."""
import json
import os
from pathlib import Path
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import h5py
import numpy as np
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from icom_crop import MainWindow, FocusDialog, Curve, make_app


class CalibratedGuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or make_app()

    def setUp(self):
        self.win = MainWindow(startup=False)
        self.addCleanup(self.win.close)
        self.errors = []
        self.win.warn = self.errors.append
        self.win.show()

    def wait(self):
        start = time.monotonic()
        while self.win.job:
            self.assertLess(time.monotonic() - start, 90.)
            self.win.job.wait(15)
            self.app.processEvents()
        self.app.processEvents()
        self.assertEqual(self.errors, [])

    def test_units_manual_focus_and_crops(self):
        g = self.win
        g.demo()
        self.wait()
        orig = g.result
        self.assertIsNotNone(orig.fit)
        self.assertIs(g.focus_stack.currentWidget(), g.fields['shear'])
        roi = (12, 7, 28, 21)
        g.canvas.set_roi(roi)
        g.scales['semiangle_mrad'].setValue(20)
        self.assertIs(g.focus_stack.currentWidget(), g.fields['shear'])
        g.scales['step_nm'].setValue(.032)
        self.assertIs(g.focus_stack.currentWidget(), g.defocus)
        expected = orig.p.shear * g.info.disk[2] * 1000 * .032 / 20
        self.assertAlmostEqual(g.defocus.value(), expected, delta=1e-5)
        self.assertIn('Δf', g.summary.text())
        self.assertEqual(g.parameters(), orig.p)
        g.scales['voltage_kv'].setValue(200)
        self.assertIn('2.5079 pm', g.scale_note.text())
        self.assertAlmostEqual(g.defocus.value(), expected, delta=1e-5)
        g.scales['step_nm'].setValue(.016)
        self.assertAlmostEqual(g.defocus.value(), expected/2, delta=1e-5)
        self.assertIs(g.result.corrected, orig.corrected)
        self.assertEqual(g.canvas.roi, roi)
        g.bf_radius.setValue(8.)
        self.assertAlmostEqual(g.defocus.value(), orig.p.shear*6.4, delta=1e-5)
        self.assertEqual(g.parameters().radius_px, orig.p.radius_px)
        dlg = FocusDialog(orig.fit, g)
        self.assertAlmostEqual(dlg.findChild(Curve).scale, 6.4)
        dlg.close()
        g.defocus.selectAll()
        QTest.keyClicks(g.defocus, '-2.4')
        # Emulate activating the button without sending a prior focus-out.
        g.apply_button.click()
        self.wait()
        self.assertAlmostEqual(g.result.p.shear, -.375)
        self.assertFalse(np.array_equal(g.result.corrected, orig.corrected))
        self.assertIsNone(g.result.fit)
        self.assertEqual(g.canvas.roi, roi)
        g.defocus.selectAll()
        QTest.keyClicks(g.defocus, '0')
        QTest.keyClick(g.defocus, Qt.Key_Return)
        self.wait()
        self.assertEqual(g.result.p.shear, 0.)
        np.testing.assert_array_equal(g.result.corrected, g.result.plain)
        g.joint.click()
        self.wait()
        self.assertEqual(g.result.p, orig.p)
        self.assertEqual(g.canvas.roi, roi)
        g.turn()
        self.wait()
        self.assertAlmostEqual(g.defocus.value(), -orig.p.shear*6.4, delta=1e-5)
        # A pending manual edit must not alter stored values or the applied
        # reconstruction parameters attached to the HDF5 dataset.
        g.defocus.setValue(1.25)
        dump = Path(g.temp.name) / 'crop.h5'
        g.export(dump)
        self.wait()
        raw = np.load(g.demo_path, mmap_mode='r')[7:21, 12:28]
        with h5py.File(dump) as f:
            out = f['data']
            self.assertEqual(out.dtype, raw.dtype)
            self.assertEqual(out.shape, raw.shape)
            self.assertEqual(out[...].tobytes(), raw.tobytes())
            params = json.loads(out.attrs['metadata_json'])
            self.assertEqual(params['calibration']['voltage_kv'], 200)
            self.assertAlmostEqual(params['defocus_nm'], -orig.p.shear*6.4)
            self.assertEqual(len(params['focus_fit']['grid_nm']), 65)
        del raw
        g.clear_scales()
        self.assertIsNone(g.calibration().nm_per_shear)
        self.assertIs(g.focus_stack.currentWidget(), g.fields['shear'])

    def test_opt_in_scale_reuse(self):
        g = self.win
        base = Path(g.temp.name)
        for i in range(3):
            path = base / f'tiny{i}.npy'
            np.save(path, np.ones((12, 16, 8, 8), dtype='uint16') * (i+1))
            g.open_path(str(path))
            self.wait()
            self.assertEqual(g.scales['step_nm'].value(), .03 if i == 2 else 0.)
            self.assertEqual(g.bf_radius.value(), 0.)
            g.scales['step_nm'].setValue(.03)
            g.scales['semiangle_mrad'].setValue(25.)
            self.assertIsNone(g.calibration().nm_per_shear)
            g.bf_radius.setValue(3)
            self.assertAlmostEqual(g.calibration().nm_per_shear, 3.6)
            g.keep_scales.setChecked(i == 1)
