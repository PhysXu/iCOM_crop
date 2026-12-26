"""Ensure the Windows runtime keeps NumPy's import-time helper."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile


class WindowsBundleTest(unittest.TestCase):
    def test_numpy_runtime_dependencies(self):
        path = Path(__file__).resolve().parents[1] / 'packaging' / 'windows' / 'build.py'
        spec = importlib.util.spec_from_file_location('winbuilder', path)
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            wheel = root / 'numpy-stub.whl'
            keep = 'numpy/_core/tests/_natype.py'
            omit = 'numpy/_core/tests/test_numeric.py'
            with ZipFile(wheel, 'w') as archive:
                archive.writestr(keep, b'pd_NA = object()')
                archive.writestr(omit, b'')
            build.install(wheel, root, root / 'licenses')
            self.assertEqual((root / 'packages' / keep).read_bytes(), b'pd_NA = object()')
            self.assertFalse((root / 'packages' / omit).exists())
