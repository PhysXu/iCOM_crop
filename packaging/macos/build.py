"""Build and verify a standalone, ad hoc signed Apple Silicon application."""
import argparse
from importlib.metadata import distribution
import json
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
import sysconfig

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NAME = 'iCOM Crop'
VERSION = (HERE.parent / 'VERSION').read_text(encoding='ascii').strip()


def add_licenses(contents):
    target = contents / 'Resources' / 'Licenses'
    target.mkdir(exist_ok=True)
    stdlib = Path(sysconfig.get_path('stdlib'))
    shutil.copy2(stdlib / 'LICENSE.txt', target / 'Python.txt')
    # The PyQt5 5.15.11 arm64 wheel omits its GPL text.
    shutil.copy2(HERE / 'PyQt5-GPLv3.txt', target)
    manifest = [f'Python {platform.python_version()}']
    for project in ('numpy', 'scipy', 'h5py', 'PyQt5', 'PyQt5-Qt5', 'PyQt5-sip', 'pyinstaller'):
        dist = distribution(project)
        manifest.append(f'{project} {dist.version}    https://pypi.org/project/{project}/{dist.version}/')
        for rel in dist.files or ():
            if '..' in rel.parts or rel.is_absolute():
                continue
            if not rel.name.lower().startswith(('license', 'copying', 'notice', 'copyright')):
                continue
            dst = target / project / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dist.locate_file(rel), dst)

    # A Conda-based Python may link shared libraries from its base environment.
    libs = {p.name for p in (contents / 'Frameworks').glob('*.dylib')}
    for record in sorted((Path(sys.base_prefix) / 'conda-meta').glob('*.json')):
        package = json.loads(record.read_text())
        if not any(f.startswith('lib/') and f[4:] in libs for f in package.get('files', [])):
            continue
        src = package.get('link', {}).get('source')
        if src and (folder := Path(src) / 'info' / 'licenses').is_dir():
            manifest.append(f'{package["name"]} {package["version"]}')
            shutil.copytree(folder, target / record.stem, dirs_exist_ok=True)
    (target / 'Components.txt').write_text('\n'.join(manifest) + '\n')


def build(folder):
    if sys.platform != 'darwin' or platform.machine() != 'arm64':
        raise SystemExit('请在 Apple Silicon Mac 上使用 arm64 Python 构建。')
    if sys.prefix == sys.base_prefix:
        raise SystemExit('请使用独立的 venv 构建。')
    out = folder / 'dist'
    folder.mkdir(exist_ok=True, parents=True)
    temp = folder / 'tmp'
    temp.mkdir(exist_ok=True)
    env = dict(PATH='/usr/bin:/bin:/usr/sbin:/sbin', HOME=str(temp), TMPDIR=str(temp),
               LANG='en_US.UTF-8', QT_QPA_PLATFORM='offscreen', PYTHONDONTWRITEBYTECODE='1',
               PYINSTALLER_CONFIG_DIR=str(folder / 'pyinstaller-cache'))
    # A qt.conf beside the base Python can redirect Qt's auto-detection to
    # unrelated plugins. Select only the needed plugins from the wheel.
    hooks = folder / 'hooks'
    hooks.mkdir(exist_ok=True)
    for suffix in ('', '.QtCore', '.QtGui', '.QtWidgets'):
        (hooks / f'hook-PyQt5{suffix}.py').write_text(
            "hiddenimports = ['PyQt5.sip', 'pkgutil']\n" if not suffix else "")
    plugin_root = Path('PyQt5/Qt5/plugins')
    extra = []
    for module in sorted(ROOT.glob('icom*.py')):
        if module.stem != 'icom_crop':
            extra.extend(['--hidden-import', module.stem])
    for rel in ('platforms/libqcocoa.dylib', 'platforms/libqoffscreen.dylib',
                'styles/libqmacstyle.dylib', 'imageformats/libqsvg.dylib',
                'iconengines/libqsvgicon.dylib'):
        plugin = plugin_root / rel
        source = Path(sysconfig.get_path('platlib')) / plugin
        extra.extend(['--add-binary', f'{source}:{plugin.parent}'])
    subprocess.run([
        sys.executable, '-I', '-B', '-m', 'PyInstaller', '--noconfirm',
        '--additional-hooks-dir', str(hooks),
        '--onedir', '--windowed', '--target-arch', 'arm64', '--name', NAME,
        '--osx-bundle-identifier', 'local.icomcrop.desktop',
        '--icon', str(HERE / 'AppIcon.icns'), '--add-data', f'{ROOT / "icons"}:icons',
        '--distpath', str(out), '--workpath', str(folder / 'build'),
        '--specpath', str(folder), *extra, str(ROOT / 'icom_crop.py')
    ], check=True, cwd=folder, env=env)
    app = out / f'{NAME}.app'
    contents = app / 'Contents'
    plist = contents / 'Info.plist'
    info = plistlib.loads(plist.read_bytes())
    info.update(CFBundleDisplayName=NAME, CFBundleShortVersionString=VERSION,
                CFBundleVersion=VERSION, LSMinimumSystemVersion='14.0',
                NSHighResolutionCapable=True, CFBundleDevelopmentRegion='en',
                NSDesktopFolderUsageDescription='Open the selected 4D scan and save cropped data.')
    plist.write_bytes(plistlib.dumps(info))
    add_licenses(contents)
    subprocess.run(['codesign', '--force', '--sign', '-', '--timestamp=none', app],
                   check=True, env=env)
    subprocess.run([sys.executable, '-I', '-B', HERE / 'verify.py', app],
                   check=True, env=env, cwd=folder)
    print('构建、签名检查及离屏启动通过。', app)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, help='独立构建目录，已有同名构建产物会被替换')
    build(parser.parse_args().folder.resolve())
