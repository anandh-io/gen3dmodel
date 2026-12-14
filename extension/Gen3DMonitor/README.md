# Gen3DMonitor

Gen3DMonitor is the separate clinical workflow monitor for reviewing and
correcting an existing `HN_` monitoring scene. It is not the segmentation
generation pipeline and does not replace Gen3DModel.

## Architecture

- `Gen3DMonitor.py` creates the Slicer module, connects to Slicer/MRML,
  manages the active scene, binds Segment Editor, and keeps local timing state.
- `GET /monitor/ui` supplies the current monitor panel source.
- `/monitor/module.py`, `/monitor/install.py`, `/monitor/icon.png`, and the
  SVG icon routes supply installable assets.
- `/monitor/auth/*`, `/monitor/sessions`, and `/monitor/sync` handle token
  validation, operator sessions, and optional cloud metadata synchronization.

The scene is the local ground truth. Cloud sync is a remote copy and must not
replace the saved MRML scene.

## Workflow

1. Open Gen3DMonitor in Slicer.
2. Verify the team access token and log in.
3. Import an `.mrb` scene whose filename starts with `HN_`.
4. Use Scene and Controls to save, reload, import, or remove the scene.
5. Start a slice correction from Slice Editor. Before starting, the Red axial
   view scrolls normally. During correction, the selected slice is locked while
   zoom and pan remain available.
6. Select a label and use Paint or Erase. Mouse, Undo, and Redo are also
   available.
7. Review correction durations, timestamps, and operator sessions in Monitor.
   Save the scene to persist the MRML metadata.

## Slice correction behavior

Before **Start Slice**, the Red axial view remains a normal Slicer view. Wheel
scrolling changes slices, and Previous/Next or the slice input can navigate.
The UI shows slice numbers starting at 1; internal MRML/index values are
zero-based.

When **Start Slice** is pressed:

1. The currently visible Red slice becomes the correction target.
2. The Red view is focused in a single-view layout.
3. Wheel-based slice changes are blocked for that visit; zoom and pan remain.
4. The selected SolidBody segment and source CT are bound to Segment Editor.
5. Paint, Erase, Mouse, Undo, and Redo become available.

**End Slice** records the visit duration and restores navigation. Returning to
the same slice adds another visit and duration. Paint/Erase activity updates the
last correction timestamp with coalesced MRML writes to avoid excessive load.

Paint uses single-label voxel ownership: the selected label is written to the
painted voxel and conflicting visible label ownership is overwritten. Erase
clears the selected label.

## MRML metadata and persistence

The host creates a `vtkMRMLScriptedModuleNode` named
`Gen3DMonitor_Metadata`. Its `Gen3DMonitor.MetadataJson` attribute stores the
monitor record inside the scene, including:

- scene/patient identity and operator names;
- start, last-update, and completion/end information;
- current slice and correction visits;
- per-slice duration and visit counts;
- relevant operator session references.

Saving the monitoring scene saves this metadata together with segmentation
edits. If the network is unavailable, the MRML scene remains authoritative. A
later sync can upload metadata after connectivity returns.

## API calls and frequency

| Route | When used |
| --- | --- |
| `POST /monitor/auth/verify` | Access-token verification. |
| `POST /monitor/auth/login` | Login button. |
| `POST /monitor/auth/logout` | Logout, Slicer close, or finalization. |
| `POST /monitor/sessions` | Current operator session rows. |
| `POST /monitor/sync` | Periodic/manual metadata synchronization. |
| `GET /monitor/ui` | Load or reload monitor UI source. |

Local metadata/UI refresh does not create a cloud request. Cloud sync is
throttled to the configured interval (currently five minutes), with a final
attempt during save/close/exit where possible.

## Installation

Extract the monitor ZIP and add the folder containing `Gen3DMonitor.py` to
Slicer's Additional Module Paths. The package includes the PNG logo and all
custom SVG toolbar icons. Remove older duplicate module paths before restarting
Slicer.

The API installer can also install the current module and icon assets directly.
Reinstall after a deployment changes the local Python loader or icons; Reload
updates remote UI source but cannot replace a stale local module path.

Verify the loaded copy in Slicer's Python console:

```python
import slicer
print(slicer.util.modulePath("Gen3DMonitor"))
```

## Security and troubleshooting

Access tokens and MongoDB credentials are deployment secrets and are never
stored in this folder. Patient scenes remain local unless authenticated monitor
metadata synchronization is enabled.

- **Icons missing:** reinstall the latest ZIP and remove duplicate module paths.
- **Old UI appears:** check `slicer.util.modulePath("Gen3DMonitor")`.
- **Paint cursor but no edits:** reload the module, start a slice, and verify a
  SolidBody label and CT are bound to Segment Editor.
- **Scrolling locked unexpectedly:** reload the module to clear stale correction
  filters; locking during an active correction is intentional.
- **API offline:** continue using the local MRML scene; cloud sync can retry.
