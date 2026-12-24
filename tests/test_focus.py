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
        raw = compute_com(src, replace(p, shear=0, rotation_deg=0, flip_y=False), frame_flux=dose)
        return fit_focus(src, p, 8.15, suppress_spikes(raw), dose, refs, cancel=cancel)

    def test_blind_estimate(self):
        from icom_core import Parameters
        # Deliberately wrong initial signed focus and rotation.
        p = replace(Parameters(**PARAMS), shear=-3, rotation_deg=-150)
        f = self.fit(self.data, p)
        self.assertFalse(f.resolved)
        self.assertAlmostEqual(f.angle, 32, delta=1.5)
        self.assertAlmostEqual(f.shear, 2/3, delta=.04)
        self.assertGreater(f.agreement, .9)
        self.assertEqual(len(f.scores), 65)
        self.assertAlmostEqual(f.opposite().shear, -f.shear)
        self.assertAlmostEqual(abs(f.opposite().angle-f.angle), 180)
        self.assertEqual(f.opposite().scores, f.scores[::-1])
        # A reflected detector with its handedness set correctly has the same geometry.
        f2 = self.fit(self.data[:, :, ::-1, :], replace(p, flip_y=True))
        self.assertAlmostEqual(f2.angle, f.angle, delta=.05)
        self.assertAlmostEqual(f2.shear, f.shear, delta=.05)

    def test_direction_from_same_array_and_raw_crop(self):
        from icom_io import Source, save_crop
        from icom_preview import prepare, reconstruct
        # Rotation of the detector by 180° must pick the other branch, even
        # with an intentionally incorrect starting direction and filename.
        noop = lambda _: None
        with TemporaryDirectory() as folder:
            path = Path(folder)/'misleading-defocus-999nm.npy'
            crop = Path(folder)/'crop.npy'
            np.save(path, self.data[:, :, ::-1, ::-1])
            with Source(path) as source:
                info = prepare(source, {'path': path}, noop, None)
                guess = replace(info.initial, rotation_deg=32., shear=-1.)
                out = reconstruct(source, info, guess, noop, None, auto=True, focus=True,
                                  strict=True)
                self.assertTrue(out.resolved)
                self.assertAlmostEqual(out.p.rotation_deg, -148., delta=1.5)
                self.assertAlmostEqual(out.p.shear, 2/3, delta=.04)
                self.assertFalse(out.fit.near_focus)
                save_crop(source, crop, (5, 7, 21, 24), {}, noop, None)
            saved = np.load(crop)
            self.assertEqual(saved.dtype, self.data.dtype)
            self.assertEqual(saved.shape, (17, 16, 32, 32))
            self.assertEqual(saved.tobytes(), self.data[7:24, 5:21, ::-1, ::-1].tobytes())

    def test_near_focus_zero_and_ambiguous_polarity(self):
        from icom_core import Parameters, rotate
        # Two orthogonal gradient waves, no parallax and no outer annulus.
        # The fit must be independent of both starting angle and starting shear.
        p = Parameters(7.5, 7.5, 5.5, rotation_deg=-130, shear=-2)
        y, x = np.indices((96, 96))
        qy, qx = np.indices((16, 16)) - 7.5
        rx, ry = rotate(qx, qy, -25.)
        u = 2*np.pi*(x+y)/16
        v = 2*np.pi*(x-y)/8
        gx, gy = -np.sin(u)-np.sin(v), -np.sin(u)+np.sin(v)
        data = (100+gx[..., None, None]*rx+gy[..., None, None]*ry).astype('f')
        f = self.fit(data, p)
        self.assertTrue(f.near_focus)
        self.assertFalse(f.resolved)
        self.assertAlmostEqual(f.angle, -25., delta=.01)
        self.assertAlmostEqual(f.shear, 0., delta=.001)
        g = self.fit(data, replace(p, rotation_deg=150, shear=2))
        self.assertAlmostEqual(f.angle, g.angle, places=6)
        self.assertAlmostEqual(f.shear, g.shear, places=6)

    def test_reject_bad_inputs_and_cancel(self):
        from icom_core import Parameters
        p = Parameters(**PARAMS)
        with self.assertRaises(ValueError):
            self.fit(self.data[:24], p)
        with self.assertRaises(ValueError):
            self.fit(self.data[:64], replace(p, center_x=-1))
        with self.assertRaises(ValueError):
            self.fit(np.ones((64, 64, 32, 32), 'f'), p)
        with self.assertRaises(InterruptedError):
            self.fit(self.data[:64], p, cancel=lambda: True)
