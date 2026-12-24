"""User-facing NBED state changes, including the raw 4D export contract."""
import json
import os
from pathlib import Path
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import h5py
import numpy as np
from PyQt5.QtWidgets import QApplication

from icom_crop import MainWindow, make_app
from icom_preview import _read_tiles


class NbedWindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or make_app()

    def setUp(self):
        self.g = MainWindow(startup=False)
        self.addCleanup(self.g.close)
        self.errors = []
        self.g.warn = self.errors.append
        self.g.show()

    def wait(self):
        start = time.monotonic()
        while self.g.job:
            self.g.job.wait(20)
            self.app.processEvents()
            self.assertLess(time.monotonic()-start, 90)
        self.app.processEvents()
        self.assertFalse(self.errors)

    def test_fallback_reanalysis_and_crop(self):
        g = self.g
        g.demo_nbed()
        self.wait()
        self.assertTrue(g.info.nbed)
        self.assertAlmostEqual(g.info.disk[2], 3.9, delta=.25)
        self.assertTrue(g.result.notice)
        self.assertIsNone(g.result.fit)
        self.assertTrue(g.advisory.isVisible())
        self.assertEqual(g.mode.currentText(), 'Virtual ADF')
        self.assertEqual(g.result.p.shear, 0.)
        self.assertTrue(g.result.resolved, g.result.direction)
        self.assertAlmostEqual(g.result.p.rotation_deg, 38., delta=3.)
        self.assertEqual(len(g.info.direction_refs), 2)
        roi = (9, 10, 19, 23)
        g.canvas.set_roi(roi)
        g.scales['semiangle_mrad'].setValue(4)
        g.scales['step_nm'].setValue(.7)
        for name in ('Bragg dark field', 'Virtual BF', 'Uncorrected iCOM', 'Virtual ADF'):
            g.mode.setCurrentText(name)
            self.assertEqual(g.mode.currentText(), name)
            self.assertEqual(g.canvas.roi, roi)
        g.defocus.setValue(-44)
        g.apply()
        self.wait()
        self.assertEqual(g.mode.currentText(), 'iCOM')
        self.assertFalse(g.advisory.isVisible())
        self.assertLess(g.result.p.shear, 0.)
        g.fit_both()
        self.wait()
        self.assertEqual(g.mode.currentText(), 'Virtual ADF')
        self.assertEqual(g.canvas.roi, roi)
        self.assertTrue(g.result.notice)
        self.assertEqual(g.result.p.shear, 0.)
        path = Path(g.temp.name)/'roi.h5'
        g.export(path)
        self.wait()
        raw = np.load(g.nbed_path, mmap_mode='r')[10:23, 9:19]
        with h5py.File(path) as f:
            data = f['data']
            self.assertEqual(data.shape, raw.shape)
            self.assertEqual(data.dtype, raw.dtype)
            self.assertEqual(data[...].tobytes(), raw.tobytes())
            meta = json.loads(data.attrs['metadata_json'])
            self.assertEqual(meta['processing_mode'], '4D-NBED')
            self.assertEqual(meta['focus_status'], 'undetermined')
            self.assertIsNone(meta['defocus_nm'])
        del raw
        for code in ('stem', 'nbed'):
            g.regime.setCurrentIndex(g.regime.findData(code))
            self.wait()
            self.assertEqual(g.info.nbed, code == 'nbed')
            self.assertEqual(g.canvas.roi, roi)
        self.assertEqual(g.mode.currentText(), 'Virtual ADF')
        old = g.info.disk[2]
        g.bf_radius.setValue(3.1)
        g.fit_both()
        self.wait()
        self.assertEqual(g.info.disk[2], 3.1)
        self.assertEqual(g.canvas.roi, roi)
        g.detect_disk()
        self.assertAlmostEqual(g.bf_radius.value(), old, delta=1e-6)

    def test_chunk_coverage(self):
        class Source:
            shape = (33, 67, 64, 64)
            scan_chunks = (2, 2)
        for frames in (1, 3, 4, 127, 512):
            hits = np.zeros(Source.shape[:2], int)
            for y, yy, x, xx in _read_tiles(Source(), frames):
                self.assertLessEqual((yy-y)*(xx-x), frames)
                hits[y:yy, x:xx] += 1
            np.testing.assert_array_equal(hits, 1)
