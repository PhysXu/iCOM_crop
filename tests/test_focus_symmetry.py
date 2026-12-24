"""A coordinate relabeling must preserve the measured physical shifts."""
from dataclasses import replace
import unittest

import numpy as np

from icom_core import Calibration, Parameters, compute_com
from icom_focus import _corr, _pairs, fit_focus, parallax_scores


class Source:
    def __init__(self, data):
        self.data, self.shape, self.dtype = data, data.shape, data.dtype

    def read(self, y, yy, x, xx):
        return self.data[y:yy, x:xx]


def waves(aspect, radius, n, detector_shape):
    """Shift three analytical gradient waves on a rectangular raster."""
    y, x = np.indices((n, n+16))
    h, w = detector_shape
    qy, qx = np.indices(detector_shape)
    z = (qx-(w-1)/2 + 1j*(qy-(h-1)/2))*np.exp(1j*np.radians(32.))
    data = np.zeros((*x.shape, h, w), dtype=np.float32)
    potential = np.zeros_like(x, dtype=float)
    modes = []
    # The last wave is close to a scan axis. A one-sided stripe mask would
    # suppress it only in one of the transposed inputs.
    for u, v in [(10, 7), (9, -8), (13, 1)]:
        kx, ky = 2*np.pi*np.array([u, v])/96
        phase = kx*x + ky*y
        potential += np.cos(phase)
        modes.append((phase, kx*z.real + ky*z.imag/aspect))
    shear = 1.5*6.5/radius
    for i, j in zip(*np.where(abs(z) <= radius)):
        data[:, :, i, j] = 200-sum(5*t[i, j]*np.sin(a-shear*t[i, j]) for a, t in modes)
    return data, potential


class FocusSymmetryTest(unittest.TestCase):
    def test_transposed_scans_and_detectors(self):
        # The larger disk also exercises the bounded adjacent-pair sampler.
        for aspect, radius, n, detector in ((1.15, 6.5, 96, (20, 24)),
                                            (1., 18., 64, (40, 44))):
            data, reference = waves(aspect, radius, n, detector)
            for scan, det in [(False, False), (True, False), (False, True), (True, True)]:
                with self.subTest(aspect=aspect, radius=radius, scan=scan, detector=det):
                    a = data.swapaxes(0, 1) if scan else data
                    src = Source(a.swapaxes(2, 3) if det else a)
                    h, w, ny, nx = src.shape
                    p = Parameters((nx-1)/2, (ny-1)/2, radius,
                                   aspect=1/aspect if scan else aspect)
                    flux = np.empty((h, w))
                    raw = compute_com(src, p, frame_flux=flux)
                    p = replace(p, flip_y=scan ^ det, rotation_deg=-151., shear=-2.)
                    steps = []
                    scores = parallax_scores(src, p, radius, flux, {}, steps.append, None)
                    self.assertEqual(steps, sorted(steps))
                    self.assertAlmostEqual(steps[-1], 1.)
                    ref = reference.T if scan else reference
                    fit = fit_focus(src, p, radius, raw, flux, [('ADF', ref)])
                    self.assertTrue(fit.resolved)
                    # The X pitch changes with a scan transpose. The calibrated
                    # defocus and the physical candidate grid must stay fixed.
                    cal = Calibration(semiangle_mrad=25, disk_radius=radius,
                                      step_nm=.025*(aspect if scan else 1.))
                    if not (scan or det):
                        normal, mirror, phase, support = scores
                        self.assertGreater(normal, .95)
                        self.assertLess(mirror, .7)
                        self.assertGreater(phase, .2)
                        self.assertGreater(support, .08)
                        theta = fit.angle
                        self.assertAlmostEqual(theta, 32., delta=4.)
                        defocus = cal.defocus_nm(fit.shear)
                        self.assertAlmostEqual(defocus, 9.75, delta=.15)
                        grid = np.array(fit.grid)*cal.nm_per_shear
                        profile = fit.scores
                    target = {(False, False): theta, (True, False): 90-theta,
                              (False, True): 90+theta, (True, True): -theta}
                    self.assertAlmostEqual(fit.angle, target[scan, det], delta=.002)
                    self.assertAlmostEqual(cal.defocus_nm(fit.shear), defocus, delta=.0002)
                    np.testing.assert_allclose(np.array(fit.grid)*cal.nm_per_shear,
                                               grid, atol=.0002)
                    np.testing.assert_allclose(fit.scores, profile, atol=.0002)
                    expected = (mirror, normal) if scan ^ det else (normal, mirror)
                    np.testing.assert_allclose(scores, (*expected, phase, support), atol=.0001)

    def test_subsampling_preserves_reflected_neighbours(self):
        y, x = np.indices((53, 64))
        mask = np.hypot(y-22.7, x-29.3) < 20
        labels = np.arange(mask.size).reshape(mask.shape)

        def edges(mask, labels):
            coords, pairs = _pairs(mask)
            numbers = labels[coords]
            result = set()
            for a, b in pairs:
                self.assertLessEqual(len(a), 240)
                self.assertGreater(len(a), 220)
                result.update(tuple(sorted(pair)) for pair in zip(numbers[a], numbers[b]))
            return result

        original = edges(mask, labels)
        for change in (lambda a: a.T, lambda a: a[::-1], lambda a: a[:, ::-1]):
            self.assertEqual(edges(change(mask), change(labels)), original)

    def test_polarity_removes_both_scan_offsets(self):
        rng = np.random.default_rng(12)
        image = rng.normal(size=(83, 98))
        stripes = 10*(rng.normal(size=(83, 1))+rng.normal(size=(1, 98)))
        self.assertAlmostEqual(_corr(image, stripes-image, 1.), -1.)
        self.assertAlmostEqual(_corr(image.T, (stripes-image).T, 1.), -1.)

    def test_missing_structure_and_cancel(self):
        data = np.broadcast_to(np.arange(256).reshape(16, 16), (64, 72, 16, 16))
        source = Source(data)
        p = Parameters(7.5, 7.5, 6.)
        args = (source, p, 6., data.sum(axis=(-1, -2)), {}, lambda v: None)
        with self.assertRaises(ValueError):
            parallax_scores(*args, None, nbed=True)
        with self.assertRaises(InterruptedError):
            parallax_scores(*args, lambda: True)
