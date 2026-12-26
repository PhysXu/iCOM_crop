# iCOM Crop

**[Download for Mac · Apple Silicon](https://github.com/PhysXu/iCOM_crop/releases/download/v1.3.1/iCOM-Crop-macOS-arm64.zip)** &nbsp; · &nbsp; **[Download for Windows · x64](https://github.com/PhysXu/iCOM_crop/releases/download/v1.3.1/iCOM-Crop-Windows-x64.zip)**

[v1.3.1 release notes](https://github.com/PhysXu/iCOM_crop/releases/tag/v1.3.1) · [SHA-256 checksums](https://github.com/PhysXu/iCOM_crop/releases/download/v1.3.1/SHA256SUMS.txt)

Draw a rectangle on a real-space preview of a 4D-STEM or 4D-NBED scan and save the original diffraction patterns inside it. Use a defocus-corrected integrated center-of-mass (iCOM) image or a virtual detector image to locate the region. The desktop app runs locally. Both downloads include Python and the required libraries.

**Windows startup fix in v1.3.1** · If an earlier Windows build fails to start, extract the entire new ZIP into a fresh folder. It restores a NumPy module that SciPy loads at startup. No separate Python installation is required. [Windows EXE test](https://github.com/PhysXu/iCOM_crop/actions/workflows/windows-exe.yml)

**Auto Detect Axes** · When you open a file, iCOM Crop checks which two dimensions form the scan and whether the detector needs a mirror correction. [Review the evidence](#check-axes-and-mirror) before saving. You can override either setting or click **Auto Detect Axes** to reset both.

![Small-angle demo showing six satellite disks around the central disk, a virtual ADF preview and an 80 by 64 scan selection](docs/images/nbed.png)

*The built-in 4D-NBED example has no imposed parallax. The notice explains why defocus is undetermined. You can still crop on the virtual annular dark-field (ADF) image. All screenshots use synthetic data.*

<details>
<summary>See the same 4D-NBED example in Simplified Chinese</summary>

![Simplified Chinese interface with the same virtual ADF preview and crop](docs/images/nbed-zh.png)

</details>

[Install](#install) · [First crop](#first-crop) · [Open experimental data](#open-experimental-data) · [Axes and mirror](#check-axes-and-mirror) · [4D-NBED](#small-angle-4d-nbed) · [Calibrate and refocus](#calibrate-and-refocus) · [Export](#select-and-export) · [Troubleshooting](#troubleshooting) · [Source](#run-from-source)

## Install

| Platform | Start the app |
| --- | --- |
| macOS 14 or later, Apple Silicon (arm64) | Extract the ZIP, move **iCOM Crop.app** to Applications and double-click it. This build has a local ad hoc signature and has not been notarized by Apple. |
| Windows 10 or 11, 64-bit x86 | Right-click the ZIP, choose **Extract All**, open the extracted folder and double-click **iCOM Crop.exe**. Keep the adjacent `runtime` folder with the executable. The Windows build is unsigned. |

The operating system may ask you to verify the download. Compare the archive with the [published checksums](https://github.com/PhysXu/iCOM_crop/releases/download/v1.3.1/SHA256SUMS.txt) using `shasum -a 256` on macOS or `Get-FileHash -Algorithm SHA256` in PowerShell. Only open a build you trust.

The app starts in English. The menu at the top right switches between **English** and **简体中文** while keeping the fit, calibration, preview, crop rectangle, zoom and pan. The app remembers your choice. This guide uses the English labels. Native Open and Save dialogs follow your operating system's language.

## First crop

1. Open **Examples** and choose **Separated disks · 4D-NBED**. The app detects the central bright-field (BF) disk, estimates the rotation and checks for parallax.
2. Look at the selector next to **Real space**. This example opens in **Virtual ADF**. An amber notice marks defocus as undetermined.
3. Drag a rectangle across the sample. To reproduce the crop above, set **X** to `32`, **Y** to `20`, **Width** to `80` and **Height** to `64`.
4. Click **Save 4D data as…**, choose a folder and save a NumPy file. Its shape is `(64, 80, 64, 64)`. The first two dimensions are the selected height and width. Each scan point retains its full `64 × 64` diffraction pattern.
5. Choose **Examples → Bilayer lattice · 4D-STEM** to try a scan with measurable parallax. Enter the [example calibration](#calibrate-and-refocus) to see the signed defocus in nanometers.

![Bilayer lattice example with fitted rotation, physical calibration and a 128 by 96 scan rectangle](docs/images/icom-crop.png)

## Open experimental data

Click **Open data…**, drag a file into the window, or use `⌘O` on Mac or `Ctrl+O` on Windows. The app reads the selected array in blocks. A compressed HDF5 scan can take time to decompress. The progress bar and **Cancel** remain available during processing.

| Input | What to check |
| --- | --- |
| NumPy `.npy` | A nonempty, real-valued four-dimensional array. |
| HDF5 `.h5`, `.hdf5`, `.hspy`, `.emd`, MATLAB v7.3 | Select the dataset containing the 4D diffraction intensities if the file contains several candidates. A HyperSpy dataset often has a path such as `/Experiments/<name>/data`. |
| Binary `.raw`, `.bin`, `.dat` | Enter **Dimensions** in file order, **Data type**, byte order, **File header (bytes)** and any **Frame trailer (bytes)**. Selecting **Axis order in file** manually overrides automatic grouping. Padded frames require the two scan axes first. |

The reconstruction uses the four-dimensional intensities alone. The app does not look for sidecar JSON files, an external HAADF image, a defocus value in a filename or instrument calibration in HDF5 attributes. Enter experimental scales manually, including for calibrated HyperSpy files.

## Check axes and mirror

Start with the **Axes** bar below the toolbar. Compare the scan dimensions and diffraction pattern size with your acquisition settings. In **Mean pattern**, look for the expected bright-field disk. A square array can look plausible even when two axes are swapped.

| Status | What to check |
| --- | --- |
| **Planes detected** | The app found a likely pair of scan dimensions. Within each pair it assigns labels in file order, first `Y` then `X` for the scan and first `qy` then `qx` for the detector. A single scan cannot establish the absolute axis names. |
| **Check axes** | The evidence was inconclusive. The app keeps the four stored dimensions in order as `Y, X, qy, qx` and skips automatic mirror detection. Check the file layout before saving. |
| **Manual axes** | The app uses the order you selected. Changing **Axes** reloads the data and checks the mirror setting again for that order. |

**Axes** labels the dimensions **as stored**. For example, suppose the stored shape is `(128, 128, 256, 256)` and the scan is `256 × 256`. If both planes are stored row first, choose `qy, qx, Y, X`. The detector occupies dimensions 0 and 1, and the scan occupies 2 and 3.

**Mirror qy** under **Scan rotation** reflects the detector Y component before rotation. If the status reads **Mirror off / Uncertain**, the app has left the mirror off and the relative handedness is unresolved. If you know the detector geometry, set the checkbox and click **Fit defocus and angle**. A manual mirror setting survives a change of analysis mode. **Auto Detect Axes** reruns both checks and replaces manual axis and mirror settings.

### Read the detection details

Click **Detection details** to inspect the initial estimates. The dialog is read-only. Use the main window to make changes.

![Axis detection dialog comparing six scan and detector assignments and both mirror settings](docs/images/axis-detection.png)

- **Scan axes** and **Detector axes** use zero-based indices into the stored shape. The highlighted row shows the current grouping. The app forms sampled intensity projections for all six ways of choosing two scan dimensions. Each row covers four possible orders within the two pairs.
- **Sampled CV** is the standard deviation of total frame intensity divided by its mean. A low value suggests a consistent dose across the scan. The app also looks for a circular BF edge in the complementary projection. A dash under **BF radius (px)** means no radius was available for that candidate. A low CV alone cannot establish the scan dimensions.
- A **fast scan axis** hint comes from differences between neighboring scan points across several patches. Sample texture can mimic a scan direction. The hint never changes the axis order.
- The **Mirror qy** table compares **Off** and **On**. Lower **Curl fraction** and more **Region votes** favor a setting whose COM field fits a gradient across the scan. Higher **Parallax score** means the shifts between neighboring BF views better match that setting. Weak shifts or structure along only one direction can make even a high score unreliable. Weak or conflicting evidence leaves the estimate **Uncertain**.

**What happens to a selection?** Swapping `X` and `Y` within the same scan pair transposes the rectangle, including its origin and size, so it still covers the same scan points. Choosing a different pair of scan dimensions clears it. Swapping only `qx` and `qy` keeps the rectangle and transposes every exported diffraction pattern. **Mirror qy** affects reconstruction only.

## Small-angle 4D-NBED

The selector beside **Open data…** sets the analysis mode. The line below the filename shows the mode in use.

| Mode | When to use it |
| --- | --- |
| **Auto** | Default. Looks for a central disk with radius at most 15% of the shorter detector dimension and at least one isolated satellite resembling a Bragg disk. This geometry check cannot measure the convergence angle in mrad. |
| **4D-NBED** | Choose for small, separated disks, particularly if the satellites are faint. Uses radial edge fitting, two disjoint ADF regions for direction and stricter defocus checks. |
| **4D-STEM** | Standard iCOM workflow for a larger bright-field disk. Includes a near-focus search for scans with weak parallax. |

Changing modes on the same data recalculates the previews and preserves the crop rectangle. Check the central disk in **Mean pattern**. Click to set its center, or edit **Center X** and **Center Y**. **Detect BF disk** restores the detected values.

- **BF radius (px)** is the aperture radius in detector pixels. In NBED mode, correcting the center or this radius rebuilds the virtual detector masks when you apply or refit.
- **COM radius** limits the pixels used for the center of mass (COM). It defaults to about 1.12 times the BF radius. Zero selects **All**, which includes the whole detector. The parallax fit stays inside the BF disk.
- **Fit defocus and angle** reruns the automatic analysis. A failed NBED fit clears any previous compensation and normally returns to **Virtual ADF**. **Angle only** estimates the rotation from uncorrected COM and keeps the current shear.

### Reading the reliability result

A reliable rotation can coexist with an undetermined defocus. In the separated-disk example above, both ADF rings support a rotation near +38°, but the scan has too little parallax to estimate defocus. With small convergence angles, even substantial defocus can shift a disk-edge view by a fraction of one scan pixel. Separated crystalline disks alone do not guarantee measurable parallax.

| What you see | What it means |
| --- | --- |
| **Regional checks passed** | The signed solution passed the NBED checks. The app shows the corrected iCOM preview. Inspect **Fit curve** before interpreting the value quantitatively. |
| **Defocus undetermined. No correction applied.** | The data did not support a consistent signed fit. **Zero in the field means correction is off. The actual defocus remains unknown.** Crop directly on **Virtual ADF**, choose another preview or enter a known defocus. |
| **Direction and defocus sign undetermined** | The two ADF regions provided weak or conflicting evidence. The minimum-curl angle can still be useful modulo 180°. |

Use the **Real space** selector to compare images at the same scan coordinates. Virtual images are integrated intensities divided by the total positive intensity at each scan point. A detector appears only when its mask can be formed.

| Preview | Signal |
| --- | --- |
| **Virtual ADF** | Broad annulus outside 1.35 times the BF radius, up to the largest centered circle within the detector. Default for an inconclusive NBED fit. |
| **Inner ADF** and **Outer ADF** | Two non-overlapping parts of the annulus, also used to check contrast polarity. |
| **Virtual BF** | Intensity inside the central disk. |
| **Bragg dark field** | Summed signal from detected isolated satellite disks. Useful for locating domains. Disk detection is approximate. |
| **iCOM** and **Uncorrected iCOM** | Integrated COM with the currently applied compensation and without compensation. |

If the broad ADF image is unavailable or constant, the app looks for usable contrast in **Bragg dark field**, **Virtual BF** and the individual rings, then falls back to **Uncorrected iCOM**. Check the BF position if expected views are missing.

## Calibrate and refocus

Under **Calibration**, enter the values for your acquisition. The numbers below reproduce the **bilayer lattice demo only**.

| Field | Example | Effect |
| --- | ---: | --- |
| **Voltage (kV)** | 80 | Accelerating voltage sets the relativistic electron wavelength. When the angular scale is known, voltage does not enter the shear conversion. |
| **Semi-angle (mrad)** | 25 | The convergence half-angle divided by the BF radius gives the angle per detector pixel. |
| **Step (nm)** | 0.025 | Sets the real-space scan pitch. For example, 0.25 Å equals 0.025 nm. |

The app switches from **Shear b** to **Δf (nm)** when the semi-angle, scan step and BF radius are positive. Changing the scales relabels the same shear. **Reuse inputs** retains the three calibration values for later scans. **Clear** in the **Calibration** panel resets them. The app detects the disk separately for each file.

Enter a signed **Δf (nm)** or **Shear b** and press Return or click **Update iCOM**. The app keeps the selection. To turn compensation off, click **Zero**, then **Update iCOM**. Use **Fit defocus and angle** to return to automatic fitting.

| Uncorrected iCOM | iCOM with fitted compensation |
| :---: | :---: |
| ![Uncompensated lattice and hole edges](docs/images/uncompensated.png) | ![The same synthetic lattice after applying the fitted shift](docs/images/compensated.png) |

In the bilayer example, the fitted rotation is about +32° and the example scale gives approximately +5.56 nm. Click **Fit curve** to inspect the 65-plane reconstruction score. The orange line marks the interpolated peak. **Agreement** measures consistency with the single-defocus model. It cannot establish a probability that the estimate is correct.

![Focus curve showing a peak near positive 5.56 nm for the bilayer example](docs/images/focus-fit.png)

**High-pass** subtracts a Gaussian background (σ = 4 scan pixels) from the displayed iCOM image. **Invert** reverses the displayed contrast. **Normalize and suppress outliers** affects fitting and preview computation. All three leave the exported patterns unchanged.

## Select and export

The top-left scan point is `(0, 0)`. X increases to the right and Y increases downward. The bottom controls use scan pixels. Hover over the size readout to see the physical extent when a step is available.

| Action | Control |
| --- | --- |
| Draw or replace a rectangle | Left-drag. Hold Shift and drag to redraw inside an existing rectangle. |
| Move or resize | Drag the interior or a handle. Arrow keys move the focused selection by one scan pixel. |
| Zoom or pan | Use the wheel or +/− controls. Right- or middle-drag to pan. **Fit** restores the full field. |
| Select all or clear | In **Crop**, use **Select all** or **Clear**. Esc also clears the selection. |
| Save | **Save 4D data as…**, `⌘S` or `Ctrl+S`. Choose a destination and format. |

The exporter reads the selected scan points directly from the source. **Each point keeps its full diffraction pattern, original numerical values and dtype.** Defocus correction, rotation, **Mirror qy** and preview filters never change the saved intensities. Leave a margin around the feature if a later reconstruction needs neighboring illumination positions.

Both formats use `[Y, X, qy, qx]` order. **Axes** determines how the stored dimensions map to that order. For example, selecting `Y, X, qx, qy` tells the exporter to transpose each detector frame. For square frames, the shape stays the same after transposition, so check the detector labels before saving.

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
| The scan size or detector size looks wrong | Open **Detection details** and compare the stored shape with your acquisition settings. Set **Axes** manually if you know the layout. **Auto Detect Axes** discards both manual overrides. |
| Auto selected 4D-STEM for separated disks | Select **4D-NBED** explicitly. Faint, clipped or distorted disks can defeat automatic recognition. |
| The disk is off-center or missing | Check the axis order. Set the center and BF radius manually, adjust the COM radius and refit. The radial detector needs a visible edge and a radius of at least two detector pixels. |
| Only shear appears | Check that the semi-angle, scan step and BF radius are positive. Voltage alone cannot establish the length scale. |
| The curve button is disabled | No automatic fit is active. Check the amber notice or hover over the fit note. Manual changes can also clear the automatic fit. |
| The direction looks reversed | Check the axis labels and mirror estimate first. If the detector and scan have different handedness, enable **Mirror qy** and refit. Use **Switch 180°** to compare the two possible directions for a given handedness. |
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

The offscreen smoke test checks axis and mirror detection, the diagnostic dialog, the lattice fit and calibration, and selection retention across language and defocus changes. It compares a saved crop with the source and checks that the separated-disk example selects virtual ADF.

## Method and limits

<details>
<summary>Axis detection, mirror selection, rotation, defocus conversion and 4D-NBED acceptance criteria</summary>

### Axis detection and relative handedness

The app ranks the six scan pairs by the coefficient of variation (CV) of sampled frame totals. It checks the corresponding detector projections for a circular BF edge. When the first sampling pass leaves gaps in a proposed detector plane, the app can repeat the check with a regular detector grid. Automatic assignment requires a clear lead in CV and a unique detected BF edge on the winning candidate. A strongly varying dose, clipped disk or poorly sampled edge can leave the grouping unresolved.

For a detected or manually specified grouping, the app compares the two mirror settings on the same data. The spatial test minimizes the curl of the uncorrected COM field for each setting. The full-field preference needs support from at least three of four scan regions, with no opposing vote. Independently, a parallax test compares phase slopes between neighboring BF views over possible rotations and signed shears. It requires measurable shifts and sufficient two-dimensional structure. Either test can resolve the mirror setting on its own. If both are inconclusive or they disagree, the app reports **Uncertain**.

### Rotation and sign

The angle maps detector coordinates to scan coordinates. Positive angles are clockwise on screen, with X to the right and Y downward. The model assumes equal X and Y spacing within each plane. Optional detector Y reflection precedes rotation.

Minimizing squared curl of the COM field determines the angle modulo 180°. The pairs `(θ, b)` and `(θ + 180°, −b)` give the same parallax shifts. After a joint fit, **Switch 180°** rotates the angle by 180° and reverses the defocus sign. With manual settings, it changes the angle only. The polarity check assumes that projected potential and ADF contrast correlate positively. Thick, magnetic or strongly diffracting samples can violate that assumption.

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

The joint fit treats scan rows and columns symmetrically. It removes offsets along both directions from the COM fields for the Fourier rotation estimate and excludes narrow bands around both frequency axes to suppress scan stripes. The rotation minimizes weighted COM curl. Neighboring BF views provide the parallax phase slope. The app then scores 65 shear candidates by longitudinal integrated power minus transverse leakage. A local quadratic interpolation refines the maximum.

- **Standard mode** uses a central scan window of at most 256 × 256. When parallax is weak, it can estimate rotation from spatial COM curl across the full scan and search near zero shear. Interpret the sign near focus with caution.
- **4D-NBED** fits the central region up to 192 × 192, repeats the fit at 80% of the fitting radius and checks two or four non-overlapping scan regions. Each region needs at least 32 × 32 scan points. The routine stops at the first failed check.
- The NBED tests check two-dimensional structure, neighbor coherence, mirror ambiguity and a distinct interior peak. They require a phase-slope agreement of at least 0.75, a curl contrast of at least 0.40 and at least 0.75 scan pixels of predicted shift at the fitting radius. The endpoint scores must fall at least 4% below the peak.
- Repeat fits must agree to within 12° and 20% of the main shear after matching equivalent branches. Both ADF rings must support the same direction with an absolute local correlation of at least 0.25. The broad ADF image is excluded from this vote because it contains both rings.
- If the joint NBED fit fails, a separate full-field minimum-curl estimate can still supply a candidate angle. A missing defocus result means the data failed one or more checks. The probe may still have been out of focus.

These thresholds are conservative implementation choices. Scan distortion, sample tilt, astigmatism, low signal, strong multiple scattering and very large shifts can invalidate the model. Use the preview for navigation and cropping. Quantitative phase or aberration measurements require separate validation.

### Additional reading

The [py4DSTEM paper](https://academic.oup.com/mam/article/27/4/712/6888063) describes COM and rotation calibration. The [4D-Explorer guide](https://fourdexplorer.readthedocs.io/en/latest/calibration/rotational_correction/additional_180.html) discusses the remaining 180° ambiguity. See also [tilt-corrected 4D-STEM imaging](https://arxiv.org/abs/2510.01493) and [abTEM sign conventions](https://abtem.github.io/doc/user_guide/appendix/conventions.html).

</details>
