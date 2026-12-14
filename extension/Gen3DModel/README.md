# Gen3DModel

Gen3DModel is the Slicer module for the CT segmentation and 3D-modeling
pipeline. The Python file in this folder is a small local Slicer loader; the
main UI and processing source are supplied by the configured HTTPS API.

## Architecture

There are two runtime parts:

1. **Local loader (`Gen3DModel.py`)** creates the Slicer panel, reads the
   selected CT, downloads the current UI, validates returned artifacts, and
   executes the generated script inside the local Slicer process.
2. **Pipeline API** validates configuration and returns the current UI or a
   self-contained processing artifact assembled from `solidbody_pipeline`.

CT volumes, segmentations, TotalSegmentator/MOOSE execution, temporary files,
and the resulting MRML scene remain on the workstation. The API supplies code
and configuration; normal processing does not upload the CT volume.

## What it does

- Selects a CT volume and processing workflow.
- Requests a validated pipeline configuration from the API.
- Runs the generated processing script locally in Slicer.
- Imports the selected body, bone, tissue, air, and other segments.
- Preserves protected/manual results according to the task rules.

Generated segments use a stable high-contrast dark palette grouped by anatomy
(bone, airway, lung, vascular, gland, and craniofacial families). Colors are
display metadata only and do not change training IDs, voxel masks, or model
results. New runs apply the palette to all final segments, including individual
vertebrae, ribs, and costal cartilage.

## Runtime flow

When the module opens, the loader requests `GET /ui` and executes the returned
UI source in Slicer. The UI reads available CT nodes and shows the controls. A
small `GET /version` request supplies the API/build status.

When **Apply** is pressed:

1. The selected workflow, target grid, speed, body mode, and tasks are
   serialized as JSON.
2. The loader posts that JSON to `POST /pipeline`.
3. The API validates the values and returns a configuration-specific artifact
   with a schema version and identity/hash.
4. Slicer verifies and executes that artifact locally against the selected CT.
5. The pipeline creates or updates the selected SolidBody segments and updates
   Slicer's display.

Progress, cancellation, and scene import are local Slicer operations. Closing a
progress dialog requests cancellation; a native model process may finish its
current operation before it can stop safely.

## Main API routes

| Route | Purpose |
| --- | --- |
| `GET /version` | Build/schema fingerprint used by the loader. |
| `GET /ui` | Current Gen3DModel panel source. |
| `POST /pipeline` | Validates settings and returns a local artifact. |
| `GET /ct-enhancement` | Optional CT enhancement script. |
| `GET /extension/download` | Password-protected extension ZIP. |
| `GET /module.py`, `GET /install.py` | Dynamic loader and installer sources. |

The API should be deployed over HTTPS. A UI change can be picked up with the
module Reload action. A changed loader, icon, or API base URL requires a new
download/reinstallation.

## Installation

1. Extract the extension ZIP into a permanent folder.
2. Add the folder containing `Gen3DModel.py` to Slicer's Additional Module
   Paths (`Edit > Application Settings > Modules`).
3. Remove older duplicate Gen3DModel paths and restart Slicer.

The parent `extension/README.md` contains full installation and download
authentication instructions. The bundled installer can also be run from the
Slicer Python console with `runpy.run_path(...)`.

## Configuration and security

The server's `GEN3DMODEL_PUBLIC_URL` controls the HTTPS base URL embedded in
new loaders and installers. `SOLIDBODY_API_TOKEN` protects downloads and
authenticated configuration routes. No API key is stored in this extension.

Keep API keys, MongoDB credentials, patient data, and generated scene files out
of source control. Use Slicer 5.12 or later, internet access to the trusted
API, and the local Slicer/TotalSegmentator dependencies required by the chosen
workflow.

## Troubleshooting

- **Old UI appears:** remove duplicate module paths and check
  `slicer.util.modulePath("Gen3DModel")`.
- **Download authentication fails:** use the administrator-provided username
  and API key as the browser password.
- **Pipeline unavailable:** check the API `/health`/`/version` response and
  confirm the Render environment variables are configured.
- **Model dependencies missing:** the loader does not install Slicer,
  TotalSegmentator models, or inference dependencies.
