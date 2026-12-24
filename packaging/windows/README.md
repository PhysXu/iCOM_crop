# Windows x64 便携版构建

构建时用 Python 3.10 或更新版本、pip 和一个专用工作目录。可以在 Apple Silicon Mac 上交叉编译。下列命令均在项目根目录执行。构建工具仅安装到工作目录，目标机器无需预装 Python。

```sh
python -m pip install --target build-win/compiler --only-binary=:all: --no-deps ziglang==0.13.0 pefile==2024.8.26
python -m pip download --dest build-win/wheels --index-url https://pypi.org/simple --only-binary=:all: --no-deps --platform win_amd64 --implementation cp --python-version 3.12 --abi cp312 --require-hashes -r packaging/windows/requirements.txt
python -I -B packaging/windows/build.py build-win
```

首次构建将从 [Python 官方发行页](https://www.python.org/downloads/release/python-31210/) 获取 3.12.10 x64 嵌入式运行库并验证 SHA-256。构建脚本会重建 `build-win/dist/iCOM-Crop`，检查 PE 架构、GUI 标志、应用 DLL 导入符号和 ZIP 校验和，生成 `build-win/iCOM-Crop-Windows-x64.zip`。

- 仅修改应用 Python 文件后，可追加 `--refresh` 复用已有运行库。增删文件时请完整重建。
- `launcher.c` 通过 `Py_Main` 在 EXE 进程内直接启动应用。相对导入路径由 `runtime/python312._pth` 指定。程序入口和所有依赖均可随整个文件夹移动。
- `launcher.res` 只包含图标和版本信息。若更换图标，可在 `packaging/windows` 内用 Windows SDK 的 `rc launcher.rc` 重新生成资源，再完整构建。
- 所用二进制包清单和第三方许可保存在 `runtime/Licenses`。Windows 程序未进行代码签名。对外分发前请核对相关许可。

在 Windows 上“全部解压”，进入包含 `iCOM Crop.exe` 的文件夹并双击程序。在 PowerShell 下也可进行离屏启动测试。

```powershell
$run = Start-Process -FilePath '.\iCOM Crop.exe' -ArgumentList '--smoke-test' -Wait -PassThru
$run.ExitCode
```

正常退出码为 0。交叉编译时执行的是静态检查，最终 GUI 启动测试需在 Windows 环境完成。
