# Build the portable Windows x64 app

Use Python 3.10 or later, pip, and a dedicated build directory. You can cross-compile on an Apple Silicon Mac. Run these commands from the project root. They install the build tools in the build directory only. The target Windows machine does not need a separate Python installation.

```sh
python -m pip install --target build-win/compiler --only-binary=:all: --no-deps ziglang==0.13.0 pefile==2024.8.26
python -m pip download --dest build-win/wheels --index-url https://pypi.org/simple --only-binary=:all: --no-deps --platform win_amd64 --implementation cp --python-version 3.12 --abi cp312 --require-hashes -r packaging/windows/requirements.txt
python -I -B packaging/windows/build.py build-win
```

The first build downloads the x64 embeddable runtime from the [official Python 3.12.10 release](https://www.python.org/downloads/release/python-31210/) and verifies its SHA-256 checksum. The script rebuilds `build-win/dist/iCOM-Crop`, checks the PE architecture, GUI subsystem flag, and imported DLL symbols, then creates `build-win/iCOM-Crop-Windows-x64.zip` and verifies its archive checksums.

## Rebuilding and distribution

- If you edited only existing application Python files, append `--refresh` to the build command to reuse the runtime. Run a full build after adding or removing files.
- `launcher.c` calls `Py_Main` to run the app inside the executable's process. The relative import paths in `runtime/python312._pth` let you move the entire folder with the launcher and all dependencies together.
- `launcher.res` contains only the icon and version information. For a new release, update `packaging/VERSION` and both the numeric and string versions in `launcher.rc`. From `packaging/windows`, run `rc launcher.rc` with the Windows SDK resource compiler, then run a full build. The script checks the file and product versions in the executable.
- The Windows executable is unsigned. Review the list of binary packages and third-party licenses in `runtime/Licenses` before distribution.

## Run and test on Windows

Choose **Extract All** for the ZIP file, open the extracted folder containing `iCOM Crop.exe`, and double-click the executable. To run an offscreen startup test, open PowerShell in that folder and run the following commands.

```powershell
$run = Start-Process -FilePath '.\iCOM Crop.exe' -ArgumentList '--smoke-test' -Wait -PassThru
$run.ExitCode
```

An exit code of `0` indicates success. Cross-compilation provides only static checks of the Windows binaries. Run the final GUI startup test on Windows.
