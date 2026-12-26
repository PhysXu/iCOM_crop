"""Cross-build a portable Windows x64 folder with private CPython and Qt."""
import argparse
import hashlib
import os
from pathlib import Path
from collections import defaultdict
import shutil
import subprocess
import sys
import urllib.request
from zipfile import ZipFile, ZIP_DEFLATED


HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1]
APP = "iCOM Crop"
VERSION = (HERE.parent / "VERSION").read_text(encoding="ascii").strip()
PYZIP = "python-3.12.10-embed-amd64.zip"
PYHASH = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"


def checked(path, digest):
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch for {path.name}")
    return path


def downloads(work):
    python = work / PYZIP
    if not python.exists():
        urllib.request.urlretrieve("https://www.python.org/ftp/python/3.12.10/" + PYZIP, python)
    checked(python, PYHASH)
    wheels = []
    locks = (HERE / "requirements.txt").read_text().splitlines()
    for spec in locks:
        name, digest = spec.split(" --hash=sha256:")
        name, version = name.split("==")
        candidates = list((work / "wheels").glob(f"{name}-{version}-*-win_amd64.whl"))
        if len(candidates) != 1:
            raise ValueError(f"Missing or ambiguous Windows wheel for {name} {version}")
        wheels.append(checked(candidates[0], digest))
    return python, wheels


def compile_launcher(work, stage):
    zig = work / "compiler" / "ziglang" / ("zig.exe" if os.name == "nt" else "zig")
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(work / "zig-global"),
               ZIG_LOCAL_CACHE_DIR=str(work / "zig-local"))
    subprocess.run([zig, "cc", "-target", "x86_64-windows-gnu", "-Wl,--subsystem,windows", "-municode",
                    "-Os", "-s", "launcher.c", "launcher.res", "-lshell32", "-luser32",
                    "-o", stage / (APP + ".exe")], check=True, env=env, cwd=HERE)


# Despite its directory name, NumPy 2.2.6 imports this at runtime through
# numpy.testing when SciPy initializes its array API compatibility layer.
NUMPY_HELPER = "numpy/_core/tests/_natype.py"


def include(path):
    if path == NUMPY_HELPER:
        return True
    # Include only the Qt modules and plugins actually needed for the GUI.
    if path.startswith("PyQt5/Qt5/"):
        return path.rsplit("/", 1)[-1] in {
            "Qt5Core.dll", "Qt5Gui.dll", "Qt5Widgets.dll", "Qt5Svg.dll",
            "qwindows.dll", "qoffscreen.dll", "qsvg.dll", "qsvgicon.dll",
            "qico.dll", "qjpeg.dll", "qtbase_zh_CN.qm"}
    if path.startswith("PyQt5/"):
        return path[6:] in {"__init__.py", "QtCore.pyd", "QtGui.pyd", "QtWidgets.pyd",
                           "QtSvg.pyd"} or path.startswith("PyQt5/sip.")
    if ".data/" in path or path.endswith(".data"):
        return False
    if path.startswith(("numpy/", "scipy/")) and "/tests/" in path:
        return False
    return not path.endswith((".pyi", ".h", ".hpp", ".pyx", ".pxd"))


def install(wheel, runtime, licenses):
    with ZipFile(wheel) as archive:
        for path in archive.namelist():
            if path.endswith("/"):
                continue
            name = path.rsplit("/", 1)[-1]
            is_notice = name.lower().startswith(("license", "copying", "notice", "copyright"))
            if is_notice or (path.startswith("PyQt5-") and name == "METADATA"):
                archive.extract(path, licenses / wheel.name.split("-")[0])
            if path.startswith("msvc_runtime-") and ".data/data/" in path:
                if name.endswith(".dll") and "/Scripts/" not in path:
                    (runtime / name).write_bytes(archive.read(path))
            elif is_notice or include(path):
                archive.extract(path, runtime / "packages")


def copy_app(stage):
    app = stage / "runtime" / "app"
    app.mkdir(parents=True, exist_ok=True)
    for module in SRC.glob("icom*.py"):
        shutil.copyfile(module, app / module.name)
    shutil.copytree(SRC / "icons", app / "icons", dirs_exist_ok=True)
    shutil.copyfile(HERE / "start_gui.py", stage / "runtime" / "start_gui.py")
    shutil.copyfile(HERE / "Readme.txt", stage / "Readme.txt")


def assemble(work, stage, python, wheels):
    stage.mkdir(parents=True)
    compile_launcher(work, stage)
    runtime = stage / "runtime"
    with ZipFile(python) as embedded:
        embedded.extractall(runtime)
    # python312.dll will read this file relative to itself. No user site or PATH.
    (runtime / "python312._pth").write_text("python312.zip\n.\npackages\napp\n", encoding="ascii")
    licenses = runtime / "Licenses"
    licenses.mkdir()
    shutil.copyfile(runtime / "LICENSE.txt", licenses / "CPython.txt")
    compiler = work / "compiler" / "ziglang"
    shutil.copyfile(compiler / "LICENSE", licenses / "Zig.txt")
    shutil.copyfile(compiler / "lib/libc/mingw/COPYING", licenses / "MinGW-w64.txt")
    shutil.copyfile(HERE.parent / "macos" / "PyQt5-GPLv3.txt", licenses / "PyQt5-GPLv3.txt")
    for wheel in wheels:
        install(wheel, runtime, licenses)
    files = [python, *wheels]
    (licenses / "Components.txt").write_text(
        "\n".join(f"{obj.name}  {hashlib.sha256(obj.read_bytes()).hexdigest()}" for obj in files)
        + "\nhttps://www.python.org/downloads/release/python-31210/\nhttps://pypi.org/\n",
        encoding="utf-8")


