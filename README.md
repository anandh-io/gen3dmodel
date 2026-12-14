# SolidBody / Gen3DModel / Gen3DMonitor

This is the primary project for the Slicer segmentation pipeline and the
clinical monitoring extension. One API deployment serves the Slicer UI,
generates processing scripts, validates access, and builds both extension
ZIPs. The separate older extension repository is not required.

## System overview

```text
Slicer + Gen3DModel loader  ->  FastAPI API  ->  generated script runs locally
Slicer + Gen3DMonitor       ->  local MRML metadata + optional MongoDB sync
```

The MRML scene is the source of truth for patient data, segmentation edits,
and monitor metadata. Cloud synchronization is an optional remote audit copy;
it is not a replacement for saving the scene.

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
  Gen3DMonitor/          Clinical monitor module, logo, and custom SVG icons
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

Detailed guides: [Gen3DModel](extension/Gen3DModel/README.md),
[Gen3DMonitor](extension/Gen3DMonitor/README.md), and
[installation](extension/README.md).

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

## Confirmed local Slicer installation

The currently running Slicer 5.12.4 loads the extension from:

```text
D:\KS_ANANDH\HN_PROJECT\3D_Slicer\Installed_Extentions\Gen3DModel-extension\Gen3DModel\Gen3DModel.py
```

This is separate from the workspace source at
`3D_Slicer_Scripts\extension\Gen3DModel\Gen3DModel.py`. After changing the
loader, synchronize the workspace file to the installed path and reload the
Gen3DModel module (or restart Slicer). Verify the loaded path with
`slicer.util.modulePath("Gen3DModel")` in Slicer's Python Console.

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

### Deploy on Render

This repository includes `render.yaml` for a Render web service. Create a new
Blueprint from the repository, or create a Python web service with:

```text
Build command: python -m pip install --upgrade pip && python -m pip install -r requirements.txt
Start command: uvicorn api.index:app --host 0.0.0.0 --port $PORT
Health check: /health
```

Set `SOLIDBODY_API_TOKEN` and `MONGODB_URI` as secret environment variables in
Render. `MONGODB_DATABASE` defaults to `Gen3DModel`; do not commit credentials
to the repository. Render supplies `PORT` automatically.

Use **Results > Export Dataset** for patient-numbered nnU-Net CT/label pairs and
original MRB scenes. See [dataset export](docs/DATASET_EXPORT.md) for folder layout,
manual numbering, validation, and updating existing patients.

