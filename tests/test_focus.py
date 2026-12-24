"""No filenames or microscope defocus are given to the tested estimator."""
import unittest
from dataclasses import replace
from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
from icom_core import compute_com
from icom_demo import PARAMS, generate_demo
from icom_focus import fit_focus
from icom_preview import _Buffer, suppress_spikes


class JointFitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'test.npy'
            generate_demo(path)
            cls.data = np.load(path)

    def fit(self, data, p, refs=(), cancel=None):
        src = _Buffer(data)
        dose = np.zeros(src.shape[:2])
        raw = compute_com(src, replace(p, defocus_nm=0, rotation_deg=0, flip_y=False), frame_flux=dose)
        return fit_focus(src, p, 8.15, suppress_spikes(raw), dose, refs, cancel=cancel)

    def test_blind_estimate(self):
        from icom_core import Parameters
        # Deliberately wrong initial signed focus and rotation.
        p = replace(Parameters(**PARAMS), defocus_nm=-95, rotation_deg=0)
        f = self.fit(self.data, p)
        self.assertFalse(f.resolved)
        self.assertAlmostEqual(f.angle, 32, delta=1.5)
        self.assertAlmostEqual(f.defocus, 12, delta=.7)
        self.assertGreater(f.agreement, .9)
        self.assertEqual(len(f.scores), 65)
        self.assertAlmostEqual(f.opposite().defocus, -f.defocus)
        self.assertAlmostEqual(abs(f.opposite().angle-f.angle), 180)
        self.assertEqual(f.opposite().scores, f.scores[::-1])
        # A reflected detector with its handedness set correctly has the same geometry.
        f2 = self.fit(self.data[:, :, ::-1, :], replace(p, flip_y=True))
        self.assertAlmostEqual(f2.angle, f.angle, delta=.05)
        self.assertAlmostEqual(f2.defocus, f.defocus, delta=.05)

    def test_reject_bad_inputs_and_cancel(self):
        from icom_core import Parameters
        p = Parameters(**PARAMS)
        with self.assertRaises(ValueError):
            self.fit(self.data[:24], p)
        with self.assertRaises(ValueError):
            self.fit(self.data[:64], replace(p, angle_mrad_per_px=0, defocus_nm=0))
        with self.assertRaises(ValueError):
            self.fit(np.ones((64, 64, 24, 24), 'f'), p)
        with self.assertRaises(InterruptedError):
            self.fit(self.data[:64], p, cancel=lambda: True)
