"""Initialize private Windows DLL and Qt paths for this process only."""
import ctypes
import os
from pathlib import Path
import runpy
import sys
import traceback

root = Path(__file__).resolve().parent
packages = root / "packages"
qt = packages / "PyQt5" / "Qt5"
plugins = qt / "plugins"
try:
    # Hold the handles for the lifetime of the event loop.
    dll_dirs = [os.add_dll_directory(str(path)) for path in
                (root, qt / "bin", *packages.glob("*.libs")) if path.is_dir()]
    os.environ["QT_PLUGIN_PATH"] = str(plugins)
    os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(plugins / "platforms")
    os.environ["QT_QPA_PLATFORM"] = "offscreen" if "--smoke-test" in sys.argv else "windows"
    runpy.run_module("icom_crop", run_name="__main__", alter_sys=True)
except Exception:
    if "--smoke-test" in sys.argv:
        raise
    ctypes.windll.user32.MessageBoxW(None, traceback.format_exc()[-2200:],
                                    "iCOM Crop 启动失败", 0x10)
    sys.exit(1)
