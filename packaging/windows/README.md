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

An exit code of `0` indicates success. This exercises Qt offscreen with two synthetic examples. For a native launch, start the EXE without arguments. Wait for the bilayer lattice in a responsive window and close it normally.

The [Windows EXE startup workflow](../../.github/workflows/windows-exe.yml) runs both checks on a hosted Windows x64 runner. It downloads the public ZIP, checks its SHA-256 and the EXE product version, then starts the packaged application from a separate working directory. Both processes must exit with code 0 within the time limits. The job uses only the application and its built-in examples. It has no repository permissions and does not check out the source.

The workflow is pinned to the v1.3.1 archive and runs when that release is published. To repeat the test, select **Actions → Windows EXE startup → Run workflow** on the main branch. To target another release, change the release tag in the job condition and environment and set the expected archive digest.

A full build keeps `numpy/_core/tests/_natype.py`. The bundled SciPy imports this helper through `numpy.testing`. Rebuild from the pinned wheels if a previous distribution lacks it.
