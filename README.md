# iCOM Crop

**[Download for Mac · Apple Silicon](https://github.com/PhysXu/iCOM_crop/releases/download/v1.1.0/iCOM-Crop-macOS-arm64.zip)** &nbsp; · &nbsp; **[Download for Windows · x64](https://github.com/PhysXu/iCOM_crop/releases/download/v1.1.0/iCOM-Crop-Windows-x64.zip)**

[v1.1.0 release notes](https://github.com/PhysXu/iCOM_crop/releases/tag/v1.1.0) · [SHA-256 checksums](https://github.com/PhysXu/iCOM_crop/releases/download/v1.1.0/SHA256SUMS.txt)

Select a region of a 4D-STEM scan on a real-space image and save the original diffraction patterns in that region. The desktop app runs locally. Both downloads include Python and the required libraries.

**New in v1.1.0** — The small-angle **4D-NBED** mode checks whether the data support a defocus estimate. If the estimate is uncertain, the app opens a virtual annular dark-field (ADF) image for cropping and explains which check failed. You can still view iCOM or enter a known defocus.

![Small-angle demo showing six separate diffraction disks, a virtual ADF preview and an 80 by 64 scan selection](docs/images/nbed.png)

*The built-in 4D-NBED example has no imposed parallax. The warning above the image explains why the app left defocus undetermined. All screenshots in this guide use synthetic data.*

[Install](#install) · [First crop](#first-crop) · [Open experimental data](#open-experimental-data) · [4D-NBED](#small-angle-4d-nbed) · [Calibrate and refocus](#calibrate-and-refocus) · [Export](#select-and-export) · [Troubleshooting](#troubleshooting) · [Source](#run-from-source)

## Install

| Platform | Start the app |
| --- | --- |
| macOS 14 or later, Apple Silicon (arm64) | Extract the ZIP, move **iCOM Crop.app** to Applications and double-click it. This build has a local ad hoc signature and has not been notarized by Apple. |
| Windows 10 or 11, 64-bit x86 | Right-click the ZIP, choose **Extract All**, open the extracted folder and double-click **iCOM Crop.exe**. Keep the adjacent `runtime` folder with the executable. The Windows build is unsigned. |

The operating system may ask you to verify the download. Compare the archive with the [published checksums](https://github.com/PhysXu/iCOM_crop/releases/download/v1.1.0/SHA256SUMS.txt) using `shasum -a 256` on macOS or `Get-FileHash -Algorithm SHA256` in PowerShell. Only open a build you trust.

The interface is in Simplified Chinese. This guide pairs each action with its on-screen label.

## First crop

1. Open **Examples** (`示例`) and choose **Separated disks** (`分离衍射盘 · 4D-NBED`). The app detects the central bright-field (BF) disk, estimates the rotation and tests the available parallax.
2. Check the preview selector next to **Real space** (`实空间`). This example opens in **Virtual ADF** (`虚拟 ADF`). An amber notice marks the defocus as undetermined.
3. Drag a rectangle across the sample. To reproduce the screenshot above, set **X** to `32`, **Y** to `20`, **Width** (`宽`) to `80` and **Height** (`高`) to `64`.
4. Click **Save 4D data as** (`另存四维数据…`), choose a folder and save a NumPy file. The output shape is `(64, 80, 64, 64)`. The first two dimensions are the selected height and width. Each scan point retains its full `64 × 64` diffraction pattern.
5. Try **Bilayer lattice** (`双层晶格 · 4D-STEM`) for an example with measurable parallax. Enter the example calibration below to see a signed defocus in nanometres.

![Bilayer lattice example with fitted rotation, physical calibration and a 128 by 96 scan rectangle](docs/images/icom-crop.png)

## Open experimental data

Click **Open data** (`打开数据…`), drag a file into the window, or use `⌘O` on Mac or `Ctrl+O` on Windows. The app reads the selected array in blocks. A compressed HDF5 scan can take time to decompress. The progress bar and **Cancel** (`取消`) remain available during processing.

| Input | What to check |
| --- | --- |
| NumPy `.npy` | A nonempty, real-valued four-dimensional array. |
| HDF5 `.h5`, `.hdf5`, `.hspy`, `.emd`, MATLAB v7.3 | Select the dataset containing the 4D diffraction intensities if the file contains several candidates. A HyperSpy dataset often has a path such as `/Experiments/<name>/data`. |
| Binary `.raw`, `.bin`, `.dat` | Enter the stored dimensions, axis order, dtype, endianness, header size and any per-frame padding. Padded frames require the two scan axes first. |

The **Axis order** (`轴序`) selector describes the dimensions **as stored**. The default is `Y, X, qy, qx`, with scan rows and columns first, then detector rows and columns. For an array of shape `(128, 128, 256, 256)` with a known `256 × 256` scan and `128 × 128` diffraction patterns, select `qy, qx, Y, X` if both planes are stored row first. Changing the axis order reloads the array and clears the selection.

The reconstruction uses the four-dimensional intensities alone. The app does not look for sidecar JSON files, an external HAADF image, a defocus value in a filename or instrument calibration in HDF5 attributes. Enter experimental scales manually, including for calibrated HyperSpy files.

## Small-angle 4D-NBED

The selector beside **Open data** sets the analysis mode. The line below the filename shows the mode actually in use.

| Mode | When to use it |
| --- | --- |
| **Auto** (`自动识别`) | Default. Looks for a central disk with radius at most 15% of the shorter detector dimension and at least one isolated satellite resembling a Bragg disk. This is a geometry check. It cannot measure the convergence angle in mrad. |
| **4D-NBED** (`4D-NBED · 小会聚角`) | Choose for small, separated disks, particularly if the satellites are faint. Uses radial edge fitting, two independent ADF regions for direction and stricter defocus checks. |
| **4D-STEM** | Standard iCOM workflow for a larger bright-field disk. Retains the near-focus search used in v1.0.0. |

Changing modes on the same data recalculates the previews and preserves the crop rectangle. Check the central disk on the sampled mean diffraction pattern. Click to set its center, or edit **Center X/Y** (`中心 X/Y`). **Detect BF disk** (`识别明场盘`) restores the detected values.

- **BF disk radius** (`明场盘半径`) is the physical aperture radius in detector pixels. In NBED mode, correcting the center or this radius rebuilds the virtual detector masks when you apply or refit.
- **Integration radius** (`积分半径`) limits the pixels used for the center of mass (COM). It defaults to about 1.12 times the BF radius. Zero includes the whole detector. The parallax fit stays inside the BF disk.
- **Fit defocus and angle** (`拟合离焦与夹角`) reruns the automatic analysis. A failed NBED fit clears any previous compensation and returns to virtual ADF. **Angle only** (`仅估角`) estimates the rotation from uncompensated COM and keeps the current shear.

### Reading the reliability result

A reliable rotation can coexist with an undetermined defocus. With small convergence angles, even substantial defocus can shift a disk-edge view by a fraction of one scan pixel. Separated crystalline disks alone do not guarantee measurable parallax.

| What you see | What it means |
| --- | --- |
| **Regional checks passed** (`分区验证通过`) | The signed solution passed the NBED checks. The app shows the corrected iCOM preview. Inspect **Fit curve** (`拟合曲线`) before interpreting the value quantitatively. |
| **Defocus undetermined** (`离焦未定`) | The data did not support a consistent signed fit. **Zero in the compensation field means correction is off. It is not a measurement of zero defocus.** Crop directly on virtual ADF or choose another preview. |
| **Direction undetermined** (`方向与离焦符号未定`) | The two ADF regions provided weak or conflicting evidence. The minimum-curl angle can still be useful modulo 180°. |

Use the **Real space** selector to compare images at the same scan coordinates. Virtual images are integrated intensities divided by the total positive intensity at each scan point. A detector appears only when its mask can be formed.

| Preview | Signal |
| --- | --- |
| `虚拟 ADF` | Broad annulus outside 1.35 times the BF radius, up to the largest centered circle within the detector. Default for an inconclusive NBED fit. |
| `ADF 内环` and `ADF 外环` | Two non-overlapping parts of the annulus, also used to check contrast polarity. |
| `虚拟 BF` | Intensity inside the central disk. |
| `Bragg 暗场` | Summed signal from detected isolated satellite disks. Useful for locating domains. Disk detection is approximate. |
| `iCOM` and `未补偿 iCOM` | Integrated COM with the currently applied compensation and without compensation. |

If the broad ADF image is unavailable or constant, the app looks for usable contrast in Bragg dark field, BF and the individual rings, then falls back to uncompensated iCOM. Check the BF position if expected views are missing.

## Calibrate and refocus

Under **Experimental parameters** (`实验参数`), enter the values for your acquisition. The numbers below reproduce the **bilayer lattice demo only**.

| Field | Example | Effect |
| --- | ---: | --- |
| Accelerating voltage (`加速电压`) | 80 kV | Calculates the relativistic electron wavelength. When the angular scale is known, voltage does not enter the shear conversion. |
| Convergence semi-angle (`会聚半角`) | 25 mrad | Together with BF radius, sets the angle per detector pixel. Use the half-angle. |
| Scan step (`扫描步长`) | 0.025 nm | Sets the real-space pitch. For example, 0.25 Å equals 0.025 nm. |

The app switches from shear `b` to **Δf (nm)** when the semi-angle, scan step and BF radius are positive. Changing the scales relabels the same shear. **Reuse across files** (`跨文件沿用`) retains the three inputs for later scans. **Clear** (`清空`) resets them. The disk is detected separately for each file.

Enter a signed **Δf (nm)** or **Shear** (`剪切 b`) and press Return or **Update iCOM** (`更新 iCOM`). The app keeps the selection. To turn compensation off, click **Reset to zero** (`归零`) and apply. Use **Fit defocus and angle** to return to automatic fitting.

| Uncompensated iCOM | Refocused iCOM |
| :---: | :---: |
| ![Uncompensated lattice and hole edges](docs/images/uncompensated.png) | ![The same synthetic lattice after applying the fitted shift](docs/images/compensated.png) |

In the bilayer example, the fitted rotation is about +32° and the example scale gives approximately +5.56 nm. The orange line marks the interpolated peak of the 65-plane reconstruction score. Agreement measures consistency with the single-defocus model. It is not a confidence probability.

![Focus curve showing a peak near positive 5.56 nm for the bilayer example](docs/images/focus-fit.png)

**Subtract background** (`去背景`) and **Invert** (`反色`) affect the display only. **Normalize and suppress outliers** (`归一化与异常点抑制`) affects fitting and preview computation. All three leave the exported patterns unchanged.

## Select and export

The top-left scan point is `(0, 0)`. X increases to the right and Y increases downward. The bottom controls use scan pixels. Hover over the size readout to see the physical extent when a step is available.

| Action | Control |
| --- | --- |
| Draw or replace a rectangle | Left-drag. Hold Shift and drag to redraw inside an existing rectangle. |
| Move or resize | Drag the interior or a handle. Arrow keys move the focused selection by one scan pixel. |
| Zoom or pan | Use the wheel or +/− controls. Right- or middle-drag to pan. **Fit** (`适应`) restores the full field. |
| Select all or clear | **Select all** (`全选`), **Clear** (`清除`) or Esc. |
| Save | **Save 4D data as** (`另存四维数据…`), `⌘S` or `Ctrl+S`. Choose a destination and format. |

The exporter reads the selected region from the source. **Every scan point keeps its complete diffraction pattern, original values and dtype.** All outputs use `[Y, X, qy, qx]` order. A source with different storage order is transposed to these axes. Leave a margin around the feature if a later reconstruction needs neighboring illumination positions.

- **NumPy** (`.npy`) contains the cropped 4D array only.
- **HDF5** (`.h5` or `.hdf5`) stores the array at `/data`. The `roi_xyxy` attribute contains the upper-left and exclusive lower-right bounds. The `metadata_json` attribute records the applied preview parameters, mode, calibration and fit information. When the fit is inconclusive, `focus_status` is `undetermined` and `defocus_nm` is `null`. Reopening the file runs a new analysis.

The app protects the original file from overwrite. It writes a temporary file in the destination directory and replaces an existing destination only after confirmation and a successful write.

<details>
<summary>Verify an exported crop in Python</summary>

This example uses the bilayer screenshot and a source already in canonical axis order.

```python
import numpy as np

source = np.load("scan.npy", mmap_mode="r", allow_pickle=False)
crop = np.load("crop.npy", mmap_mode="r", allow_pickle=False)
x, y, width, height = 48, 36, 128, 96
expected = source[y:y + height, x:x + width, :, :]
assert crop.shape == expected.shape
assert crop.dtype == expected.dtype
for row in range(height):
    assert crop[row].tobytes() == expected[row].tobytes()
print(crop.shape, crop.dtype)
```

</details>

## Troubleshooting

| Symptom | What to try |
| --- | --- |
| Auto selected 4D-STEM for separated disks | Select **4D-NBED** explicitly. Faint, clipped or distorted disks can defeat automatic recognition. |
| The disk is off-center or missing | Check the axis order. Set the center and BF radius manually, adjust the COM radius and refit. The radial detector needs a visible edge and a radius of at least two detector pixels. |
| Only shear appears | Check that the semi-angle, scan step and BF radius are positive. Voltage alone cannot establish the length scale. |
| The curve button is disabled | No automatic fit is active. Check the amber notice or hover over the fit note. Manual changes can also clear the automatic fit. |
| The direction looks reversed | Compare the two 180° branches. If the detector and scan have different handedness, enable **Mirror qy** (`镜像 qy`) and refit. A mirror and a 180° rotation are different operations. |
| The save button is disabled | Wait for processing to finish and draw a rectangle or select all. The full dimensions shown in the empty controls do not imply an active selection. |

## Run from source

Use Python 3.10 or newer. From the project root, run the following commands in a virtual environment.

```sh
python -m pip install -r requirements.txt
python icom_crop.py
```

You can pass a file directly with `python icom_crop.py "/path/to/scan.hspy"`. See the build instructions for [Apple Silicon](packaging/macos/README.md) and [Windows x64](packaging/windows/README.md).

```sh
python -B -m unittest discover -s tests -v
python -B icom_crop.py --smoke-test
```

The offscreen smoke test loads both synthetic examples, checks the lattice fit and calibration, changes defocus, exports a crop and checks that the separated-disk example selects virtual ADF.

## Method and limits

<details>
<summary>Rotation, defocus conversion and 4D-NBED acceptance criteria</summary>

### Rotation and sign

The angle maps detector coordinates to scan coordinates. Positive angles are clockwise on screen, with X to the right and Y downward. The model assumes equal X and Y spacing within each plane. Optional detector Y reflection precedes rotation.

Minimizing squared curl of the COM field determines the angle modulo 180°. The pairs `(θ, b)` and `(θ + 180°, −b)` give the same parallax shifts. **Switch 180°** (`切换 180°`) reverses both quantities after a joint fit. With manual settings, it changes the angle only. The polarity check assumes that projected potential and ADF contrast correlate positively. Thick, magnetic or strongly diffracting samples can violate that assumption.

### Physical scale

Let R be the BF radius in detector pixels, α the convergence semi-angle in mrad, s the scan pitch in nm and b the signed displacement in scan pixels per detector pixel. The small-angle convention is Δf = −C10.

```text
angular pitch (mrad / detector pixel) = α / R
disk-edge shift (scan pixels)        = b × R
defocus (nm)                         = 1000 × b × R × s / α
manual shear                         = Δf × α / (1000 × R × s)
```

Calibration errors propagate directly to the reported length. Displayed decimal places do not indicate measurement uncertainty.

### Fitting and rejection

The app estimates the rotation from a two-component curl and divergence calculation. It uses neighboring BF views to estimate the parallax phase slope, then scores 65 fixed shear candidates by longitudinal integrated power minus transverse leakage. A local quadratic interpolation refines the maximum. The procedure does not iteratively update an object or a probe.

- **Standard mode** uses a central scan window of at most 256 × 256. It can search near zero when parallax is weak. Interpret the sign near focus with caution.
- **4D-NBED** fits the central region up to 192 × 192, repeats the fit at 80% of the fitting radius and checks two or four non-overlapping scan regions. Each region needs at least 32 × 32 scan points. The routine stops at the first failed check.
- The NBED tests check two-dimensional structure, neighbor coherence, mirror ambiguity and a distinct interior peak. They require a phase-slope agreement of at least 0.75, a curl contrast of at least 0.40 and at least 0.75 scan pixels of predicted shift at the fitting radius. The endpoint scores must fall at least 4% below the peak.
- Repeat fits must agree to within 12° and 20% of the main shear after matching equivalent branches. Both ADF rings must support the same direction with an absolute local correlation of at least 0.25. The broad ADF image is excluded from this vote because it contains both rings.
- If the joint NBED fit fails, a separate full-field minimum-curl estimate can still supply a candidate angle. A missing defocus result means the data failed one or more checks. It does not establish that the probe was in focus.

These thresholds are conservative implementation choices. Scan distortion, sample tilt, astigmatism, low signal, strong multiple scattering and very large shifts can invalidate the model. Use the preview for navigation and cropping. Quantitative phase or aberration measurements require separate validation.

### Additional reading

The [py4DSTEM paper](https://academic.oup.com/mam/article/27/4/712/6888063) describes COM and rotation calibration. The [4D-Explorer guide](https://fourdexplorer.readthedocs.io/en/latest/calibration/rotational_correction/additional_180.html) discusses the remaining 180° ambiguity. See also [tilt-corrected 4D-STEM imaging](https://arxiv.org/abs/2510.01493) and [abTEM sign conventions](https://abtem.github.io/doc/user_guide/appendix/conventions.html).

</details>
