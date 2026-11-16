# Apply/startup workflow audit

## Findings

Apply requests code on a network worker, but the returned artifact executes on Slicer's UI thread. Before the original progress window existed, startup imported the bundled modules, validated the CT intensity data, searched resumable results, asked update questions, converted optional GTV masks, and deep-copied an existing segmentation for rollback. Native CT validation unnecessarily calculated percentiles, mean, variance, and full Float64 slab copies even though that path consumed only exact range/nonfinite checks. Auto-v2 also performed one consecutive duplicate largest-island pass and generated an initial 3D surface before the body mask was edited.

The artifact measured about 167 KB and compiled in approximately 0.001 seconds in a local sample. That excludes executing/importing dependencies and does not prove cold imports are free. The screenshot alone cannot identify the running instruction. No duplicate Apply execution or infinite loop was reproduced, but guards are now explicit.

## Changes

- Show a named progress dialog before the API request and artifact loading. Reuse the same dialog for pipeline preparation and stage progress.
- Direct script execution also shows preparation before CT validation, GTV conversion or rollback snapshots.
- Block duplicate Apply while a request/pipeline is active, including re-entry via Qt processEvents.
- Clean up processing UI on request failures, validation failures, early return and completion.
- Native CT checks retain exact min/max, numeric type, geometry, HU plausibility and NaN/Inf rejection. Skip unused distribution calculations and yield between slabs. Interpolated CT validation retains its full original distribution/provenance checks.
- Remove Auto-v2's duplicate consecutive island pass and defer its initial display surface until the mask is prepared. Keep native Joint smoothing, Opening, filling, Hollow and final display settings unchanged.
- Log API wait, artifact compilation, preflight phases, and native effect durations. Console logs distinguish validation, rollback and actual smoothing from code download/loading.

On a synthetic Int16 volume matching the screenshot dimensions (512 x 512 x 184), native intensity checking measured about 0.446 s before versus 0.006 s after, with identical exact range/nonfinite results. This is a validation-only benchmark, not an end-to-end segmentation speed claim.

## What remains CPU-intensive

SciPy island/fill work and native VTK/ITK morphology, Joint smoothing (100 native iterations), Hollow and mesh generation remain CPU operations. TotalSegmentator inference device/quality and model task ordering are unchanged. High CPU use during these stages can be normal. Native effect calls still run synchronously on the UI thread; showing startup earlier does not make every native operation asynchronous. Moving MRML/Qt operations to arbitrary Python threads would risk scene correctness and is not attempted. Rollback copies are retained to protect manual corrections.

## Validation and rollout

Regression checks cover exact CT range/nonfinite rejection, visible progress before request and preflight, repeated Apply rejection, cleanup after network/validation errors, and real synthetic Auto-v2 processing. Re-run grouped-class and manual-correction/rollback Slicer smoke checks before rollout. No patient data was used for benchmarks. Update the API and pipeline code together. The loader includes request-error cleanup and compilation timing, so synchronize the installed loader and restart Slicer for those local changes.

## Confirmed patient-dependent RTSTRUCT conversion issue

A later screenshot isolated the stall to Preparing selected RTSTRUCT GTV. `arrayFromSegmentBinaryLabelmap` calls `ExportSegmentsToLabelmapNode` on the source segmentation. When binary representations are absent, the installed Slicer conversion path converts all source segments, even when the export requests only GTV. A synthetic four-segment closed-surface RTSTRUCT reproduced all four binary masks being generated. This affects cases needing conversion more than cases with already-created binary masks.

`rtstruct_gtv_mask` now copies only the chosen GTV_T/GTV-T (fallback GTV) to a hidden temporary segmentation, retaining the source representation and all conversion parameters. Export/conversion occurs only on that one-segment copy, then the temporary node is removed. The source RTSTRUCT is unchanged. Timing logs include source representation, source contour count, isolated-copy duration and conversion/export duration. No contour simplification, quality reduction or changed resampling settings are introduced. A genuinely complex single GTV may still require CPU-intensive conversion.
