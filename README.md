# SolidBody Scripts

```text
api/                  HTTP routes, validation, artifact bundling, server-owned Slicer UI
solidbody_pipeline/   Processing stages and authoritative constants
tests/               API, configuration, geometry and Slicer smoke tests
docs/gen3dmodel-api/  Current contract examples
SolidBody.py          Standalone Slicer entry point
CT_Interpolated_*.py   Standalone interpolation entry points
Check_Unused_Voxels.py Voxel audit tool
```

`solidbody_pipeline/config.py` and the `run_pipeline` argument defaults are the source of settings. The API derives its defaults from these files. The extension contains no copied settings, schema or processing source. The mathematical pipeline has not been changed by the loader cleanup.

Run the service from this directory with `python -m uvicorn api.index:app`. Set `SOLIDBODY_API_TOKEN` in the server environment. Deploy this project before installing the simplified extension because it requires the public `GET /ui` endpoint (only processing needs the auth key). See `API_CONTRACT.md` for request details.

Run `python -m unittest discover -s tests -v` using backend Python for API tests, and repeat with Slicer's `PythonSlicer.exe` for NumPy/SciPy/VTK geometry tests. Run Slicer with `--no-main-window --python-script <absolute path totests/slicer_ui_smoke.py>` for real widget verification.

The ignored local `discovery-before-cleanup.zip` preserves obsolete discovery/proposal documents removed from the active tree.
