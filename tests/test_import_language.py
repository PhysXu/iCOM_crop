"""Offscreen checks for window-local import and preview translations."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PyQt5 import QtWidgets as W

from icom_import import _RawDialog, _choose_dataset
from icom_view import DiskView, ScanView, gray_image


class ImportLanguageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])

    def test_raw_settings_and_validation(self):
        parent = W.QWidget()
        self.addCleanup(parent.close)
        for lang in ('en', 'zh'):
            zh = lang == 'zh'
            parent.lang = lang
            dialog = _RawDialog(parent, Path('test.raw'), 128**4 * 4)
            self.assertEqual(dialog.windowTitle(), '导入 RAW 数据' if zh else 'Import RAW data')
            self.assertEqual(dialog.ok.text(), '打开' if zh else 'Open')
            self.assertIn('匹配' if zh else 'matches', dialog.status.text())
            self.assertTrue(dialog.ok.isEnabled())
            dialog.order.setCurrentIndex(1)
            self.assertEqual(dialog.order.currentText(), '大端' if zh else 'Big-endian')
            self.assertEqual(dialog.spec()['raw_dtype'], '>f4')
            dialog.gap.setValue(1)
            self.assertIn('字节' if zh else 'bytes', dialog.status.text())
            self.assertFalse(dialog.ok.isEnabled())
            dialog.axes.setCurrentIndex(dialog.axes.findData('yxYX'))
            self.assertIn('扫描轴' if zh else 'scan axes', dialog.status.text())
            self.assertEqual(dialog.spec()['axes'], 'yxYX')
            dialog.close()

    def test_dataset_picker_inherits_language(self):
        parent = W.QWidget()
        self.addCleanup(parent.close)
        datasets = [('first', (1, 2, 3, 4), 'int8'), ('second', (4, 3, 2, 1), 'uint16')]
        for lang in ('en', 'zh'):
            zh = lang == 'zh'
            parent.lang = lang

            def select(dialog):
                tree = dialog.findChild(W.QTreeWidget)
                self.assertEqual(tree.headerItem().text(0), '数据集路径' if zh else 'Dataset path')
                buttons = dialog.findChild(W.QDialogButtonBox)
                self.assertEqual(buttons.button(buttons.Cancel).text(), '取消' if zh else 'Cancel')
                tree.setCurrentItem(tree.topLevelItem(1))
                return W.QDialog.Accepted

            with patch.object(W.QDialog, 'exec_', select):
                self.assertEqual(_choose_dataset(parent, datasets), 'second')

    def test_switch_preserves_loaded_view(self):
        scan, disk = ScanView(), DiskView()
        self.addCleanup(scan.close)
        self.addCleanup(disk.close)
        self.assertIn('Drop', scan.empty_hint)
        self.assertIn('diffraction center', disk.toolTip())
        english = scan.grab().toImage()
        scan.set_language('zh')
        self.assertIn('四维', scan.empty_hint)
        self.assertNotEqual(english, scan.grab().toImage())
        image = gray_image(np.arange(80 * 60).reshape(80, 60))
        scan.set_data(image, SimpleNamespace(aspect=1.8))
        scan.set_roi((5, 6, 11, 27))
        scan.zoom_to(2., scan.screen(25, 37))
        disk.mask = (1., 2., 3.)
        disk.image = image
        rect = scan.target()
        events = []
        for signal in [scan.regionChanged, scan.zoomed, disk.picked]:
            signal.connect(lambda *args: events.append(args))
        disk.set_language('zh')
        scan.set_language('en')
        self.assertIn('衍射中心', disk.toolTip())
        self.assertIn('Drop', scan.empty_hint)
        self.assertEqual(events, [])
        self.assertIs(scan.image, image)
        self.assertIs(disk.image, image)
        self.assertEqual(scan.roi, (5, 6, 11, 27))
        self.assertEqual(scan.target(), rect)
        self.assertEqual(disk.mask, (1., 2., 3.))
