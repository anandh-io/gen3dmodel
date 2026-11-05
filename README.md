# SolidBody Scripts

This project contains the API, processing pipeline, server-owned UI and distributable Slicer extension. The separate `3D_Slicer_Extentions` project is not needed for deployment.

```text
api/                  Routes, validation, bundling, UI and ZIP packaging
extension/            Complete downloadable extension and installation guide
solidbody_pipeline/   Processing stages and authoritative defaults
tests/                API, geometry, installer and cancellation checks
docs/gen3dmodel-api/   Current API examples
```

## Download and install

Deploy this project, then open `https://scripts-iitmed.vercel.app/extension/download` in Chrome. The browser prompts for username **gen3dmodel** and password **your API key**. Extract the downloaded ZIP and follow its README to add the `Gen3DModel` folder to Slicer's Additional module paths, or run its included `install.py` in Slicer. Restart Slicer. This source ZIP must be extracted; it is not a prebuilt Extension Manager package.

Detailed end-user instructions are in [extension/README.md](extension/README.md).

## Server configuration

- `SOLIDBODY_API_TOKEN`: required processing bearer key; also the ZIP download password.
- `GEN3DMODEL_DOWNLOAD_USERNAME`: optional browser download username (default `gen3dmodel`).
- `GEN3DMODEL_PUBLIC_URL`: public HTTPS deployment URL (default `https://scripts-iitmed.vercel.app`). Downloaded module, installer and documentation use this URL automatically.

Run locally with `python -m uvicorn api.index:app`. Public `/ui`, `/module.py`, `/install.py` and `/icon.png` endpoints support the existing bootstrap flow. `/extension/download` requires HTTP Basic authentication so browsers display their built-in credential prompt. Processing still requires Bearer authentication. No secrets are included in the ZIP.

The ZIP is generated in memory from an explicit list of six extension files; caches, repository history, patient data and server code are excluded. A browser may remember Basic credentials for the session, so it may not prompt on every download.

## Validation

Run `python -m unittest discover -s tests -v` with backend Python and repeat using Slicer's PythonSlicer for the numerical tests. `tests/slicer_ui_smoke.py` verifies real widgets and popup cancellation. Full CT inference requires the processing dependencies and models described in the extension README.
