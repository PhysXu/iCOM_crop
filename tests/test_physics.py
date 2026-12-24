"""用独立的逐探测像素实现和波动光学模拟验证 iCOM 预览。"""
import unittest
from dataclasses import replace

import numpy as np
from scipy.ndimage import shift

from icom_core import Parameters, compute_com, estimate_rotation, integrate


class ArraySource:
    def __init__(self, data):
        self.data = data
        self.shape, self.dtype = data.shape, data.dtype

    def read(self, y0, y1, x0, x1):
        return self.data[y0:y1, x0:x1]


def reference_com(data, p):
    """每个衍射像素对应一张虚拟图，平移后按其在扫描系的坐标取矩。"""
    angle = np.exp(1j * np.deg2rad(p.rotation_deg))
    total = np.zeros(data.shape[:2])
    moment = np.zeros_like(total, dtype=np.complex128)
    for y, x in np.ndindex(data.shape[2:]):
        q = complex(x - p.center_x, y - p.center_y)
        if p.radius_px > 0 and abs(q) > p.radius_px:
            continue
        q = angle * (q.conjugate() if p.flip_y else q)
        displacement = p.shear * q
        dy = displacement.imag / p.aspect
        dx = displacement.real
        image = shift(data[:, :, y, x].astype(float), (-dy, -dx),
                      order=1, mode="nearest", prefilter=False)
        total += image
        moment += image * q
    return moment.real / total, moment.imag / total


def probe_patterns(phase, step, wavelength, df, semiangle):
    """薄样品的相干衍射模拟，长度以 nm 计，半角以 rad 计。"""
    n = phase.shape[0]
    transmission = np.exp(1j * phase)
    k = np.fft.fftfreq(n, step)
    k2 = k[:, None]**2 + k[None, :]**2
    aperture = k2 < (semiangle / wavelength)**2
    probe = np.fft.ifft2(aperture * np.exp(1j * np.pi * wavelength * df * k2))
    data = np.empty((n, n, n, n))
    for i, j in np.ndindex(n, n):
        wave = np.roll(probe, (i, j), axis=(0, 1)) * transmission
        data[i, j] = np.abs(np.fft.fftshift(np.fft.fft2(wave)))**2
    return data


class TestPhysics(unittest.TestCase):
    def test_detector_transform_and_defocus(self):
        data = np.random.default_rng(42).integers(1, 4096, (13, 19, 6, 9), dtype=np.uint16)
        for shear, rotation, flip, radius in [(0, 90, True, 0),
                                              (.793, 31, True, 2.5),
                                              (-.538, -46, False, 0)]:
            with self.subTest(shear=shear, rotation_deg=rotation, flip_y=flip):
                p = Parameters(aspect=1.22 / .56,
                               rotation_deg=rotation, shear=shear, center_x=3.5,
                               center_y=3., radius_px=radius, flip_y=flip)
                expected = reference_com(data, p)
                # 强制按行、列切块，检查位移跨越块边界时不会出现拼缝。
                for block_bytes in (1 << 20, 16 << 10):
                    actual = compute_com(ArraySource(data), p, block_bytes=block_bytes)
                    np.testing.assert_allclose(actual, expected, atol=1e-10, rtol=1e-10)

    def test_anisotropic_integration_and_rotation_estimate(self):
        p = Parameters(center_x=4, center_y=3, aspect=2.4, rotation_deg=130, flip_y=True)
        h, w = 35, 48
        y, x = np.indices((h, w))
        u, v = 2*np.pi*x/w, 4*np.pi*y/h
        phase = np.cos(u) + .6*np.sin(v)
        gx = -(2*np.pi / w)*np.sin(u)
        gy = .6*(4*np.pi / (h*p.aspect))*np.cos(v)
        np.testing.assert_allclose(integrate(gx + 1, gy - 2, p), phase, atol=1e-10)
        # 把已知扫描梯度逆变换回探测器。旋度标准解不依赖初始角。
        detector = ((gx + 1j*gy)*np.exp(-1j*np.deg2rad(144))).conjugate()
        for initial in (130, -75):
            q = replace(p, rotation_deg=initial)
            self.assertAlmostEqual(estimate_rotation(detector.real, detector.imag, q), -36.)

    def test_weak_phase_probe(self):
        # 不用几何平移来生成信号。将离焦探针乘以薄样品的复透射函数，
        # 再对出射波做 FFT 得到衍射强度。Δf = −C10，长度统一用 nm。
        n, step, wavelength, df = 32, .04, .0025, 12.
        y, x = np.indices((n, n))
        phase = .1 * sum(np.exp(-((x - cx)**2 + (y - cy)**2) / width)
                         for cx, cy, width in [(13, 11, 4), (16, 19, 5), (22, 12, 6)])
        semiangle = .020
        data = probe_patterns(phase, step, wavelength, df, semiangle).astype(np.float32)

        def correlation(correction_nm):
            rad_per_px = wavelength / (n * step)
            p = Parameters(shear=correction_nm * rad_per_px / step,
                           center_x=n // 2, center_y=n // 2,
                           radius_px=semiangle / rad_per_px, flip_y=False)
            gx, gy = compute_com(ArraySource(data), p)
            image = integrate(gx, gy, p)
            return np.corrcoef(phase.ravel(), image.ravel())[0, 1]

        corrected = correlation(df)
        self.assertGreater(corrected, .80)
        self.assertGreater(corrected, correlation(0) + .10)
        self.assertGreater(corrected, correlation(-df) + .20)

    def test_conjugate_ambiguity(self):
        # 奇数边长使探测器中心落在正中像素，旋转 180° 等于双轴反序。
        n, step, wavelength, df = 17, .04, .0025, 7.
        phase = np.random.default_rng(73).normal(0, .05, size=(n, n))
        data = probe_patterns(phase, step, wavelength, df, .02)
        twin = probe_patterns(-phase, step, wavelength, -df, .02)
        np.testing.assert_allclose(data, twin[:, :, ::-1, ::-1], atol=1e-12, rtol=1e-12)

        # 同一观测下，反角和反剪切保持平移不变，积分后的对比反号。
        p = Parameters(center_x=n // 2, center_y=n // 2, radius_px=5,
                       shear=df*wavelength/(n*step**2), rotation_deg=0)
        q = replace(p, rotation_deg=180, shear=-p.shear)
        first = integrate(*compute_com(ArraySource(data), p), p)
        second = integrate(*compute_com(ArraySource(data), q), q)
        self.assertGreater(first.std(), 1e-5)
        np.testing.assert_allclose(first, -second, atol=1e-12, rtol=1e-12)
