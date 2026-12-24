"""Diagnostic translations must not change the messages stored by the backend."""
import ast
from pathlib import Path
import unittest

from icom_messages import english_message


class EnglishMessagesTest(unittest.TestCase):
    def assertEnglish(self, original):
        result = english_message(original)
        self.assertTrue(result)
        self.assertNotRegex(result, r"[\u3400-\u9fff]")
        self.assertEqual(english_message(result), result)
        return result

    def test_static_diagnostics(self):
        # Check the actual exception literals so new diagnostics cannot silently
        # slip through in Chinese when the GUI is set to English.
        root = Path(__file__).resolve().parents[1]
        for module in ("core", "focus", "import", "io", "nbed", "preview"):
            code = (root / f"icom_{module}.py").read_text(encoding="utf-8")
            for node in ast.walk(ast.parse(code)):
                if not isinstance(node, ast.Raise) or not isinstance(node.exc, ast.Call):
                    continue
                if not node.exc.args:
                    continue
                arg = node.exc.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    with self.subTest(module=module, line=node.lineno):
                        self.assertEnglish(arg.value)

    def test_detector_names_and_scores(self):
        for source, name in [
            ("虚拟 ADF", "Virtual ADF"), ("ADF 内环", "Inner ADF"),
            ("ADF 外环", "Outer ADF"), ("虚拟 BF", "Virtual BF"),
            ("Bragg 暗场", "Bragg dark field"), ("未补偿 iCOM", "Uncorrected iCOM"),
        ]:
            self.assertEqual(english_message(source), name)
        self.assertEqual(english_message("虚拟 ADF  r=0.90"), "Virtual ADF  r=0.90")
        self.assertEqual(english_message("ADF 内环  r=0.27  ·  ADF 外环  r=1.00"),
                         "Inner ADF  r=0.27  ·  Outer ADF  r=1.00")
        self.assertEqual(english_message("内环 0.27  ·  外环 1.00"),
                         "Inner 0.27  ·  Outer 1.00")

    def test_direction_status(self):
        for status in ["手动设置方向", "已手动选择另一支", "方向性不足，角度未定"]:
            self.assertEnglish(status)
        for start in ("参考方向冲突", "参考信号不足", "虚拟 ADF 双环证据不足",
                      "虚拟 ADF 双环方向冲突", "虚拟 ADF 证据不足"):
            with self.subTest(start=start):
                text = self.assertEnglish(start + "，方向与离焦符号未定")
                self.assertIn("defocus sign", text)

    def test_nested_validation(self):
        for label in ("主拟合", "缩小积分半径", "扫描分区 1", "扫描分区 4"):
            self.assertEnglish(label)
            for status, expected in (("未通过。", "failed"), ("已跳过。", "skipped")):
                result = self.assertEnglish(label + status + "相邻相位可能缠绕或补偿位移过大。")
                self.assertIn(expected, result)
                self.assertIn("Phase", result)
            if label != "主拟合":
                self.assertIn("main fit", self.assertEnglish(label + "与主拟合的夹角或离焦不一致。"))
        result = self.assertEnglish("离焦未定，未应用补偿。扫描分区 3未通过。最小旋度角不稳定，请检查镜像与扫描轴序。")
        self.assertIn("Scan region 3", result)

    def test_raw_byte_counts(self):
        result = self.assertEnglish("RAW 文件为 1 字节，按所填参数应为 4,294,967,296 字节。"
                                    "请核对维度、类型和文件头、帧尾大小。")
        self.assertIn("1 byte.", result)
        self.assertIn("4,294,967,296 bytes", result)
        self.assertIn("2,048 bytes", self.assertEnglish("当前参数对应 2,048 字节，与文件大小不符。"))

    def test_preserve_paths_and_external_diagnostics(self):
        error = "文件读取失败，请检查文件格式和读取权限。"
        for path in ("/虚拟 ADF/扫描分区 2.npy", r"D:\数据\主拟合\ADF 内环  r=0.90.h5",
                     "缩小积分半径.npy"):
            message = f"Unable to open file '{path}'"
            self.assertEqual(english_message(path), path)
            self.assertEqual(english_message(message), message)
            self.assertEqual(english_message(error + "\n" + message),
                             self.assertEnglish(error) + "\n" + message)
        for original in ("", "External error 18", "外部模块错误", "iCOM"):
            self.assertEqual(english_message(original), original)