def check(stage):
    import pefile
    # These builds of Qt and OpenBLAS exceed pefile's default 8192-entry cap.
    pefile.MAX_IMPORT_SYMBOLS = 100000
    files = [p for p in stage.rglob("*") if p.is_file()]
    names = {p.name.lower() for p in files}
    helper = stage / "runtime" / "packages" / NUMPY_HELPER
    if not helper.is_file() or not helper.stat().st_size:
        raise ValueError(f"Missing runtime module {NUMPY_HELPER}. Run a full Windows build.")
    required = {"python312.dll", "python312.zip", "python3.dll", "qtcore.pyd", "qtgui.pyd",
                "qtwidgets.pyd", "qwindows.dll", "qoffscreen.dll", "qsvg.dll", "qsvgicon.dll", "msvcp140.dll",
                "icom_crop.py", "up.svg", "down.svg", "start_gui.py"}
    if required - names:
        raise ValueError(f"Missing runtime components {required - names}")
    if not any(p.name.startswith("sip.") and p.suffix == ".pyd" for p in files):
        raise ValueError("Missing PyQt5-sip")
    with pefile.PE(str(stage / (APP + ".exe"))) as launcher:
        fixed = launcher.VS_FIXEDFILEINFO[0]
        fields = launcher.FileInfo[0][0].StringTable[0].entries
        for key in ("FileVersion", "ProductVersion"):
            ms = getattr(fixed, key + "MS")
            ls = getattr(fixed, key + "LS")
            if (f"{ms >> 16}.{ms & 65535}.{ls >> 16}" != VERSION or ls & 65535
                    or fields[key.encode("ascii")].decode("ascii") != VERSION):
                raise ValueError(f"Launcher version differs from {VERSION}. Rebuild launcher.res and the EXE.")
    imports = defaultdict(set)
    exports = {}
    count = 0
    for path in files:
        if path.suffix.lower() not in (".exe", ".dll", ".pyd"):
            continue
        count += 1
        with pefile.PE(str(path), fast_load=True, max_symbol_exports=100000) as pe:
            if pe.FILE_HEADER.Machine != 0x8664:
                raise ValueError(f"Expected x64 binary {path}")
            if path.name == "iCOM Crop.exe" and pe.OPTIONAL_HEADER.Subsystem != 2:
                raise ValueError("Launcher must use the GUI subsystem")
            pe.parse_data_directories(directories=[0, 1, 13])
            if hasattr(pe, "DIRECTORY_ENTRY_EXPORT"):
                exports[path.name.lower()] = {
                    ref for entry in pe.DIRECTORY_ENTRY_EXPORT.symbols
                    for ref in (entry.name, entry.ordinal)}
            for key in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
                for item in getattr(pe, key, []):
                    name = item.dll.decode("ascii").lower()
                    imports[name].update(x.name or x.ordinal for x in item.imports)
    imports["python312.dll"].add(b"Py_Main")
    for name in imports.keys() & names:
        missing = imports[name] - exports.get(name, set())
        if missing:
            raise ValueError(f"{name} is missing {len(missing)} required symbols")
    external = {n for n in imports.keys() - names if not n.startswith(("api-ms-", "ext-ms-"))}
    print(f"{count} Windows x64 binaries, external DLLs: " + ", ".join(sorted(external)))
    system = {name + ".dll" for name in (
        "advapi32 bcrypt cabinet crypt32 d3d11 d3dcompiler_47 dwmapi dxgi gdi32 imm32 "
        "iphlpapi kernel32 mpr msi netapi32 ole32 oleaut32 propsys rpcrt4 shell32 "
        "shlwapi user32 userenv uxtheme version winmm ws2_32 wtsapi32").split()}
    if external - system:
        raise ValueError(f"Unexpected external DLLs {external - system}")


def compress(stage, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(".partial")
    with ZipFile(temp, "w", ZIP_DEFLATED, compresslevel=5) as archive:
        for item in sorted(stage.rglob("*")):
            if item.is_file():
                archive.write(item, item.relative_to(stage.parent))
    with ZipFile(temp) as archive:
        if archive.testzip() is not None:
            raise ValueError("ZIP validation failed")
    os.replace(temp, output)
    print(f"Verified archive {output} ({output.stat().st_size:,} bytes)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--refresh", action="store_true", help="Reuse runtime, update Python app only")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    stage = work / "dist" / "iCOM-Crop"
    sys.path.insert(0, str(work / "compiler"))
    if not args.refresh:
        python, wheels = downloads(work)
        if stage.exists():
            shutil.rmtree(stage)
        assemble(work, stage, python, wheels)
    copy_app(stage)
    check(stage)
    compress(stage, args.output or work / "iCOM-Crop-Windows-x64.zip")


if __name__ == "__main__":
    main()
