# Configuration declaration-to-execution trace

**VERIFIED SOURCE** unless a paragraph says PROPOSED. Snapshot and all exact declarations/usages are indexed in [03](03_COMPLETE_CONFIGURATION_INVENTORY.md).

## Public parameter trace

| Key | Declaration and parse | Validation | Script generation | Local consumer / dependencies |
|---|---|---|---|---|
| target | GET handlers; original; Literal strings | FastAPI enum, generator membership, selection/provenance/geometry | Serialized call keyword or enhancement-module selection | `get_pipeline_ct`; native vs canonical interpolated reference; output follows selected reference |
| speed | GET handler; normal; Literal strings | Handler/builder/run_pipeline membership | Serialized keyword | `run_pipeline`: total normal/fast/faster; optional body normal/fast/fast; specialists always normal |
| outer_body | GET handler integer; 0; ge0/le1 | FastAPI bounds, run_pipeline membership; builder does not validate it independently | Python call literal | 0 manual threshold/cut; 1 Slicer TotalSegmentator widget; scene resume compares mode |
| higher_order_resampling | GET bool; false | Framework parsing; builder/runtime bool check | Python True/False literal | CLI flag for total/specialists; checkbox for optional body; cache/resume matching |

Sources: [API builders](../../api/index.py#L44), [handlers](../../api/index.py#L155), [run_pipeline](../../solidbody_pipeline/pipeline.py#L63), [selection](../../solidbody_pipeline/slicer_support.py#L70), [CLI](../../solidbody_pipeline/totalsegmentator.py#L210).

```mermaid
flowchart TD
    T[target] --> R[reference selection and validation]
    O[outer_body] --> M[manual threshold and RAS cut]
    O --> B[AI body widget]
    S[speed] --> Q[effective task quality]
    H[higher-order resampling] --> Q
    R --> E[body cleanup and sealed external envelope]
    M --> E
    B --> E
    E --> K[fixed voxel skin and saved interior]
    Q --> G[total and specialist predictions]
    G --> P[priority ownership]
    K --> P
    P --> A[Air candidates and final island filtering]
    A --> F[residual fill]
    F --> V[stored mask overlap and gap audit]
```

## Internal processing controls

* **Manual body:** `HU_MIN`, `POSTERIOR_CUT_DEPTH_MM`. The latter is a distance from minimum candidate RAS Y, not a fixed voxel index or scanner slice coordinate. AI body does not use these operations. [body helpers](../../solidbody_pipeline/body.py#L92).
* **Both body modes:** opening, closing and Gaussian settings; skin opening-close radius in mm; layer count in voxels. Skin is physically anisotropic on a native anisotropic grid. `HOLLOW_THICKNESS_MM` is dormant. [pipeline body block](../../solidbody_pipeline/pipeline.py#L295).
* **Devices:** `TS_CPU_ONLY` controls total CLI. `BONE_TOTALSEG_DEVICE` independently selects specialists. The optional body obtains CPU selection from its widget. One GUI device setting cannot reproduce these paths without a future adapter. [body AI path](../../solidbody_pipeline/body.py#L105), [specialists](../../solidbody_pipeline/bone.py#L18).
* **Bone:** smoothing activates only when kernel >0; posterior RAS cut only when not None. Task-specific required nonempty sets differ from import selections; optional neck bone masks may be empty while jugulars, eyes/optic nerves, parotids, skull and teeth can stop completion. [bone.py](../../solidbody_pipeline/bone.py#L18).
* **Air:** threshold, physical clearance, superior-to-inferior extent, closing radius and model trachea affect candidates. `AIR_OPENING_CLOSE_MM` is used as a radius. Final component filtering happens after higher-priority ownership. Zero/one disables size-based removal. Current source default is **1,000 voxels**, not the earlier conversational 200. [air_fat.py](../../solidbody_pipeline/air_fat.py#L7), [partition.py](../../solidbody_pipeline/partition.py#L7), [config.py](../../solidbody_pipeline/config.py#L19).
* **Class ownership:** Body is exterior-only and first; specific structures precede OtherOrg; Fat/fill is last. Names must be unique and match known priority identities. The zero-gap guarantee is within the saved interior plus skin, not the whole CT bounding box. The Fat label is a residual convention, not an attenuation-validated tissue measurement. [partition.py](../../solidbody_pipeline/partition.py#L7).
* **Enhancement:** 1 mm/0.5 mm reference volumes must retain source node linkage, expected provenance, exact geometry and Float32 intensities. Chained interpolation is rejected for segmentation reference validation. [validator](../../solidbody_pipeline/slicer_support.py#L345).

## Inherited, fixed and derived values

Body AI explicitly sets task, volume, output, quality and higher-order reconstruction. It invokes `widget.onApplyButton()`, which in the locally installed extension also reads CPU, robust crop, small blobs, body crop and naming settings and may handle image sequences. Those values are not backend-defined defaults. Effective values are UNKNOWN until runtime. The external source path and functions are in 03. Future capabilities must resolve them rather than present a false single-source configuration.

Task model spacing, patch shape, normalization and licensing derive from installed model packages/plans, not this repository's target query. Importing selected labels does not mean the model ran only a selected ROI. RAS limits and cache fingerprints are derived local data. Colors, opacity, UI dimensions, parser patterns, buffer sizes and provenance strings are implementation policy, not automatically editable settings.

## Resume and cache interactions

Scene matching checks input node ID, pipeline version, skin layer/radius, outer-body mode, speed, higher-order flag, compatible serialized priorities and required Body/removed segments. Safe stages are `hollow_complete`, `internal_complete`, `fat_complete`. Mapping changes force internal reconstruction; Air profile/island cutoff changes force Air/Fat regeneration. [run_pipeline](../../solidbody_pipeline/pipeline.py#L83).

Not every configuration value is included in resume identity. Changing HU threshold, posterior depth, Gaussian sigma or Air threshold does not universally force scene recomputation. A future normalized configuration hash must include algorithm/model versions and all effective settings before scene reuse. CLI cache identity is separate: CT voxel/geometry hash, installed versions and inference settings. A changed nonempty-label acceptance policy can reuse a successful prediction only after re-auditing it. [fingerprint](../../solidbody_pipeline/totalsegmentator.py#L25), [cache check](../../solidbody_pipeline/totalsegmentator.py#L165).

## Future dependency contract — PROPOSED

Use JSON Schema `if/then/else`, `dependentRequired`, `oneOf` and explicit nullability for data validation. Visibility/enabling use a separate declarative condition tree with JSON Pointer references; never Python/JavaScript expressions. Build a dependency DAG, reject cycles/unknown operators, and recompute dependents after edits. UI-hidden does not mean disabled or null: each field must say whether inactive values are omitted, reset or retained locally. Server validation remains authoritative. [JSON Schema conditional validation](https://json-schema.org/understanding-json-schema/reference/conditionals).
