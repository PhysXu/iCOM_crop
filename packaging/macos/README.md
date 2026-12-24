# 构建 Apple Silicon 独立应用

适用于 macOS 14 或更高版本的 Apple Silicon Mac。构建机需安装 arm64 Python 3.14 和 Apple Command Line Tools。完成后运行应用无需预装 Python 或 Qt。

在源码根目录执行以下命令。构建目录应专用，重复构建会覆盖其中的同名产物。

```sh
python3.14 -m venv ./build-mac/venv
./build-mac/venv/bin/python -I -m pip install --only-binary=:all: --index-url https://pypi.org/simple -r packaging/macos/requirements.txt
./build-mac/venv/bin/python -I -B packaging/macos/build.py ./build-mac
```

脚本用 PyInstaller 的 `--windowed --onedir` 模式生成 `build-mac/dist/iCOM Crop.app`。它会一并装入 Python、NumPy、SciPy、h5py、PyQt5、Qt 插件、界面图标和依赖许可文件，随后进行本地临时签名、严格签名验证及离屏启动测试。

交付时请复制整个 `.app` 包，保留其中的符号链接。独立应用只经过本地 ad hoc 签名，未使用 Developer ID 签名和 Apple 公证。通过网络分发后，其他 Mac 可能显示安全提示。需要公开分发时请先核对依赖组件的再分发条款，第三方许可位于应用包的 `Contents/Resources/Licenses`。

可用下面的命令复核签名、包内符号链接、动态库位置和离屏启动。验证脚本只用标准库。它在临时工作目录和临时 HOME 下运行，清除 Python 与 Conda 环境变量，仅保留系统 PATH。在系统允许 dyld 输出加载记录时，还会确认实际加载的非系统二进制文件都位于应用包内。

```sh
python3.14 -I -B packaging/macos/verify.py 'build-mac/dist/iCOM Crop.app'
```

应用自身的 `--smoke-test` 使用内置模拟数据检查夹角与离焦拟合、电子波长与 nm 换算，打开拟合窗口并测试手动调焦，裁剪一块扫描区域并逐值比对输出与原始四维切片。自检无需用户的实验数据。