The **Tasks** dropdown selects All, Body, Bone, Tissues, Air, and Fat. All checks
every stage; individual checks keep All synchronized. Tasks execute in fixed order:
Body/shell → Bone → Tissues → Air → residual Fat. Existing selected outputs prompt
for update (Yes replaces that task's segments; No reuses/skips it). Unselected
outputs and manual corrections are protected voxel-for-voxel. Lower-priority new
outputs exclude those masks. Overlaps between protected masks, or conflicts with
an update of a higher-priority class, are reported instead of silently clipping
the protected data. Failed/cancelled updates restore the prior segmentation and
display settings from an in-memory backup. Body geometry is required for Tissues, Air, and Fat if Body is not selected.
GTV and Bone may run alone or together without creating Body or a placeholder shell. Task choices do not invalidate
otherwise matching saved results or model caches. Bone and Tissues share inference
models; selecting either may run shared models while replacing only selected classes.
The task dropdown replaces the former opt-in Air/Fat dialogs for new outputs.
An optional tumor task appears only when a linked RTSTRUCT contains GTV_T
(also accepting GTV-T or GTV T), or otherwise GTV. GTV-N is not a fallback.
All includes the available tumor task. It copies the contour to a GTV segment on
the selected CT grid without editing the source RTSTRUCT. Interpolated CTs may
use an RTSTRUCT linked to their recorded original CT. Ambiguous matching contours
are rejected rather than selecting one by scene order. Voxel priority becomes
preserved shell → GTV → Bone → other tissues → Air → residual Fat. GTV is not
silently clipped to the manual threshold envelope, but shell voxels remain reserved.
Existing protected manual outputs are still checked for conflicts: include their
tasks in the update or resolve those overlaps manually before replacing GTV.
When Fat is selected and an earlier selected task will run, existing residual Fat
is released before processing and regenerated last. It is not treated as a locked
completed result in that case. For example, selected Body/Air/Fat with Body skipped
and Air missing runs Air then Fat. If no earlier task runs, Fat retains its normal
Yes/No update prompt. Unselected Fat remains protected. A failed run restores the
previous Fat along with the other existing results.

Manual correction is optional. For a staged workflow, run Body and Bone, correct
Bone in Segment Editor, run Tissues with Bone unselected (or decline its update),
correct tissues, then select Air and/or Fat. The current corrected masks are the
inputs to later stages. Visibility and colors of protected segments remain intact.
Selecting All still supports automatic processing in the original anatomical order.
Choosing Yes to update a task intentionally replaces that task's manual edits;
choosing No protects them. Residual Fat fills remaining unassigned interior voxels;
it is not an automatic fat-versus-muscle classifier. Muscle corrections can be
made on the existing Deep back muscle segment before the residual fill stage.

## Standalone scripts

Run the files under `tools/` inside Slicer. `SolidBody.py` starts segmentation, `CT_Interpolated_1mm.py` and `CT_Interpolated_0_5mm.py` create interpolated CTs, and `Check_Unused_Voxels.py` audits voxel ownership. Keep the whole project together so the entry scripts can import `solidbody_pipeline`.

## Verify changes

```powershell
python -m unittest discover -s tests -v
```

Repeat with Slicer's PythonSlicer for NumPy/SciPy/VTK tests. Backend Python covers HTTP tests; Slicer Python covers numerical helpers. Each skips dependencies provided by the other. `tests/slicer_ui_smoke.py` runs inside Slicer for widget and popup-close checks. These tests do not run full model inference.

### Current final class scheme

See [the fixed final classes](docs/FINAL_CLASSES.md). New results use Air, Body, Bone, Brain (including Spinal cord), Eyes, Lungs, Thyroid, CS, Other, optional GTV, Parotid, and reference-only Support. This supersedes older class descriptions above. Old datasets remain unchanged and require a separate new dataset folder for the new scheme.

## Gen3DMonitor flow

Gen3DMonitor is separate from automatic segmentation generation. After an
operator verifies an access token and logs in, it imports only an `HN_*.mrb`
monitoring scene. The local module creates or reads a
`Gen3DMonitor_Metadata` scripted module node. Its `MetadataJson` attribute
stores start time, last correction update, current slice, per-slice duration,
visits, operators, and session information.

Before a correction visit, the Red axial view behaves like normal Slicer
navigation. **Start Slice** captures the visible slice, focuses the Red view,
and blocks wheel-based slice changes while preserving zoom and pan. **End
Slice** records elapsed time and restores navigation. The UI displays one-based
slice numbers; the host stores zero-based indices. Paint and Erase are bound to
the existing SolidBody segmentation and CT source and use single-label voxel
ownership.

Monitor metadata is saved inside the MRML scene. Only authenticated monitor
metadata is sent during synchronization; the CT volume is not uploaded by the
normal workflow. Local UI refreshes do not upload data. Cloud sync is
throttled to five minutes, with a final save/close attempt where possible.

## API responsibilities

| Area | Routes | Responsibility |
| --- | --- | --- |
| Health/build | `/health`, `/version` | Render health and deployment fingerprint. |
| Gen3DModel UI | `/ui`, `/module.py`, `/install.py` | Dynamic Slicer loader/UI assets. |
| Pipeline | `/pipeline`, `/ct-enhancement` | Validate settings and return local artifacts. |
| Gen3DModel download | `/extension/download` | Password-protected ZIP. |
| Monitor UI/assets | `/monitor/ui`, `/monitor/module.py`, `/monitor/icon...` | Monitor UI, loader, logo, and SVG icons. |
| Monitor auth | `/monitor/auth/verify`, `/monitor/auth/login`, `/monitor/auth/logout` | Token and operator sessions. |
| Monitor data | `/monitor/sessions`, `/monitor/sync` | Session table and optional metadata sync. |

The API should be exposed only over HTTPS. Normal pipeline responses contain
configuration and generated code, not patient CT voxels.

## Render deployment

The deployment blueprint is [render.yaml](render.yaml). Create a Blueprint
from this repository, or configure a Python web service with:

```text
Build:  python -m pip install --upgrade pip && python -m pip install -r requirements.txt
Start:  uvicorn api.index:app --host 0.0.0.0 --port $PORT
Health: /health
```

Set these in Render's environment settings, never in Git:

| Variable | Required | Purpose |
| --- | --- | --- |
| `SOLIDBODY_API_TOKEN` | Yes | Download/configuration authentication. |
| `MONGODB_URI` | For cloud monitor data | MongoDB connection string. |
| `MONGODB_DATABASE` | No | Defaults to `Gen3DModel`. |
| `GEN3DMODEL_DOWNLOAD_USERNAME` | No | Defaults to `gen3dmodel`. |
| `GEN3DMODEL_PUBLIC_URL` | Recommended | HTTPS URL embedded in new loaders. |

After changing code, redeploy before downloading extensions. After changing
`GEN3DMODEL_PUBLIC_URL`, reinstall both Slicer extensions so their loaders use
the new API base URL.

## Development rules

- Processing behavior belongs in `solidbody_pipeline/`.
- Gen3DModel remote UI belongs in `api/ui.py`.
- Gen3DMonitor remote UI belongs in `api/monitor_ui.py`.
- Mandatory local monitor/Slicer logic belongs in
  `extension/Gen3DMonitor/Gen3DMonitor.py`.
- ZIP contents and dynamic assets belong in `api/hosting.py`.
- Keep workspace source and manually installed Slicer copies separate; verify
  the loaded path with `slicer.util.modulePath(...)`.
- Never commit patient scenes, API tokens, MongoDB credentials, or generated
  model outputs.

## Common update procedure

1. Make the change in this primary project.
2. Run backend/unit tests and syntax checks.
3. Reinstall or synchronize a changed local Slicer module.
4. Reload the Slicer module and confirm its loaded path.
5. Deploy Render and test `/health`, `/version`, and the relevant UI/download
   endpoint.
6. Download a fresh extension ZIP when loader or icon assets changed.
