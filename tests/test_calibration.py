"""实验量与像素剪切的双向换算。"""
from dataclasses import replace
import math
import unittest

from icom_core import Calibration


class CalibrationTest(unittest.TestCase):
    def setUp(self):
        self.cal = Calibration(semiangle_mrad=32, step_nm=.03125, disk_radius=12.5)

    def test_signed_shear_and_defocus(self):
        self.assertAlmostEqual(self.cal.angle_per_pixel_mrad, 2.56)
        self.assertAlmostEqual(self.cal.nm_per_shear, 12.20703125)
        # Δf = −C10。负离焦保持负号，零离焦也可换算。
        self.assertAlmostEqual(self.cal.shear_for(-20), -1.6384)
        self.assertAlmostEqual(self.cal.defocus_nm(-1.6384), -20)
        for df in (-35.15, 0., 18.75):
            self.assertAlmostEqual(self.cal.defocus_nm(self.cal.shear_for(df)), df)
        for b in (-.125, 0., 2.5):
            self.assertAlmostEqual(self.cal.shear_for(self.cal.defocus_nm(b)), b)

    def test_voltage_only_affects_wavelength(self):
        self.assertIsNone(self.cal.wavelength_pm)
        # JEOL 电子波长表，单位 pm
        # https://www.jeol.com/words/emterms/20121023.071258.php
        for kv, pm in ((60, 4.8661), (200, 2.5079), (300, 1.9687)):
            with self.subTest(voltage_kv=kv):
                self.assertAlmostEqual(Calibration(voltage_kv=kv).wavelength_pm,
                                       pm, delta=.0001)
                cal = replace(self.cal, voltage_kv=kv)
                self.assertEqual(cal.angle_per_pixel_mrad, self.cal.angle_per_pixel_mrad)
                self.assertEqual(cal.nm_per_shear, self.cal.nm_per_shear)

    def test_missing_scales(self):
        self.assertIsNone(Calibration().angle_per_pixel_mrad)
        for key in ("semiangle_mrad", "step_nm", "disk_radius"):
            with self.subTest(missing=key):
                cal = replace(self.cal, voltage_kv=60, **{key: 0.})
                if key == "step_nm":
                    self.assertAlmostEqual(cal.angle_per_pixel_mrad, 2.56)
                else:
                    self.assertIsNone(cal.angle_per_pixel_mrad)
                self.assertIsNone(cal.nm_per_shear)
                self.assertIsNone(cal.defocus_nm(-1.5))
                with self.assertRaises(ValueError):
                    cal.shear_for(20)

    def test_invalid_values(self):
        for key in ("voltage_kv", "semiangle_mrad", "step_nm", "disk_radius"):
            for value in (-1, math.inf, -math.inf, math.nan):
                with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                    replace(self.cal, **{key: value})
        for value in (math.inf, -math.inf, math.nan):
            for fn in (self.cal.shear_for, self.cal.defocus_nm):
                with self.subTest(method=fn.__name__, value=value), self.assertRaises(ValueError):
                    fn(value)
