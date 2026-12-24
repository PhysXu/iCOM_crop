"""Regression tests for switching language on a live crop."""
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt5 import QtWidgets as W
from PyQt5.QtCore import QPointF, QSettings

from icom_crop import FocusDialog, MainWindow, make_app


class LanguageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or make_app()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.ini = str(Path(folder.name) / 'preferences.ini')
        self.g = self.window()

    def window(self):
        settings = QSettings(self.ini, QSettings.IniFormat)
        g = MainWindow(startup=False, settings=settings)
        self.addCleanup(g.close)
        g.resize(1240, 844)
        g.show()
        self.app.processEvents()
        return g

    def wait(self):
        start = time.monotonic()
        while self.g.job:
            self.g.job.wait(15)
            self.app.processEvents()
            self.assertLess(time.monotonic() - start, 90)
        self.app.processEvents()

    def assert_english(self, root):
        for w in root.findChildren(W.QWidget) + root.findChildren(W.QAction):
            captions = [w.toolTip()]
            if isinstance(w, W.QWidget):
                captions.append(w.accessibleName())
            if isinstance(w, (W.QLabel, W.QAbstractButton, W.QAction)):
                captions.append(w.text())
            if isinstance(w, W.QAbstractSpinBox):
                captions.append(w.specialValueText())
            if isinstance(w, W.QComboBox) and w is not self.g.language:
                captions.extend(w.itemText(i) for i in range(w.count()))
            for text in captions:
                self.assertNotRegex(text, '[一-鿿]', repr(w))

    def test_first_launch_and_saved_preference(self):
        g = self.g
        self.assertEqual(g.language.currentText(), 'English')
        self.assertEqual(g.status.text(), 'Ready')
        self.assert_english(g)
        g.language.setCurrentText('简体中文')
        self.assertEqual(g.lang, 'zh')
        self.assertEqual(g.status.text(), '就绪')
        self.assertEqual(g.fields['radius_px'].specialValueText(), '全部')
        g.settings.sync()
        restored = self.window()
        self.assertEqual(restored.language.currentText(), '简体中文')
        self.assertEqual(restored.save.text(), '另存四维数据…')
        restored.language.setCurrentText('English')
        restored.settings.sync()
        self.assertEqual(self.window().lang, 'en')

    def test_help_errors_and_progress(self):
        g = self.g
        with patch.object(W.QMessageBox, 'exec_', autospec=True) as execute:
            g.help()
            self.assertIn('Open a 4D array', g.findChildren(W.QMessageBox)[-1].text())
            g.open_path(self.ini + '.missing')
            self.assertIn('File not found', g.findChildren(W.QMessageBox)[-1].text())
            g.hint('正在另存原始四维数据   41%')
            self.assertIn('Saving original 4D data', g.status.text())
            g.set_language('zh')
            self.assertEqual(g.status.text(), '正在另存原始四维数据   41%')
            g.help()
            self.assertIn('打开四维数组', g.findChildren(W.QMessageBox)[-1].text())
            self.assertEqual(execute.call_count, 3)

    def test_switch_retains_fit_view_and_pending_changes(self):
        g = self.g
        g.demo()
        self.wait()
        self.assertIsNotNone(g.result.fit)
        for key, value in [('voltage_kv', 80), ('semiangle_mrad', 25), ('step_nm', .025)]:
            g.scales[key].setValue(value)
        g.canvas.set_roi((12, 16, 50, 59))
        g.canvas.zoom_to(2, QPointF(230, 150))
        g.mode.setCurrentText('Uncorrected iCOM')
        g.inverse.setChecked(True)
        g.defocus.setValue(-3.12345)
        g.fields['rotation_deg'].setValue(-12.5)
        result = g.result

        def state():
            return (g.canvas.roi, g.canvas.zoom, QPointF(g.canvas.offset), g.canvas.image.copy(),
                    g.mode.currentData(), g.calibration(), g.defocus.value(), g.parameters(),
                    [q.value() for q in g.boxes], g.inverse.isChecked(), g.highpass.isChecked())

        before = state()
        for lang, caption, title in [('zh', '未补偿 iCOM', '非迭代离焦拟合'),
                                     ('en', 'Uncorrected iCOM', 'Non-iterative defocus fit')]:
            g.language.setCurrentIndex(g.language.findData(lang))
            self.app.processEvents()
            self.assertIs(g.result, result)
            self.assertIsNone(g.job)
            self.assertEqual(state(), before)
            self.assertEqual(g.mode.currentText(), caption)
            self.assertEqual(g.focus_state.text(), 'Pending' if lang == 'en' else '待更新')
            d = FocusDialog(g.result.fit, g)
            self.assertEqual(d.windowTitle(), title)
            if lang == 'en':
                self.assert_english(d)
            d.close()
            d.setParent(None)
        self.assert_english(g)

    def test_nbed_advisory_and_preview(self):
        g = self.g
        g.demo_nbed()
        self.wait()
        self.assert_english(g)
        g.canvas.set_roi((2, 3, 20, 30))
        g.language.setCurrentText('简体中文')
        self.assertEqual(g.mode.currentText(), '虚拟 ADF')
        self.assertIn('离焦未定', g.advisory.text())
        g.mode.setCurrentText('Bragg 暗场')
        g.language.setCurrentText('English')
        self.assertEqual(g.mode.currentText(), 'Bragg dark field')
        self.assertIn('Defocus undetermined', g.advisory.text())
        self.assertEqual(g.canvas.roi, (2, 3, 20, 30))
        self.assert_english(g)
