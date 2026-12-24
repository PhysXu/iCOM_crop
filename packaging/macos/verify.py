"""Check a locally built bundle without relying on any Python environment."""
from pathlib import Path
import argparse
import os
import platform
import plistlib
import re
import subprocess
from tempfile import TemporaryDirectory

MAGIC = {bytes.fromhex(s) for s in ('cffaedfe', 'feedfacf', 'cafebabe', 'cafebabf')}


def verify(app):
    contents = app / 'Contents'
    info = plistlib.loads((contents / 'Info.plist').read_bytes())
    binary = contents / 'MacOS' / info['CFBundleExecutable']
    frameworks = contents / 'Frameworks'
    plugins = frameworks / 'PyQt5/Qt5/plugins'
    for item in [binary, plugins / 'platforms/libqcocoa.dylib',
                 plugins / 'platforms/libqoffscreen.dylib', plugins / 'imageformats/libqsvg.dylib',
                 contents / 'Resources/icons/down.svg', contents / 'Resources/icons/up.svg',
                 contents / 'Resources/Licenses/Components.txt']:
        if not item.is_file():
            raise SystemExit(f'应用缺少 {item.name}')
    subprocess.run(['codesign', '--verify', '--deep', '--strict', app], check=True)
    detail = subprocess.check_output(['codesign', '-dv', '--verbose=4', app],
                                     text=True, stderr=subprocess.STDOUT)
    print(f'验证环境  macOS {platform.mac_ver()[0]} · {platform.machine()}')
    print('应用签名  已通过 codesign --verify --deep --strict')
    for line in detail.splitlines():
        if line.startswith(('Signature=', 'CDHash=')):
            print(line)

    links = 0
    macho = []
    for file in contents.rglob('*'):
        if file.is_symlink():
            if Path(os.readlink(file)).is_absolute() or not file.resolve(strict=True).is_relative_to(app):
                raise SystemExit(f'符号链接指向包外或固定路径 {file.name}')
            links += 1
        elif file.is_file():
            with file.open('rb') as stream:
                if stream.read(4) in MAGIC:
                    macho.append(file)
    print(f'包内符号链接  {links} 项均为有效相对路径')
    commands = subprocess.check_output(['otool', '-arch', 'arm64', '-l', *macho], text=True)
    # LC_ID_DYLIB records a library's install name, not a dependency.
    pattern = (r'cmd LC_(?:LOAD_DYLIB|LOAD_WEAK_DYLIB|REEXPORT_DYLIB|RPATH)'
               r'\s+cmdsize \d+\s+(?:name|path) (.*?) \(offset ')
    names = set(re.findall(pattern, commands))
    if not names or binary not in macho:
        raise SystemExit('未能检查 arm64 二进制依赖')
    for name in names:
        if name.startswith('@rpath/'):
            file = frameworks / name.removeprefix('@rpath/')
            if not file.is_file() or not file.resolve().is_relative_to(app):
                raise SystemExit(f'包内动态库缺失 {name}')
        elif not name.startswith(('/usr/lib/', '/System/Library/', '@loader_path', '@executable_path')):
            raise SystemExit(f'发现非系统外部路径 {name}')
    print(f'Mach-O  {len(macho)} 项，动态库和搜索路径中未发现系统以外的绝对路径')
    with TemporaryDirectory() as temp:
        result = subprocess.run([binary, '--smoke-test'], cwd=temp, env={
            'HOME': temp, 'TMPDIR': temp, 'LANG': 'en_US.UTF-8',
            'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'QT_QPA_PLATFORM': 'offscreen',
            'DYLD_PRINT_LIBRARIES': '1',
        }, stderr=subprocess.PIPE, text=True, timeout=90)
    if result.returncode:
        print('\n'.join(s for s in result.stderr.splitlines() if not s.startswith('dyld[')))
        raise SystemExit(f'离屏启动失败，退出码 {result.returncode}')
    loaded = set(re.findall(r'^dyld\[\d+\]: <[^>]+> (/.*)$', result.stderr, re.M))
    if loaded:
        included = [p for p in loaded if not p.startswith(('/System/', '/usr/lib/'))]
        for item in included:
            if not Path(item).resolve().is_relative_to(app):
                raise SystemExit(f'发现应用包外的非系统依赖 {item}')
        print(f'运行时  dyld 记录了 {len(included)} 项非系统二进制文件，均从应用包内加载')
    print('离屏自检  通过。临时 HOME 和工作目录，仅系统 PATH，未设置 Python 或 Conda 环境变量。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path)
    verify(parser.parse_args().app.resolve())
