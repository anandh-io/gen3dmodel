# SolidBody / Gen3DModel

One project serves the Slicer UI, generates processing scripts and builds the extension ZIP. The separate extension repository is not required.

## Project layout

```text
api/
  index.py             HTTP routes and authentication
  configuration.py     Validation and schema derived from pipeline defaults
  artifacts.py         One shared Python script bundler
  hosting.py           Extension files and on-demand ZIP generation
  ui.py                Slicer panel fetched by Reload
extension/
  Gen3DModel/           Small Slicer module and icon
  install.py           Optional installer
  README.md            End-user setup instructions
  CMakeLists.txt       Optional Slicer extension build
tools/                 Standalone Slicer entry scripts and voxel audit
solidbody_pipeline/    Image processing code, grouped by processing stage
tests/                 Backend and Slicer regression checks
docs/
  API.md               Endpoint reference
  examples/            Default and partial POST requests
```

## Where to change things

| Change | File |
| --- | --- |
| Processing thresholds/defaults | `solidbody_pipeline/config.py` |
| Default target, speed and body mode | `run_pipeline` arguments in `solidbody_pipeline/pipeline.py` |
| Run stages or cancellation | `solidbody_pipeline/pipeline.py` |
| Body / skin / bone / air | Matching files in `solidbody_pipeline/` |
| TotalSegmentator process and caching | `solidbody_pipeline/totalsegmentator.py` |
| UI labels and controls | `api/ui.py` |
| HTTP endpoints or auth | `api/index.py` |
| Downloaded ZIP contents | `api/hosting.py` |
| Local Slicer loader | `extension/Gen3DModel/Gen3DModel.py` |

Defaults are read from the processing source. There are no generated defaults or metadata copies to keep synchronized. Tests check standalone/API/UI defaults agree. If changing the four public defaults, update the explicit standalone settings in `tools/SolidBody.py` too.

## Request flow

1. Browser downloads `/extension/download` after a username/password prompt. The ZIP is rebuilt in memory on every request.
2. The installed Slicer module loads `/ui` without a key.
3. Apply submits settings to `/pipeline` without an API key.
4. The backend validates settings and returns a Python artifact assembled from `solidbody_pipeline`.
5. Slicer verifies the artifact digest and runs it against the selected CT. CT data stays local.

## Run the API

From this directory:

```powershell
python -m pip install -r requirements.txt
$env:SOLIDBODY_API_TOKEN = "your-key"
python -m uvicorn api.index:app
```

For Vercel, deploy this directory using `vercel.json` and set environment variables in the deployment settings:

| Variable | Purpose / default |
| --- | --- |
| `SOLIDBODY_API_TOKEN` | ZIP password and configuration-schema key |
| `GEN3DMODEL_DOWNLOAD_USERNAME` | ZIP username; `gen3dmodel` |
| `GEN3DMODEL_PUBLIC_URL` | Public HTTPS base URL; `https://scripts-iitmed.vercel.app` |

See [API reference](docs/API.md) and [extension installation](extension/README.md). Changing code requires redeployment before hosted downloads reflect it. Changing the deployment URL requires downloading the module again.

Use **Results > Export Dataset** for patient-numbered nnU-Net CT/label pairs and
original MRB scenes. See [dataset export](docs/DATASET_EXPORT.md) for folder layout,
manual numbering, validation, and updating existing patients.

## Standalone scripts

Run the files under `tools/` inside Slicer. `SolidBody.py` starts segmentation, `CT_Interpolated_1mm.py` and `CT_Interpolated_0_5mm.py` create interpolated CTs, and `Check_Unused_Voxels.py` audits voxel ownership. Keep the whole project together so the entry scripts can import `solidbody_pipeline`.

## Verify changes

```powershell
python -m unittest discover -s tests -v
```

Repeat with Slicer's PythonSlicer for NumPy/SciPy/VTK tests. Backend Python covers HTTP tests; Slicer Python covers numerical helpers. Each skips dependencies provided by the other. `tests/slicer_ui_smoke.py` runs inside Slicer for widget and popup-close checks. These tests do not run full model inference.
