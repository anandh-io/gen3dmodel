# Editable field-to-runtime mapping

All names below are flat members of `configuration`. The source of defaults is `solidbody_pipeline/config.py` except the first four, which come from `run_pipeline`'s actual argument defaults. Current complete values: [defaults.json](defaults.json). Typed schema and UI metadata: [configuration-metadata.json](configuration-metadata.json).

Application point: [api/artifacts.py](../../api/artifacts.py) `build_configured_script` loads original config source and appends validated constant overrides plus configuration identity. This executes before the remaining modules. The first four fields instead become explicit `run_pipeline` arguments. No backend module globals are modified per request.

| Field | Runtime consumer / effect |
|---|---|
| `target` | [pipeline.py](../../solidbody_pipeline/pipeline.py) `run_pipeline` → `slicer_support.get_pipeline_ct` → original/interpolated validation and reference selection |
| `speed` | `run_pipeline`: total normal/fast/faster and optional body normal/fast; specialists remain normal |
| `outer_body` | `run_pipeline`: manual `create_manual_outer_body` versus `create_totalsegmentator_outer_body` |
| `higher_order_resampling` | `run_pipeline` → total/specialist CLI and optional AI body widget higher-order option |
| `HU_MIN` | `run_pipeline` → [body.py](../../solidbody_pipeline/body.py) `create_manual_outer_body`, CT > threshold |
| `POSTERIOR_CUT_DEPTH_MM` | `run_pipeline` → manual `posterior_cut_body`; cut-plane diagnostics |
| `OPENING_MM` | `run_pipeline` → Segment Editor opening `KernelSizeMm` |
| `CLOSING_MM` | `run_pipeline` → Segment Editor closing `KernelSizeMm` |
| `GAUSSIAN_SIGMA_MM` | `run_pipeline` → Segment Editor Gaussian `GaussianStandardDeviationMm` |
| `SKIN_LAYER_VOXELS` | `run_pipeline` → `create_fixed_voxel_skin_shell`; skin metadata/resume |
| `SKIN_OPENING_CLOSE_RADIUS_MM` | `run_pipeline` → `build_external_body_envelope`; envelope metadata/resume |
| `BONE_TOTALSEG_DEVICE` | [bone.py](../../solidbody_pipeline/bone.py) `create_bone_from_totalsegmentator`: specialist CPU/GPU choice |
| `BONE_SMOOTHING_KERNEL_MM` | `create_bone_from_totalsegmentator`: positive enables spacing-aware median filter |
| `BONE_POSTERIOR_CUT_RAS_Y_MM` | `create_bone_from_totalsegmentator`: optional RAS Y trimming; null disables |
| `AIR_PADDING_MM` | `run_pipeline` → [air_fat.py](../../solidbody_pipeline/air_fat.py) `create_air_mask`: clearance erosion |
| `AIR_LENGTH_FROM_TOP_MM` | `run_pipeline` → `create_air_mask`: inferior extent from superior body |
| `AIR_MAX_HU` | `run_pipeline` → `create_air_mask`: low-HU candidate threshold |
| `AIR_OPENING_CLOSE_MM` | `run_pipeline` → `create_air_mask`: physical closure radius |
| `AIR_MIN_ISLAND_VOXELS` | `run_pipeline` → [partition.py](../../solidbody_pipeline/partition.py) `partition_voxels` → `remove_small_air_islands`; final Air ownership only |
| `TS_CPU_ONLY` | `run_pipeline` → `run_total_task` → [totalsegmentator.py](../../solidbody_pipeline/totalsegmentator.py) `_run_cli_task` total CPU/GPU device flag |
| `SEGMENTATION_NAME` | `run_pipeline`: unique output segmentation name prefix, including empty prefix if supplied |
| `VOXEL_CLASS_PRIORITY` | `run_pipeline` → `partition_voxels`: ordered exclusive voxel ownership; complete class set, Body first, Fat last |

Conditional controls can be accepted without affecting an inactive branch: manual thresholds apply only for manual body, and Bone cutting applies only when its plane is non-null. This is declared behavior, not an ignored implementation mapping.

Every POST effective configuration is canonically JSON-serialized with sorted keys and hashed. Injected internal `CONFIGURATION_IDENTITY` is imported by `pipeline.py` and `totalsegmentator.py`. Pipeline matching requires the same identity and new segmentations store it as `SolidBody.ConfigurationIdentity`. CLI audit/cache settings include the identity before cache selection. Thus changing any editable POST value prevents incompatible scene resume and cached prediction reuse. Old unconfigured local/GET behavior uses `None` and does not match configured POST segmentations.

`HOLLOW_THICKNESS_MM`, `TS_QUALITY`, internal mapping/profile versions and segment/class identity constants are not exposed. Additional settings require deliberate registry definitions and verified runtime mappings, not arbitrary remote assignments.
