"""Synthetic NBED mean patterns. No input files required."""
import unittest

import numpy as np
from scipy import ndimage as ndi
from scipy.special import expit

from icom_nbed import refine_disk, virtual_masks


class NbedTest(unittest.TestCase):
    def setUp(self):
        self.y, self.x = np.indices((160, 192))
        self.cx, self.cy, self.r = 96.25, 77.6, 4.8
        self.radial = np.hypot(self.x-self.cx, self.y-self.cy)
        self.avg = 3 + 800*expit((self.r-self.radial)/.26)

    def test_subpixel_and_halo(self):
        rng = np.random.default_rng(30)
        pattern = self.avg + 45*np.exp(-self.radial/11)
        avg = rng.poisson(120*pattern)/120.
        avg[75, 79] = 1e6
        avg[2, 1] = np.inf
        avg[3, 2] = np.nan
        orig = avg.tobytes()
        for coarse in [(97., 77., 9.), (95.5, 79.5, 0.)]:
            result = refine_disk(avg, coarse)
            np.testing.assert_allclose(result, (self.cx, self.cy, self.r), atol=.13)
        self.assertEqual(orig, avg.tobytes())

    def test_no_aperture(self):
        for a in (np.zeros((40, 30)), np.full((24, 24), np.nan),
                  np.random.default_rng(7).poisson(11, self.x.shape),
                  (abs(self.x-self.cx) <= 7), abs(self.radial-14) < 3,
                  np.exp(-.5*(self.radial/8)**2), self.avg[:, 95:]):
            h, w = a.shape
            disk = refine_disk(a, (w/2, h/2, 6.))
            self.assertEqual(disk[2], 0.)
            self.assertEqual(virtual_masks(a, disk), [])

    def test_bf_and_annuli(self):
        disk = (self.cx, self.cy, self.r)
        detectors = dict(virtual_masks(self.avg, disk))
        self.assertEqual(list(detectors), ["虚拟 ADF", "ADF 内环", "ADF 外环", "虚拟 BF"])
        for mask in detectors.values():
            self.assertEqual(mask.dtype, np.bool_)
            self.assertEqual(mask.shape, self.avg.shape)
        bf, adf = detectors["虚拟 BF"], detectors["虚拟 ADF"]
        np.testing.assert_array_equal(bf, self.radial <= self.r)
        self.assertFalse(np.any(adf & bf))
        inner, outer = detectors["ADF 内环"], detectors["ADF 外环"]
        self.assertFalse(np.any(inner & outer))
        np.testing.assert_array_equal(inner | outer, adf)
        self.assertTrue(np.min(self.radial[adf]) >= 1.35*self.r)
        self.assertTrue(np.max(self.radial[adf]) <= self.cy+.5)

    def test_isolated_bragg_disks(self):
        pattern = self.avg.copy()
        spots = [(61, 54), (129, 105), (145, 47)]
        for x, y in spots:
            pattern += 14*expit((self.r-np.hypot(self.x-x, self.y-y))/.35)
        pattern[24, 76] = 12000
        pattern[117:121, 51:73] = 24
        disk = refine_disk(pattern, (96., 80., 7.))
        detectors = dict(virtual_masks(pattern, disk))
        self.assertEqual(list(detectors)[-1], "Bragg 暗场")
        mask = detectors["Bragg 暗场"]
        self.assertEqual(ndi.label(mask)[1], len(spots))
        for x, y in spots:
            self.assertTrue(mask[y, x])
        self.assertFalse(mask[24, 76])
        self.assertFalse(mask[117:121, 51:73].any())
        self.assertFalse((mask & ~detectors["虚拟 ADF"]).any())

    def test_narrow_detector(self):
        y, x = np.indices((26, 30))
        disk = (14.5, 12.5, 10.)
        a = (np.hypot(x-disk[0], y-disk[1]) < disk[2]).astype(float)
        estimate = refine_disk(a, disk)
        np.testing.assert_allclose(estimate, disk, atol=.18)
        self.assertEqual([name for name, _ in virtual_masks(a, estimate)], ["虚拟 BF"])

    def test_low_dose_noise_is_not_a_bragg_disk(self):
        rng = np.random.default_rng(6)
        for background in (.5, 2., 10.):
            a = rng.poisson(background + 300*(self.radial <= 3.))
            masks = dict(virtual_masks(a, (self.cx, self.cy, 3.)))
            self.assertIn("虚拟 BF", masks)
            self.assertNotIn("Bragg 暗场", masks)
