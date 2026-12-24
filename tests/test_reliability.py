"""NBED rejection tests with independently generated virtual detector views."""
from dataclasses import replace
import unittest

import numpy as np

from icom_core import Parameters, compute_com
from icom_focus import fit_nbed, _nbed_consistent


class Source:
    def __init__(self, data):
        self.data = data
        self.shape, self.dtype = data.shape, data.dtype

    def read(self, y0, y1, x0, x1):
        return self.data[y0:y1, x0:x1]


QY, QX = np.indices((24, 24)) - 11.5
R = np.hypot(QX, QY)
P = Parameters(11.5, 11.5, radius_px=7.5, rotation_deg=-160., shear=-3.)


def synthetic(shear, waves=((10, 7), (9, -8), (13, 1))):
    """Analytical gradient waves with known parallax and disjoint outer rings."""
    y, x = np.indices((96, 96))
    data = np.empty((96, 96, 24, 24), np.float32)
    z = (QX + 1j*QY) * np.exp(1j*np.radians(32.))
    potential = np.zeros_like(x, dtype=float)
    modes = []
    for u, v in waves:
        kx, ky = 2*np.pi*np.array([u, v])/96
        phase = kx*x + ky*y
        potential += np.cos(phase)
        modes.append((phase, kx*z.real + ky*z.imag))
    for ij in np.ndindex(R.shape):
        if R[ij] <= 6.5:
            intensity = 200 - sum(6*t[ij]*np.sin(phase - shear*t[ij])
                                  for phase, t in modes)
        else:
            intensity = 2 + .5*potential
        data[:, :, ij[0], ij[1]] = intensity
    return data


def fit(data, p=P, **kwargs):
    source = Source(data)
    flux = np.empty(data.shape[:2])
    raw = compute_com(source, replace(p, flip_y=False, shear=0., rotation_deg=0.),
                      frame_flux=flux)
    refs = [(str(lo), data[:, :, (R >= lo) & (R < hi)].mean(-1))
            for lo, hi in [(9, 10), (10, 12)]]
    kwargs.setdefault('refs', refs)
    return fit_nbed(source, p, 6.5, raw, flux, **kwargs)


class NBEDTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = synthetic(1.5)

    def test_sign_and_progress(self):
        progress = []
        for shear, data in [(1.5, self.data), (-1.5, synthetic(-1.5))]:
            progress.clear()
            result = fit(data, report=progress.append)
            self.assertTrue(result.resolved)
            self.assertFalse(result.near_focus)
            self.assertAlmostEqual(result.angle, 32., delta=1.)
            self.assertAlmostEqual(result.shear, shear, delta=.04)
            self.assertEqual(len(result.grid), 65)
            self.assertEqual(progress, sorted(progress))
            self.assertAlmostEqual(progress[-1], 1.)

    def test_joint_branch_and_mirror(self):
        result = fit(self.data[:, :, ::-1, ::-1])
        self.assertTrue(result.resolved)
        self.assertAlmostEqual(result.angle, -148., delta=1.)
        self.assertAlmostEqual(result.shear, 1.5, delta=.04)
        self.assertTrue(_nbed_consistent(result, result.opposite()))
        self.assertFalse(_nbed_consistent(result, replace(result, shear=-result.shear)))
        # A branch crossing at the ±90° canonical seam is continuous in shift.
        self.assertTrue(_nbed_consistent(replace(result, angle=89.),
                                         replace(result, angle=-89., shear=-result.shear)))
        mirrored = self.data[:, :, ::-1, :]
        with self.assertRaises(ValueError):
            fit(mirrored)
        corrected = fit(mirrored, replace(P, flip_y=True))
        self.assertAlmostEqual(corrected.angle, 32., delta=1.)
        self.assertAlmostEqual(corrected.shear, 1.5, delta=.04)

    def test_weak_or_conflicting_annuli_do_not_resolve_polarity(self):
        ring = self.data[:, :, R > 10].mean(-1)
        for refs in [(), (('内环', ring),),
                     (('内环', ring), ('外环', 4. - ring))]:
            result = fit(self.data, refs=refs)
            self.assertFalse(result.resolved)
            self.assertAlmostEqual(result.shear, 1.5, delta=.04)

    def test_disjoint_disks_noise_and_stripes(self):
        # Isolated, spatially constant disks cannot encode focus.
        disks = (R < 3) + .2*(np.hypot(QX-8, QY) < 3)
        constant = np.broadcast_to(disks, (64, 64, 24, 24)).astype('f')
        noisy = np.random.default_rng(20).poisson(100*constant).astype('f')
        for data in [constant, noisy]:
            with self.assertRaises(ValueError):
                fit(data)
        # Even a single strong plane wave can give near-perfect curl contrast.
        with self.assertRaisesRegex(ValueError, '单向'):
            fit(synthetic(1.5, waves=((10, 7),)))
        with self.assertRaisesRegex(ValueError, '视差'):
            fit(synthetic(0.))

    def test_inconsistent_subfits(self):
        other = synthetic(1.)
        # The full fit has an internal peak, but the lower right quadrant differs.
        mixed = self.data.copy()
        mixed[48:, 48:] = other[48:, 48:]
        with self.assertRaisesRegex(ValueError, '扫描分区'):
            fit(mixed)
        # The central disk has a different shift from the rim.
        mixed[:] = self.data
        mixed[:, :, R <= 5.2] = other[:, :, R <= 5.2]
        with self.assertRaisesRegex(ValueError, '半径'):
            fit(mixed)

    def test_no_internal_peak_and_cancel(self):
        with self.assertRaisesRegex(ValueError, '内部峰'):
            fit(synthetic(.5))
        with self.assertRaises(ValueError):
            fit(self.data[:31])
        progress = []
        with self.assertRaises(InterruptedError):
            fit(self.data, report=progress.append, cancel=lambda: any(t > .2 for t in progress))
