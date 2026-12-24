iCOM Crop 1.3.0  ·  Windows x64

Right-click the ZIP and choose Extract All. Open the extracted folder and
double-click iCOM Crop.exe. Keep the runtime folder next to the executable.
Python, Qt, and the numerical libraries are included. No internet connection
or separate Python installation is required.

The app opens in English by default. Use the English / 简体中文 language
picker at the top right to switch languages.

1. Open a 4D diffraction file and check the scan and detector axis order.
   You can also drag a file onto iCOM Crop.exe. The app estimates the relative
   angle and defocus shear from the selected 4D array alone.

2. Optionally enter the accelerating voltage (kV), convergence semi-angle
   (mrad), and scan step (nm). The voltage determines the electron wavelength.
   The semi-angle, step size, and measured bright-field disk radius let the
   app convert defocus shear to nanometers.

3. Inspect the iCOM preview. To fine-tune focus, change the defocus value and
   update the preview. For small convergence angles and separated diffraction
   disks, choose 4D-NBED. If defocus is uncertain, the app displays virtual
   ADF. A defocus value of zero then means no compensation has been applied.

4. Drag a rectangle on any real-space preview. Check the starting position,
   width, and height, then save the crop as NPY or HDF5. Cropping selects
   scan positions only. Preview corrections do not alter diffraction values.

Supported systems are Windows 10 and 11 x64. The executable is unsigned.
See runtime\Licenses for third-party notices and runtime\app for the source.
