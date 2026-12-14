# Gen3DMonitor

Gen3DMonitor is the separate clinical workflow monitor for reviewing and
correcting an existing `HN_` monitoring scene. It is not the segmentation
generation pipeline and does not replace Gen3DModel.

## Workflow

1. Open Gen3DMonitor in Slicer.
2. Verify the team access token and log in.
3. Import an `.mrb` scene whose filename starts with `HN_`.
4. Use Scene and Controls to save, reload, import, or remove the scene.
5. Start a slice correction from Slice Editor. Before starting, the Red axial
   view can be scrolled normally. During correction, the selected slice is
   locked while zoom and pan remain available.
6. Select a label, then use Paint or Erase. Mouse, Undo, and Redo are also
   available. Paint is configured for single-label voxel ownership, so painted
   voxels overwrite another visible label rather than creating overlaps.
7. Monitor slice durations, correction timestamps, and operator sessions in
   the Monitor sections. Save the scene to persist the MRML metadata.

## Installation

Extract the monitor extension ZIP and add the folder containing
`Gen3DMonitor.py` to Slicer's Additional Module Paths. The package includes the
PNG logo and all custom SVG toolbar icons. Remove older duplicate module paths
before restarting Slicer.

The API installer endpoint can also install the current module and icon assets
directly. Reinstall after a deployment changes the Python loader or icons;
Reload updates the remote UI but cannot replace a stale local module path.

## API deployment

The monitor uses the same API deployment as the pipeline unless the server
sets `GEN3DMODEL_PUBLIC_URL` to another HTTPS base URL. The API provides the
monitor UI, module source, extension ZIP, icon assets, access-token validation,
operator sessions, and metadata synchronization.

Required server-side secrets are configured in the deployment environment, not
in this folder. Never commit access tokens, MongoDB credentials, or patient
scene files.

## Troubleshooting

- If icons are missing, reinstall the latest ZIP and remove duplicate module
  paths in Slicer.
- If an old UI appears, check `slicer.util.modulePath("Gen3DMonitor")` and
  confirm that Slicer loaded this copy.
- If the API is unavailable, the local scene and MRML metadata remain the
  source of truth; cloud synchronization can retry later.
