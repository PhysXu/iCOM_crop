# Build the standalone app for Apple Silicon

The app runs on Apple Silicon Macs with macOS 14 or later. Install arm64 Python 3.14 and Apple's Command Line Tools on the build machine. The finished app includes Python and Qt, so users do not need to install either separately.

Run these commands from the project root. Use a dedicated build directory because rebuilding replaces existing output files with the same names.

```sh
python3.14 -m venv ./build-mac/venv
./build-mac/venv/bin/python -I -m pip install --only-binary=:all: --index-url https://pypi.org/simple -r packaging/macos/requirements.txt
./build-mac/venv/bin/python -I -B packaging/macos/build.py ./build-mac
```

The script uses PyInstaller's `--windowed --onedir` mode to create `build-mac/dist/iCOM Crop.app`. It reads the version from `packaging/VERSION` and bundles the `icom*.py` modules from the project root, Python, NumPy, SciPy, h5py, PyQt5, Qt plugins, interface icons, and dependency licenses. It then signs the app locally, verifies the signature in strict mode, and runs an offscreen startup test.

## Distribution

Copy the entire `.app` bundle and preserve its symbolic links. The build uses an ad hoc signature. It has no Developer ID signature or Apple notarization, so other Macs may display a security warning after download. Before public distribution, review the redistribution terms for the bundled dependencies. Their licenses are in `Contents/Resources/Licenses` inside the app.

## Verification

Run this command to recheck the signature, symbolic links, dynamic library paths, and offscreen startup. The verification script uses only the Python standard library. It starts the app with a temporary working directory and `HOME`, a system-only `PATH`, and no Python or Conda environment variables. When macOS allows `dyld` to log loaded libraries, the script also checks that every non-system binary loaded at runtime comes from the app bundle.

```sh
python3.14 -I -B packaging/macos/verify.py 'build-mac/dist/iCOM Crop.app'
```

The app's `--smoke-test` uses built-in simulated data to check the scan–detector angle and defocus fits, the electron wavelength calculation, and the conversion of defocus to nanometers. It opens the fit dialog, tests manual focus adjustment, crops a scan region, and compares every output value with the corresponding slice of the original 4D array. No experimental data is required.
