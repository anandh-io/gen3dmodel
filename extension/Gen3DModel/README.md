# Gen3DModel

Gen3DModel is the Slicer module for the CT segmentation and 3D-modeling
pipeline. The Python file in this folder is the local Slicer loader; the main
UI and processing script are fetched from the configured HTTPS API.

## What it does

- Selects a CT volume and processing workflow.
- Requests a validated pipeline configuration from the API.
- Runs the generated processing script locally in Slicer.
- Imports the resulting body, bone, tissue, air, and other selected segments.
- Keeps patient CT data and inference work on the local workstation.

## Installation

1. Extract the extension ZIP into a permanent folder.
2. Add the folder containing `Gen3DModel.py` to Slicer's Additional Module
   Paths (`Edit > Application Settings > Modules`).
3. Remove older duplicate Gen3DModel paths, then restart Slicer.

The parent `extension/README.md` contains the full installation and download
authentication instructions. The installer can also be run from Slicer's
Python console with `runpy.run_path(...)`.

## Configuration

The default API URL is embedded in the loader. Administrators can generate a
new loader from the deployment API by setting `GEN3DMODEL_PUBLIC_URL` on the
server. The module's Reload action fetches the current API UI; reinstall the
extension when the loader or icon itself changes.

## Requirements

Slicer 5.12 or later, internet access to the trusted API, and the local
Slicer/TotalSegmentator processing dependencies required by the selected
workflow.

Never commit API keys, MongoDB credentials, patient data, or generated scene
files to this repository.
