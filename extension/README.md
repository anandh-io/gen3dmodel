# Gen3DModel — installation and use

This ZIP contains the complete Slicer module, icon, installer and optional CMake build files. It is a source ZIP; extract it first (do not use Install Extension from File, which expects a built Slicer extension package).

## Install without building

1. Extract the ZIP into a permanent folder.
2. In Slicer, open Edit > Application Settings > Modules.
3. Add the extracted `Gen3DModel-extension/Gen3DModel` directory to Additional module paths. This is the folder containing `Gen3DModel.py`.
4. Remove any previous Gen3DModel module path to avoid duplicate modules. Restart Slicer.

Alternatively, use Slicer's Python Interactor to run the extracted installer:

```python
import runpy
runpy.run_path(r"C:/path/to/Gen3DModel-extension/install.py", run_name="__main__")
```

The installer copies the bundled module and icon into Slicer's application data folder and registers that folder. Restart Slicer afterward. No API key is stored by the installer.

## Run

The Gen3DModel icon appears immediately before the "Modules:" label in Slicer's module selection toolbar after startup. Click it to open the module. It does not create a separate toolbar row. To add this feature to an existing installation, replace the installed module with this updated version and restart Slicer; the panel's Reload button updates the remote UI only.

Open Gen3DModel to load the UI automatically from https://scripts-iitmed.vercel.app. Select the CT, workflow and settings, then click Apply. UI loading and processing require no API key. Downloads retain password authentication. Closing the segmentation progress popup cancels the workflow; a native operation already underway must return before cancellation takes effect. Partial scene results remain.

Requires Slicer 5.12, internet access, the processing dependencies (NumPy, SciPy, VTK, nibabel and TotalSegmentator), and the TotalSegmentator Slicer extension when using its body model. The module installer does not install models or inference dependencies.

## Download authentication

Open https://scripts-iitmed.vercel.app/extension/download in Chrome. Enter username `gen3dmodel` (or the username supplied by your administrator) and your API key as the password. This is the browser's HTTP Basic authentication dialog. The ZIP contains no credentials or patient data. Browsers may remember credentials for the current session.

## Update and deployment

Download and extract a new ZIP to update the module. UI and processing code are fetched from the server when used. Administrators configure `SOLIDBODY_API_TOKEN` for ZIP/password and processing authentication; optional `GEN3DMODEL_DOWNLOAD_USERNAME` changes the default download username. Set `GEN3DMODEL_PUBLIC_URL` on the server to change the deployment URL embedded in downloaded files. Re-download/reinstall after changing the URL.

All executable UI and processing code comes from the configured trusted HTTPS server. Keep this project/server under your control. The original external extension repository is not needed to deploy this Scripts project.
