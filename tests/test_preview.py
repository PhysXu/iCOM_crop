"""Check polarity disambiguation, the detector cache, and handling of missing data."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from icom_core import Parameters, compute_com, integrate
from icom_io import Source
from icom_preview import resolve, reverse, prepare, reconstruct, _dropouts


class PreviewTest(unittest.TestCase):
    def test_opposite_branch_and_no_reference(self):
        y, x = np.indices((128, 128))
        k = 2*np.pi/16
        potential = np.cos(k*x) + .7*np.sin(k*y)
        grad = -k*np.sin(k*x) + 1j*.7*k*np.cos(k*y)
        for angle in (22, 178, -100):
            q = grad*np.exp(-1j*np.deg2rad(angle))
            p = Parameters(3, 3, rotation_deg=reverse(angle))
            result, reason, ok = resolve(q.real, q.imag, p, [('HAADF', potential)])
            self.assertTrue(ok, reason)
            self.assertAlmostEqual(result, angle, places=5)
            for refs in [[], [('flat', np.zeros_like(x))],
                         [('A', potential), ('B', -potential)]]:
                self.assertFalse(resolve(q.real, q.imag, p, refs)[2])

    def test_cache_matches_direct_and_no_export_mutation(self):
        y, x = np.indices((48, 48))
        disk = np.hypot(x-23.5, y-24.) <= 9
        raw = np.random.default_rng(456).poisson(1 + 500*disk, (21, 25, 48, 48)).astype('f')
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder)/'test.npy'
            np.save(file, raw)
            with Source(file) as s:
                noop = lambda _: None
                info = prepare(s, {'path': file}, noop, None)
                self.assertAlmostEqual(info.disk[2], 9, delta=.3)
                self.assertIn('虚拟 ADF', [t[0] for t in info.refs])
                p = replace(info.initial, rotation_deg=-159, defocus_nm=4,
                            angle_mrad_per_px=1.5, scan_x_A=.47, scan_y_A=.47)
                for r in (p.radius_px, 0., 15.7):
                    g = replace(p, radius_px=r)
                    result = reconstruct(s, info, g, noop, None, clean=False)
                    direct = integrate(*compute_com(s, g), g)
                    np.testing.assert_allclose(direct, result.corrected, atol=1e-11)
                with self.assertRaises(InterruptedError):
                    reconstruct(s, info, p, noop, lambda: True)
                with self.assertRaises(ValueError):
                    replace(p, scan_x_A=0., scan_y_A=0.).validate(s.shape)
            np.testing.assert_array_equal(np.load(file), raw)

    def test_bad_frames_only_when_sparse(self):
        flux = np.full((64, 64), 300.)
        flux[37, 26] = 0
        self.assertIn((37, 26), _dropouts(flux))
        flux[:, ::2] = 1.
        self.assertEqual(_dropouts(flux), {})
