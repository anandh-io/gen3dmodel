# Complete configuration inventory

VERIFIED SOURCE snapshot `ae2955326f8a9bb514dfc545f060a91026a004b4`, 4 November 2026, Asia/Calcutta. Paths are relative to workspace `D:\KS_ANANDH\HN_PROJECT\3D_Slicer\3D_Slicer_Scripts`. Only proposed future fields are designs; none is accepted by the current API unless listed as public below.

Counts: **4 distinct public query keys**, **29 config.py declarations**, **41 other module-level declarations**, **37 function-default declarations**. Aliases, parser internals, state and protocol keys are counted separately, not misrepresented as independent GUI settings. Credentials are omitted.

For every non-public declaration below: current source = Python source constant/default, required = No (source supplies default), maximum = UNDECLARED, step = UNDECLARED. Minimum/allowed values are UNDECLARED except explicitly stated in the validation column. No slider range should be invented from a default. Internal constants should not all become controls.

## Public parameters

| Key | Type | Default | Allowed values / bounds | Required / step | Source | Proposed field |
|---|---|---|---|---|---|---|
| `outer_body` | integer | `0` | `{"minimum": 0, "maximum": 1}` | No / UNDECLARED | api/index.py:157 | configuration.outer_body |
| `target` | string | `"original"` | `["original", "2.5", "1", "0.5"]` | No / UNDECLARED | api/index.py:163 | configuration.target |
| `speed` | string | `"normal"` | `["normal", "fast", "fastest"]` | No / UNDECLARED | api/index.py:167 | configuration.speed |
| `higher_order_resampling` | boolean | `false` | `{"minimum": null, "maximum": null}` | No / UNDECLARED | api/index.py:171 | configuration.higher_order_resampling |

Target is shared by both endpoints. See 04 for each declaration -> parsing -> generation -> runtime/output dependency. `outer_body` is integer 0/1, not boolean. `target=2.5` means original grid, not isotropic 2.5 mm.

## Source configuration (complete)

| Key | Type / default | Stage and existing validation | Public today | Proposed future field / disposition | Declaration and every direct source usage |
|---|---|---|---|---|---|
| `HU_MIN` | integer; `-240` | manual body: CT > threshold; no explicit numeric bounds | No | processing.manual_body.hu_min | solidbody_pipeline/config.py:4; solidbody_pipeline/pipeline.py:257 |
| `POSTERIOR_CUT_DEPTH_MM` | number; `145.0` | manual body: minimum candidate RAS Y + depth; empty result fails; no explicit bounds | No | processing.manual_body.posterior_cut_depth_mm | solidbody_pipeline/config.py:5; solidbody_pipeline/pipeline.py:257; solidbody_pipeline/pipeline.py:406 |
| `OPENING_MM` | number; `3.0` | body smoothing: Segment Editor KernelSizeMm; validation delegated | No | processing.body_cleanup.opening_mm | solidbody_pipeline/config.py:6; solidbody_pipeline/pipeline.py:307; solidbody_pipeline/pipeline.py:408 |
| `CLOSING_MM` | number; `5.0` | body smoothing: Segment Editor KernelSizeMm; validation delegated | No | processing.body_cleanup.closing_mm | solidbody_pipeline/config.py:7; solidbody_pipeline/pipeline.py:311; solidbody_pipeline/pipeline.py:408 |
| `GAUSSIAN_SIGMA_MM` | number; `3.0` | body smoothing: GaussianStandardDeviationMm; validation delegated | No | processing.body_cleanup.gaussian_sigma_mm | solidbody_pipeline/config.py:8; solidbody_pipeline/pipeline.py:315; solidbody_pipeline/pipeline.py:408 |
| `HOLLOW_THICKNESS_MM` | number; `3.0` | legacy: UNUSED by current pipeline | No | Keep internal / legacy | solidbody_pipeline/config.py:9; No usage found |
| `SKIN_LAYER_VOXELS` | integer; `1` | skin: positive integer; bool rejected | No | processing.skin.layers_voxels | solidbody_pipeline/config.py:10; solidbody_pipeline/pipeline.py:335; solidbody_pipeline/pipeline.py:411; solidbody_pipeline/pipeline.py:327; solidbody_pipeline/pipeline.py:332; solidbody_pipeline/pipeline.py:408; solidbody_pipeline/pipeline.py:90 |
| `SKIN_OPENING_CLOSE_RADIUS_MM` | number; `10.0` | envelope: finite >=0; positive finite 3-axis spacing | No | processing.skin.opening_close_radius_mm | solidbody_pipeline/config.py:11; solidbody_pipeline/pipeline.py:323; solidbody_pipeline/pipeline.py:333; solidbody_pipeline/pipeline.py:91 |
| `BONE_TOTALSEG_DEVICE` | string; `"gpu"` | specialists: only equality to 'cpu' tested; other values choose GPU; no enum validation | No | processing.specialists.device | solidbody_pipeline/config.py:12; solidbody_pipeline/bone.py:134 |
| `BONE_SMOOTHING_KERNEL_MM` | number; `0.0` | Bone: >0 enables median; no declared bounds | No | processing.bone.smoothing_kernel_mm | solidbody_pipeline/config.py:13; solidbody_pipeline/bone.py:273; solidbody_pipeline/bone.py:278 |
| `BONE_POSTERIOR_CUT_RAS_Y_MM` | null-or-number; `null` | Bone: None disables; otherwise RAS Y comparison | No | processing.bone.posterior_cut_ras_y_mm | solidbody_pipeline/config.py:14; solidbody_pipeline/bone.py:257; solidbody_pipeline/bone.py:270 |
| `AIR_PADDING_MM` | number; `2.5` | Air: clamped to >=0 | No | processing.air.padding_mm | solidbody_pipeline/config.py:15; solidbody_pipeline/pipeline.py:595; solidbody_pipeline/pipeline.py:620 |
| `AIR_LENGTH_FROM_TOP_MM` | number; `300.0` | Air: superior body RAS Z minus length; no explicit bounds | No | processing.air.length_from_top_mm | solidbody_pipeline/config.py:16; solidbody_pipeline/pipeline.py:597; solidbody_pipeline/pipeline.py:621 |
| `AIR_MAX_HU` | number; `-150.0` | Air: CT <= threshold; no explicit bounds | No | processing.air.max_hu | solidbody_pipeline/config.py:17; solidbody_pipeline/pipeline.py:594; solidbody_pipeline/pipeline.py:620 |
| `AIR_OPENING_CLOSE_MM` | number; `15.0` | Air: clamped >=0; used as RADIUS despite name | No | processing.air.opening_close_radius_mm | solidbody_pipeline/config.py:18; solidbody_pipeline/pipeline.py:596; solidbody_pipeline/pipeline.py:620 |
| `AIR_MIN_ISLAND_VOXELS` | integer; `1000` | final Air: nonnegative integer; 0/1 retain all; remove strictly smaller components; six-connectivity | No | processing.air.minimum_island_voxels | solidbody_pipeline/config.py:19; solidbody_pipeline/pipeline.py:462; solidbody_pipeline/pipeline.py:473; solidbody_pipeline/pipeline.py:471; solidbody_pipeline/pipeline.py:708 |
| `AIR_PROFILE_VERSION` | string; `"internal-cavity-v9-minimum-air-island"` | resume: internal exact string equality | No | Keep internal / legacy | solidbody_pipeline/config.py:20; solidbody_pipeline/pipeline.py:647; solidbody_pipeline/pipeline.py:707 |
| `TS_QUALITY` | string; `"normal"` | legacy: UNUSED by current pipeline; public speed controls quality | No | Keep internal / legacy | solidbody_pipeline/config.py:21; No usage found |
| `TS_CPU_ONLY` | boolean; `false` | total inference: truthiness controls only total CLI, not body or specialists | No | processing.total.cpu_only | solidbody_pipeline/config.py:22; solidbody_pipeline/pipeline.py:483 |
| `TS_GROUP_NAMES` | array; `["Brain", "Spinal cord", "Lungs", "Thyroid gland", "Deep back muscle", "Liver", "Heart", "Air", "OtherOrg"]` | total grouping: coupled to group_total_label and partition class names | No | Keep internal / legacy | solidbody_pipeline/config.py:23; solidbody_pipeline/pipeline.py:501 |
| `SEGMENTATION_NAME` | string; `"SolidBody"` | output: GenerateUniqueName prefix | No | outputs.segmentation_name_prefix | solidbody_pipeline/config.py:29; Check_Unused_Voxels.py:42; solidbody_pipeline/pipeline.py:261 |
| `BODY_NAME` | string; `"Body"` | identity: coupled to literal Body in partition | No | Keep internal / legacy | solidbody_pipeline/config.py:30; solidbody_pipeline/pipeline.py:203; solidbody_pipeline/pipeline.py:288; solidbody_pipeline/pipeline.py:288; solidbody_pipeline/pipeline.py:367; solidbody_pipeline/pipeline.py:96 |
| `REMOVED_NAME` | string; `"RemovedBed_support"` | diagnostics: excluded from final solid domain | No | Keep internal / legacy | solidbody_pipeline/config.py:31; solidbody_pipeline/pipeline.py:208; solidbody_pipeline/pipeline.py:289; solidbody_pipeline/pipeline.py:289; solidbody_pipeline/pipeline.py:368; solidbody_pipeline/pipeline.py:97; solidbody_pipeline/pipeline.py:461 |
| `INTERNAL_LABEL_NAMES` | array; `["Brain", "Spinal cord", "Lungs", "Thyroid gland", "Deep back muscle", "Liver", "Heart", "OtherOrg", "Bone", "Eyes", "Parotid", "Internal jugular vein"]` | resume: name presence checks; not accuracy validation | No | Keep internal / legacy | solidbody_pipeline/config.py:32; solidbody_pipeline/pipeline.py:663; solidbody_pipeline/pipeline.py:682; solidbody_pipeline/pipeline.py:700 |
| `VOXEL_CLASS_PRIORITY` | array; `["Body", "Bone", "Eyes", "Brain", "Spinal cord", "Internal jugular vein", "Parotid", "Thyroid gland", "Heart", "Lungs", "Liver", "Deep back muscle", "Air", "OtherOrg", "Fat"]` | ownership: unique; Body first; Fat last; unknown classes fail | No | processing.voxel_priority | solidbody_pipeline/config.py:36; solidbody_pipeline/pipeline.py:460; solidbody_pipeline/pipeline.py:465; solidbody_pipeline/pipeline.py:95 |
| `FAT_LABEL_NAME` | string; `"Fat"` | residual fill: also literal Fat in creation; not HU-defined adipose | No | Keep internal / legacy | solidbody_pipeline/config.py:41; solidbody_pipeline/pipeline.py:701; solidbody_pipeline/pipeline.py:682; solidbody_pipeline/pipeline.py:575 |
| `AIR_LABEL_NAME` | string; `"Air"` | identity: also literal Air in algorithms | No | Keep internal / legacy | solidbody_pipeline/config.py:42; solidbody_pipeline/pipeline.py:702; solidbody_pipeline/pipeline.py:469; solidbody_pipeline/pipeline.py:560; solidbody_pipeline/pipeline.py:612; solidbody_pipeline/pipeline.py:612; solidbody_pipeline/pipeline.py:682; solidbody_pipeline/pipeline.py:575 |
| `EYE_SOURCE_LABELS` | array; `["eye_left", "eye_right", "optic_nerve_left", "optic_nerve_right"]` | specialists: import and require eyes and optic nerves | No | Keep internal / legacy | solidbody_pipeline/config.py:43; solidbody_pipeline/bone.py:39 |
| `INTERNAL_MAPPING_VERSION` | string; `"eyes-with-optic-nerves-v2"` | resume: internal exact string equality | No | Keep internal / legacy | solidbody_pipeline/config.py:44; solidbody_pipeline/pipeline.py:664; solidbody_pipeline/pipeline.py:540 |

## Other module-level declarations (complete)

Aliases, provenance/layout keys, module order, parser expressions, memory policies and mutable cache state belong to implementation metadata unless specifically promoted. `_INPUT_FINGERPRINTS` is runtime state, not a user option. Expressions are not evaluated here.

| Source | Key | Literal / expression |
|---|---|---|
| api/index.py:13 | `PIPELINE_MODULES` | `["config", "slicer_support", "progress", "air_fat", "partition", "totalsegmentator", "body", "bone", "pipeline"]` |
| api/index.py:24 | `CT_ENHANCEMENT_TARGETS` | `{"original": {"modules": ["slicer_support"], "entry": null}, "2.5": {"modules": ["slicer_support"], "entry": null}, "0.5": {"modules": ["slicer_support", "ct_resampling_0_5mm"], "entry": "CT_Interpolated_0_5mm.py"}, "1": {"modules": ["slicer_support", "ct_resampling"], "entry": "CT_Interpolated_1mm.py"}}` |
| Check_Unused_Voxels.py:12 | `SEGMENTATION_NAME` | `null` |
| Check_Unused_Voxels.py:13 | `SHOW_PROBLEM_OVERLAY` | `true` |
| Check_Unused_Voxels.py:14 | `SKIN_THICKNESS_MM` | `3.0` |
| Check_Unused_Voxels.py:15 | `EXCLUDED_SEGMENTS` | `["Overlapping voxels", "RemovedBed_support", "Unused voxels"]` |
| SolidBody.py:13 | `OUTER_BODY_MODE` | `0` |
| SolidBody.py:14 | `TARGET` | `"original"` |
| SolidBody.py:15 | `SPEED` | `"normal"` |
| SolidBody.py:16 | `HIGHER_ORDER_RESAMPLING` | `false` |
| solidbody_pipeline/ct_resampling.py:13 | `OUTPUT_VOLUME_NAME` | `"CT_Interpolated_1mm"` |
| solidbody_pipeline/ct_resampling.py:14 | `TARGET_SPACING_XYZ_MM` | `[1.0, 1.0, 1.0]` |
| solidbody_pipeline/ct_resampling.py:15 | `PROVENANCE_VALUE` | `"linear-1mm-v2"` |
| solidbody_pipeline/ct_resampling.py:16 | `LAYOUT_ID` | `{"expression": "slicer.vtkMRMLLayoutNode.SlicerLayoutUserView"}` |
| solidbody_pipeline/ct_resampling.py:17 | `LAYOUT_ATTRIBUTE` | `"CTInterpolation.SideBySideLayout"` |
| solidbody_pipeline/ct_resampling.py:18 | `LAYOUT_XML` | `"<layout type=\"horizontal\">\n  <item>\n    <view class=\"vtkMRMLSliceNode\" singletontag=\"CTInterpolationOriginal\">\n      <property name=\"orientation\" action=\"default\">Axial</property>\n      <property name=\"viewlabel\" action=\"default\">Original CT</property>\n      <property name=\"viewcolor\" action=\"default\">0.6 0.5 0.5</property>\n    </view>\n  </item>\n  <item>\n    <view class=\"vtkMRMLSliceNode\" singletontag=\"CTInterpolationOutput\">\n      <property name=\"orientation\" action=\"default\">Axial</property>\n      <property name=\"viewlabel\" action=\"default\">Interpolated CT</property>\n      <property name=\"viewcolor\" action=\"default\">0.5 0.6 0.5</property>\n    </view>\n  </item>\n</layout>"` |
| solidbody_pipeline/ct_resampling.py:34 | `PROVENANCE_ATTRIBUTE` | `"CTInterpolation.Pipeline"` |
| solidbody_pipeline/ct_resampling.py:35 | `SOURCE_ID_ATTRIBUTE` | `"CTInterpolation.SourceVolumeID"` |
| solidbody_pipeline/ct_resampling_0_5mm.py:18 | `OUTPUT_NAME` | `"CT_Interpolated_0_5mm"` |
| solidbody_pipeline/ct_resampling_0_5mm.py:19 | `TARGET_SPACING_XYZ_MM` | `[0.5, 0.5, 0.5]` |
| solidbody_pipeline/ct_resampling_0_5mm.py:20 | `PROVENANCE_ATTRIBUTE` | `"CTInterpolation.Pipeline"` |
| solidbody_pipeline/ct_resampling_0_5mm.py:21 | `SOURCE_ID_ATTRIBUTE` | `"CTInterpolation.SourceVolumeID"` |
| solidbody_pipeline/ct_resampling_0_5mm.py:22 | `PROVENANCE_VALUE` | `"linear-0.5mm-v1"` |
| solidbody_pipeline/ct_resampling_0_5mm.py:23 | `CHUNK_ROWS` | `16` |
| solidbody_pipeline/ct_resampling_0_5mm.py:24 | `HASH_SLABS` | `8` |
| solidbody_pipeline/ct_resampling_0_5mm.py:25 | `MEMORY_RESERVE_BYTES` | `{"expression": "2 * 1024 ** 3"}` |
| solidbody_pipeline/ct_resampling_0_5mm.py:26 | `LAYOUT_ID` | `{"expression": "slicer.vtkMRMLLayoutNode.SlicerLayoutUserView"}` |
| solidbody_pipeline/ct_resampling_0_5mm.py:27 | `LAYOUT_ATTRIBUTE` | `"CTInterpolation.SideBySideLayout"` |
| solidbody_pipeline/ct_resampling_0_5mm.py:28 | `LAYOUT_XML` | `"<layout type=\"horizontal\">\n  <item>\n    <view class=\"vtkMRMLSliceNode\" singletontag=\"CTInterpolationOriginal\">\n      <property name=\"orientation\" action=\"default\">Axial</property>\n      <property name=\"viewlabel\" action=\"default\">Original CT</property>\n      <property name=\"viewcolor\" action=\"default\">0.6 0.5 0.5</property>\n    </view>\n  </item>\n  <item>\n    <view class=\"vtkMRMLSliceNode\" singletontag=\"CTInterpolationOutput\">\n      <property name=\"orientation\" action=\"default\">Axial</property>\n      <property name=\"viewlabel\" action=\"default\">Interpolated CT</property>\n      <property name=\"viewcolor\" action=\"default\">0.5 0.6 0.5</property>\n    </view>\n  </item>\n</layout>"` |
| solidbody_pipeline/progress.py:6 | `_ANSI` | `{"expression": "re.compile('\\\\x1b\\\\[[0-?]*[ -/]*[@-~]')"}` |
| solidbody_pipeline/progress.py:7 | `_WINDOW` | `{"expression": "re.compile('(\\\\d{1,3})%\\\\\|[^\\\\r\\\\n]*?\\\\\|\\\\s*(\\\\d+)\\\\s*/\\\\s*(\\\\d+)')"}` |
| solidbody_pipeline/progress.py:8 | `_PART` | `{"expression": "re.compile('Predicting part (\\\\d+) of (\\\\d+)', re.IGNORECASE)"}` |
| solidbody_pipeline/slicer_support.py:10 | `CT_INTERPOLATED_VOLUMES` | `{"CT_Interpolated_1mm": {"spacing": [1.0, 1.0, 1.0], "provenance": "linear-1mm-v2"}, "CT_Interpolated_0_5mm": {"spacing": [0.5, 0.5, 0.5], "provenance": "linear-0.5mm-v1"}}` |
| solidbody_pipeline/slicer_support.py:20 | `CT_INTERPOLATION_PROVENANCE` | `"CTInterpolation.Pipeline"` |
| solidbody_pipeline/slicer_support.py:21 | `CT_INTERPOLATION_SOURCE_ID` | `"CTInterpolation.SourceVolumeID"` |
| solidbody_pipeline/slicer_support.py:22 | `CT_VALIDATION_SAMPLE_LIMIT` | `750000` |
| solidbody_pipeline/slicer_support.py:23 | `CT_VALIDATION_SLAB_DEPTH` | `4` |
| solidbody_pipeline/slicer_support.py:24 | `CT_HU_PERCENTILES` | `[1, 5, 25, 50, 75, 95, 99]` |
| solidbody_pipeline/totalsegmentator.py:20 | `_INPUT_FINGERPRINTS` | `{}` |
| solidbody_pipeline/totalsegmentator.py:21 | `_THREADS_RESAMPLE` | `1` |
| solidbody_pipeline/totalsegmentator.py:22 | `_THREADS_SAVING` | `1` |

## Function defaults (complete internal interface register)

Repeated aliases and runtime callback defaults are not new user-facing settings. Null defaults are not an automatic license to send JSON null to any field. The future JSON payload field is NONE for internal arguments, unless a matching proposed field is listed above.

| Source / function | Argument | Default |
|---|---|---|
| api/index.py:44 `build_pipeline_script` | `target` | `"original"` |
| api/index.py:44 `build_pipeline_script` | `speed` | `"normal"` |
| api/index.py:44 `build_pipeline_script` | `higher_order_resampling` | `false` |
| api/index.py:94 `build_ct_enhancement_script` | `target` | `"original"` |
| api/index.py:156 `get_solidbody_code` | `outer_body` | `{"expression": "Query(default=0, ge=0, le=1, description='Outer-body source: 0 uses the manual HU threshold; 1 uses TotalSegmentator.')"}` |
| api/index.py:156 `get_solidbody_code` | `target` | `{"expression": "Query(default='original', description='Segmentation reference: original/2.5 preserves the acquired CT grid; 1 or 0.5 selects the corresponding interpolated CT. Does not change model inference spacing.')"}` |
| api/index.py:156 `get_solidbody_code` | `speed` | `{"expression": "Query(default='normal', description='Total task: normal=1.5mm, fast=3mm, fastest=6mm. Head/neck specialist models remain normal; optional body uses fast for fast/fastest. Coarser models may lose anatomical detail.')"}` |
| api/index.py:156 `get_solidbody_code` | `higher_order_resampling` | `{"expression": "Query(default=False, description='TotalSegmentator Higher-order resampling checkbox: smoother segmentation reconstruction with more runtime and memory. Does not change the model target spacing.')"}` |
| api/index.py:156 `get_solidbody_code` | `credentials` | `{"expression": "Depends(bearer_scheme)"}` |
| api/index.py:189 `get_ct_enhancement_code` | `target` | `{"expression": "Query(default='original', description='Default original/2.5 preserves the acquired CT without interpolation. Request 1 or 0.5 explicitly for isotropic interpolation.')"}` |
| api/index.py:189 `get_ct_enhancement_code` | `credentials` | `{"expression": "Depends(bearer_scheme)"}` |
| Check_Unused_Voxels.py:42 `check_unused_voxels` | `segmentation_name` | `{"expression": "SEGMENTATION_NAME"}` |
| Check_Unused_Voxels.py:42 `check_unused_voxels` | `show_overlay` | `{"expression": "SHOW_PROBLEM_OVERLAY"}` |
| solidbody_pipeline/body.py:9 `build_external_body_envelope` | `update` | `null` |
| solidbody_pipeline/body.py:46 `create_fixed_voxel_skin_shell` | `layers` | `1` |
| solidbody_pipeline/body.py:105 `create_totalsegmentator_outer_body` | `higher_order_resampling` | `false` |
| solidbody_pipeline/bone.py:18 `create_bone_from_totalsegmentator` | `higher_order_resampling` | `false` |
| solidbody_pipeline/ct_resampling_0_5mm.py:693 `run_ct_interpolation` | `output_name` | `{"expression": "OUTPUT_NAME"}` |
| solidbody_pipeline/ct_resampling_0_5mm.py:693 `run_ct_interpolation` | `target_spacing_xyz_mm` | `{"expression": "TARGET_SPACING_XYZ_MM"}` |
| solidbody_pipeline/partition.py:7 `partition_voxels` | `fill_gaps` | `true` |
| solidbody_pipeline/partition.py:7 `partition_voxels` | `diagnostic_name` | `"RemovedBed_support"` |
| solidbody_pipeline/partition.py:7 `partition_voxels` | `update` | `null` |
| solidbody_pipeline/partition.py:7 `partition_voxels` | `air_minimum_size_voxels` | `0` |
| solidbody_pipeline/pipeline.py:63 `run_pipeline` | `outer_body` | `0` |
| solidbody_pipeline/pipeline.py:63 `run_pipeline` | `target` | `"original"` |
| solidbody_pipeline/pipeline.py:63 `run_pipeline` | `speed` | `"normal"` |
| solidbody_pipeline/pipeline.py:63 `run_pipeline` | `higher_order_resampling` | `false` |
| solidbody_pipeline/pipeline.py:141 `updateProgress` | `message` | `null` |
| solidbody_pipeline/pipeline.py:141 `updateProgress` | `stage` | `null` |
| solidbody_pipeline/pipeline.py:141 `updateProgress` | `title` | `null` |
| solidbody_pipeline/pipeline.py:421 `_add_final_segment` | `visible` | `true` |
| solidbody_pipeline/slicer_support.py:70 `get_pipeline_ct` | `target` | `"original"` |
| solidbody_pipeline/slicer_support.py:293 `synchronize_output_ct_display` | `lock_window_level` | `false` |
| solidbody_pipeline/totalsegmentator.py:210 `_run_cli_task` | `required_nonzero_labels` | `[]` |
| solidbody_pipeline/totalsegmentator.py:210 `_run_cli_task` | `higher_order_resampling` | `false` |
| solidbody_pipeline/totalsegmentator.py:523 `run_total_task` | `higher_order_resampling` | `false` |
| solidbody_pipeline/totalsegmentator.py:523 `run_total_task` | `required_nonzero_labels` | `null` |

## Algorithm and inherited policy register

| Choice | Current value / source | Proposed disposition |
|---|---|---|
| Body effects | Opening -> Closing -> Gaussian; pipeline.run_pipeline | Version algorithm; expose reviewed sizes |
| Envelope | Sagittal, coronal, axial physical-radius closing; preserve original by union; padding; body.build_external_body_envelope | Versioned algorithm |
| Skin | 26-neighbor outward fixed-voxel dilation; fill axial/3D holes; body.create_fixed_voxel_skin_shell | Layers is candidate advanced control |
| Air | 6-connected components; strictly smaller than cutoff removed after priority; air_fat.remove_small_air_islands / partition_voxels | Threshold candidate; connectivity internal |
| Task list | total, craniofacial_structures, headneck_bones_vessels, head_glands_cavities; optional body; pipeline/bone | Internal orchestration |
| Speed mapping | normal/fast/fastest -> total normal/fast/faster; body normal/fast/fast; specialists normal | Public metadata must explain task-specific effects |
| Required labels | skull/teeth, jugulars, eyes/optic nerves/parotids; optional neck bones may be empty; bone.py | Nonempty policy, not GUI selector |
| Import subsets | subset_labels controls import; no CLI --roi_subset is sent | Do not claim ROI inference |
| CLI recorded defaults | body_seg=False; force_split=False; remove_small_blobs=False; absent flags inherit installed defaults; totalsegmentator._run_cli_task | Make effective values explicit in future |
| CT interpolation | linear order=1; mode=nearest boundary extension; prefilter=False; Float32; ct_resampling helpers | Versioned intensity policy |
| Grid calculation | ceil(N*spacing/target - 1e-10), min 1; half-width origin adjustment preserves lower voxel-support bound | Internal geometry policy |
| Numeric integrity | input spacing atol1e-4; orientation1e-5; output matrix1e-5 / spacing1e-6 in 0.5 path | Internal safeguards |
| HU admission | min >=-4096, max <=100000, min <-200, max >100, range >=500, finite; slicer_support validators | Report rejection; not arbitrary sliders |
| Interpolated validation | Float32, source/provenance, source coverage, percentile delta <=250 HU; sample MAE <=150 HU, max <=500 HU | Internal integrity checks |
| 1 mm range tolerance | max(0.01, source range*1e-6); run_ct_interpolation | Internal |
| Cache | fingerprint/audit slabs 8 slices; task_audit.json; temp root and attempt directory patterns; totalsegmentator helpers | Internal IO policy |
| Polling | sleep0.2 s; refresh >=1s; 65536-byte reads; failure tail6000 chars | Replace parsing with future local event callbacks |
| Display | 0.30 opacity; hardcoded colors; nine milestones; 650x270 modal progress; 1s timer | Local GUI presentation; optional backend UI defaults |
| Optional body inherited UI | CPU, robust crop, small blobs, body crop, standard naming, sequence behavior; body.py calls installed widget.onApplyButton | Effective values UNKNOWN until runtime; must resolve explicitly in future |
| External models | spacing, patches, normalization, class map, downloads/licenses, GPU fallback derive from installed packages/weights | Runtime capabilities, not inferred from target spacing |
| Local scene data | RAS posterior minimum/superior maximum, reference affine, cache hash and MRML attributes | Derived, not remote scalar controls |

Optional body inheritance is supported by installed `TotalSegmentator.py:onApplyButton` (around lines 307-369) and `processVolume` (around 1226-1260), outside this repository at `C:/Users/Admin/AppData/Local/slicer.org/3D Slicer 5.12.4/slicer.org/Extensions-34645/TotalSegmentator/lib/Slicer-5.12/qt-scripted-modules/TotalSegmentator.py`. Its revision is not a backend guarantee.

Keep credentials/signing keys, Python source/templates, class identity invariants, provenance keys, source hashes, schema/algorithm versions, module order, parser regexes and validation tolerances out of editable forms. Numeric/enum bounds proposed by the future schema are new contract decisions unless the table above verifies current enforcement.

## Remaining literal policy ledger

This source index covers nested constants and literal call options. It is not a count of additional GUI settings. Non-configurable runtime counters and numeric indices are explicitly implementation details.

| Source | Assignment or call option | Value |
|---|---|---|
| Check_Unused_Voxels.py:21 | `per_class` | `{}` |
| Check_Unused_Voxels.py:72 | `base64.b64decode(validate=...)` | `true` |
| Check_Unused_Voxels.py:106 | `ndi.binary_dilation(border_value=...)` | `0` |
| Check_Unused_Voxels.py:87 | `base64.b64decode(validate=...)` | `true` |
| CT_Interpolated_0_5mm.py:14 | `run_ct_interpolation(output_name=...)` | `"CT_Interpolated_0_5mm"` |
| CT_Interpolated_0_5mm.py:14 | `run_ct_interpolation(target_spacing_xyz_mm=...)` | `[0.5, 0.5, 0.5]` |
| solidbody_pipeline/air_fat.py:62 | `np.stack(axis=...)` | `0` |
| solidbody_pipeline/air_fat.py:72 | `ct.astype(copy=...)` | `false` |
| solidbody_pipeline/body.py:149 | `trunk_ids` | `[]` |
| solidbody_pipeline/body.py:150 | `extremity_ids` | `[]` |
| solidbody_pipeline/body.py:151 | `whole_body_ids` | `[]` |
| solidbody_pipeline/body.py:152 | `available_names` | `[]` |
| solidbody_pipeline/body.py:68 | `ndi.binary_dilation(border_value=...)` | `0` |
| solidbody_pipeline/body.py:84 | `base64.b64decode(validate=...)` | `true` |
| solidbody_pipeline/body.py:73 | `np.packbits(axis=...)` | `null` |
| solidbody_pipeline/bone.py:30 | `exact_bone_names` | `["hyoid", "mandible", "sacrum", "skull", "sternum", "teeth_lower", "teeth_upper"]` |
| solidbody_pipeline/bone.py:34 | `bone_name_prefixes` | `["vertebrae_", "vertebra_", "rib_", "clavicula_", "clavicle_", "scapula_", "humerus_", "zygomatic_arch_", "styloid_process_"]` |
| solidbody_pipeline/bone.py:38 | `craniofacial_only` | `["skull", "teeth_lower", "teeth_upper"]` |
| solidbody_pipeline/bone.py:48 | `jugular_label_names` | `["internal_jugular_vein_left", "internal_jugular_vein_right"]` |
| solidbody_pipeline/bone.py:60 | `labels_used` | `[]` |
| solidbody_pipeline/bone.py:93 | `craniofacial_found` | `[]` |
| solidbody_pipeline/bone.py:94 | `eye_labels_found` | `[]` |
| solidbody_pipeline/bone.py:95 | `parotid_labels_found` | `[]` |
| solidbody_pipeline/bone.py:96 | `jugular_labels_found` | `[]` |
| solidbody_pipeline/bone.py:97 | `task_names` | `["craniofacial_structures", "headneck_bones_vessels", "head_glands_cavities"]` |
| solidbody_pipeline/bone.py:275 | `kernel_size` | `[]` |
| solidbody_pipeline/bone.py:294 | `add_final_segment(visible=...)` | `true` |
| solidbody_pipeline/bone.py:223 | `task_segmentation` | `null` |
| solidbody_pipeline/bone.py:283 | `ndi.median_filter(mode=...)` | `"nearest"` |
| solidbody_pipeline/ct_resampling.py:77 | `entries` | `[]` |
| solidbody_pipeline/ct_resampling.py:97 | `reference_geometry` | `null` |
| solidbody_pipeline/ct_resampling.py:206 | `output_dimensions` | `[]` |
| solidbody_pipeline/ct_resampling.py:352 | `source_corners` | `[]` |
| solidbody_pipeline/ct_resampling.py:388 | `total` | `0.0` |
| solidbody_pipeline/ct_resampling.py:389 | `voxel_count` | `0` |
| solidbody_pipeline/ct_resampling.py:193 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling.py:239 | `np.meshgrid(indexing=...)` | `"xy"` |
| solidbody_pipeline/ct_resampling.py:311 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling.py:312 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling.py:402 | `synchronize_output_ct_display(lock_window_level=...)` | `true` |
| solidbody_pipeline/ct_resampling.py:439 | `ndimage.map_coordinates(order=...)` | `1` |
| solidbody_pipeline/ct_resampling.py:439 | `ndimage.map_coordinates(mode=...)` | `"nearest"` |
| solidbody_pipeline/ct_resampling.py:439 | `ndimage.map_coordinates(prefilter=...)` | `false` |
| solidbody_pipeline/ct_resampling.py:447 | `ndimage.map_coordinates(order=...)` | `1` |
| solidbody_pipeline/ct_resampling.py:447 | `ndimage.map_coordinates(mode=...)` | `"nearest"` |
| solidbody_pipeline/ct_resampling.py:447 | `ndimage.map_coordinates(prefilter=...)` | `false` |
| solidbody_pipeline/ct_resampling.py:683 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling.py:287 | `ndimage.map_coordinates(order=...)` | `1` |
| solidbody_pipeline/ct_resampling.py:287 | `ndimage.map_coordinates(mode=...)` | `"nearest"` |
| solidbody_pipeline/ct_resampling.py:287 | `ndimage.map_coordinates(prefilter=...)` | `false` |
| solidbody_pipeline/ct_resampling.py:319 | `np.allclose(atol=...)` | `1e-06` |
| solidbody_pipeline/ct_resampling.py:321 | `np.allclose(atol=...)` | `1e-06` |
| solidbody_pipeline/ct_resampling.py:327 | `np.allclose(atol=...)` | `1e-05` |
| solidbody_pipeline/ct_resampling.py:380 | `corners.min(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling.py:380 | `corners.max(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling.py:433 | `np.allclose(atol=...)` | `1e-05` |
| solidbody_pipeline/ct_resampling.py:659 | `np.allclose(atol=...)` | `1e-05` |
| solidbody_pipeline/ct_resampling.py:198 | `np.allclose(atol=...)` | `1e-05` |
| solidbody_pipeline/ct_resampling.py:313 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling.py:316 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling.py:567 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling_0_5mm.py:91 | `segments` | `[]` |
| solidbody_pipeline/ct_resampling_0_5mm.py:117 | `reference_geometry` | `""` |
| solidbody_pipeline/ct_resampling_0_5mm.py:120 | `reference_role` | `null` |
| solidbody_pipeline/ct_resampling_0_5mm.py:288 | `corners` | `[]` |
| solidbody_pipeline/ct_resampling_0_5mm.py:476 | `suffix` | `1` |
| solidbody_pipeline/ct_resampling_0_5mm.py:666 | `overlay_visible` | `false` |
| solidbody_pipeline/ct_resampling_0_5mm.py:299 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling_0_5mm.py:342 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling_0_5mm.py:343 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling_0_5mm.py:395 | `np.meshgrid(indexing=...)` | `"ij"` |
| solidbody_pipeline/ct_resampling_0_5mm.py:161 | `recovered_sources` | `{}` |
| solidbody_pipeline/ct_resampling_0_5mm.py:295 | `corners.min(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling_0_5mm.py:295 | `corners.max(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling_0_5mm.py:303 | `np.allclose(atol=...)` | `1e-05` |
| solidbody_pipeline/ct_resampling_0_5mm.py:346 | `np.allclose(atol=...)` | `1e-06` |
| solidbody_pipeline/ct_resampling_0_5mm.py:348 | `np.allclose(atol=...)` | `1e-06` |
| solidbody_pipeline/ct_resampling_0_5mm.py:353 | `np.allclose(atol=...)` | `1e-05` |
| solidbody_pipeline/ct_resampling_0_5mm.py:385 | `np.allclose(atol=...)` | `1e-05` |
| solidbody_pipeline/ct_resampling_0_5mm.py:702 | `np.allclose(atol=...)` | `1e-08` |
| solidbody_pipeline/ct_resampling_0_5mm.py:823 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/ct_resampling_0_5mm.py:608 | `ndimage.map_coordinates(order=...)` | `1` |
| solidbody_pipeline/ct_resampling_0_5mm.py:608 | `ndimage.map_coordinates(mode=...)` | `"nearest"` |
| solidbody_pipeline/ct_resampling_0_5mm.py:608 | `ndimage.map_coordinates(prefilter=...)` | `false` |
| solidbody_pipeline/ct_resampling_0_5mm.py:826 | `np.allclose(atol=...)` | `1e-06` |
| solidbody_pipeline/ct_resampling_0_5mm.py:828 | `np.allclose(atol=...)` | `1e-05` |
| solidbody_pipeline/partition.py:29 | `report` | `{"classes": {}, "overlap_voxels": 0, "unassigned_voxels": 0, "outside_voxels": 0}` |
| solidbody_pipeline/partition.py:46 | `removed_islands,removed_air_voxels` | `0` |
| solidbody_pipeline/partition.py:49 | `filled` | `0` |
| solidbody_pipeline/pipeline.py:165 | `task_stages` | `{"total": [3, "General organs and tissues"], "craniofacial_structures": [4, "Skull, jaw and teeth"], "headneck_bones_vessels": [5, "Head/neck bones and vessels"], "head_glands_cavities": [6, "Head glands, eyes and cavities"]}` |
| solidbody_pipeline/pipeline.py:201 | `segmentation_object` | `null` |
| solidbody_pipeline/pipeline.py:219 | `inferred_hollow` | `false` |
| solidbody_pipeline/pipeline.py:439 | `extraction_state` | `{"failed": false, "internal_skipped": false, "fat_skipped": false}` |
| solidbody_pipeline/pipeline.py:444 | `partition_verified` | `false` |
| solidbody_pipeline/pipeline.py:665 | `missing_internal` | `["Eyes (updated mapping includes both optic nerves)"]` |
| solidbody_pipeline/pipeline.py:223 | `updateProgress(stage=...)` | `2` |
| solidbody_pipeline/pipeline.py:223 | `updateProgress(title=...)` | `"Outer body, smoothing and skin shell"` |
| solidbody_pipeline/pipeline.py:244 | `updateProgress(stage=...)` | `2` |
| solidbody_pipeline/pipeline.py:244 | `updateProgress(title=...)` | `"Outer body, smoothing and skin shell"` |
| solidbody_pipeline/pipeline.py:672 | `updateProgress(stage=...)` | `3` |
| solidbody_pipeline/pipeline.py:672 | `updateProgress(title=...)` | `"General organs and tissues"` |
| solidbody_pipeline/pipeline.py:692 | `updateProgress(stage=...)` | `7` |
| solidbody_pipeline/pipeline.py:692 | `updateProgress(title=...)` | `"Internal air cavities"` |
| solidbody_pipeline/pipeline.py:764 | `completion_message` | `"The outer Body and Hollow are complete. The remaining steps were skipped. Processing has stopped; you may now use Slicer. Thank you."` |
| solidbody_pipeline/pipeline.py:428 | `mask.astype(copy=...)` | `false` |
| solidbody_pipeline/pipeline.py:464 | `json.dumps(sort_keys=...)` | `true` |
| solidbody_pipeline/pipeline.py:488 | `colors` | `{"Brain": [0.72, 0.45, 0.82], "Spinal cord": [0.68, 0.48, 0.3], "Lungs": [0.35, 0.67, 0.9], "Thyroid gland": [0.9, 0.32, 0.72], "Deep back muscle": [0.84, 0.72, 0.28], "Liver": [0.7, 0.38, 0.22], "Heart": [0.9, 0.18, 0.2], "Air": [0.2, 0.72, 0.92], "OtherOrg": [0.78, 0.52, 0.34]}` |
| solidbody_pipeline/pipeline.py:539 | `enforce_voxel_ownership(fill_gaps=...)` | `false` |
| solidbody_pipeline/pipeline.py:556 | `updateProgress(stage=...)` | `7` |
| solidbody_pipeline/pipeline.py:556 | `updateProgress(title=...)` | `"Internal air cavities"` |
| solidbody_pipeline/pipeline.py:624 | `updateProgress(stage=...)` | `8` |
| solidbody_pipeline/pipeline.py:624 | `updateProgress(title=...)` | `"Fat filling"` |
| solidbody_pipeline/pipeline.py:639 | `enforce_voxel_ownership(fill_gaps=...)` | `true` |
| solidbody_pipeline/pipeline.py:711 | `updateProgress(stage=...)` | `7` |
| solidbody_pipeline/pipeline.py:711 | `updateProgress(title=...)` | `"Internal air cavities"` |
| solidbody_pipeline/pipeline.py:736 | `enforce_voxel_ownership(fill_gaps=...)` | `true` |
| solidbody_pipeline/pipeline.py:740 | `all_stages_finished` | `false` |
| solidbody_pipeline/pipeline.py:766 | `completion_message` | `"Internal tissues and Bone are complete. Fat filling was skipped. Processing has stopped; you may now use Slicer. Thank you."` |
| solidbody_pipeline/pipeline.py:768 | `completion_message` | `"The full segmentation pipeline is complete: Body, internal tissues, Bone, Air, and Fat. Processing has finished; you may now use Slicer. Thank you."` |
| solidbody_pipeline/pipeline.py:513 | `_add_final_segment(visible=...)` | `true` |
| solidbody_pipeline/slicer_support.py:187 | `total` | `0.0` |
| solidbody_pipeline/slicer_support.py:188 | `total_squared` | `0.0` |
| solidbody_pipeline/slicer_support.py:189 | `finite_count` | `0` |
| solidbody_pipeline/slicer_support.py:190 | `nan_count` | `0` |
| solidbody_pipeline/slicer_support.py:191 | `infinite_count` | `0` |
| solidbody_pipeline/slicer_support.py:194 | `minimum_count` | `0` |
| solidbody_pipeline/slicer_support.py:195 | `maximum_count` | `0` |
| solidbody_pipeline/slicer_support.py:126 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/slicer_support.py:270 | `ndimage.map_coordinates(order=...)` | `1` |
| solidbody_pipeline/slicer_support.py:270 | `ndimage.map_coordinates(mode=...)` | `"nearest"` |
| solidbody_pipeline/slicer_support.py:270 | `ndimage.map_coordinates(prefilter=...)` | `false` |
| solidbody_pipeline/slicer_support.py:282 | `ndimage.map_coordinates(order=...)` | `1` |
| solidbody_pipeline/slicer_support.py:282 | `ndimage.map_coordinates(mode=...)` | `"nearest"` |
| solidbody_pipeline/slicer_support.py:282 | `ndimage.map_coordinates(prefilter=...)` | `false` |
| solidbody_pipeline/slicer_support.py:377 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/slicer_support.py:427 | `np.linalg.norm(axis=...)` | `0` |
| solidbody_pipeline/slicer_support.py:98 | `active` | `null` |
| solidbody_pipeline/slicer_support.py:130 | `np.allclose(atol=...)` | `1e-05` |
| solidbody_pipeline/slicer_support.py:201 | `slab[finite_mask].astype(copy=...)` | `false` |
| solidbody_pipeline/slicer_support.py:385 | `np.allclose(atol=...)` | `0.0001` |
| solidbody_pipeline/slicer_support.py:390 | `np.allclose(atol=...)` | `1e-05` |
| solidbody_pipeline/slicer_support.py:435 | `np.allclose(atol=...)` | `1e-05` |
| solidbody_pipeline/slicer_support.py:461 | `np.allclose(atol=...)` | `0.0001` |
| solidbody_pipeline/totalsegmentator.py:109 | `generated` | `[]` |
| solidbody_pipeline/totalsegmentator.py:110 | `missing` | `[]` |
| solidbody_pipeline/totalsegmentator.py:111 | `zero_voxel` | `[]` |
| solidbody_pipeline/totalsegmentator.py:112 | `invalid` | `[]` |
| solidbody_pipeline/totalsegmentator.py:296 | `input_matches` | `false` |
| solidbody_pipeline/totalsegmentator.py:378 | `process` | `null` |
| solidbody_pipeline/totalsegmentator.py:379 | `exit_code` | `null` |
| solidbody_pipeline/totalsegmentator.py:380 | `task_error` | `null` |
| solidbody_pipeline/totalsegmentator.py:382 | `last_progress_refresh` | `0.0` |
| solidbody_pipeline/totalsegmentator.py:667 | `bone_exact` | `["costalcartilages", "sacrum", "skull", "sternum"]` |
| solidbody_pipeline/totalsegmentator.py:668 | `bone_prefixes` | `["vertebrae", "rib", "hip", "humerus", "scapula", "clavicula", "femur"]` |
| solidbody_pipeline/totalsegmentator.py:257 | `os.makedirs(exist_ok=...)` | `true` |
| solidbody_pipeline/totalsegmentator.py:134 | `voxel_count` | `0` |
| solidbody_pipeline/totalsegmentator.py:160 | `open(encoding=...)` | `"utf-8"` |
| solidbody_pipeline/totalsegmentator.py:161 | `json.dump(indent=...)` | `2` |
| solidbody_pipeline/totalsegmentator.py:161 | `json.dump(sort_keys=...)` | `true` |
| solidbody_pipeline/totalsegmentator.py:269 | `open(encoding=...)` | `"utf-8"` |
| solidbody_pipeline/totalsegmentator.py:386 | `open(encoding=...)` | `"utf-8"` |
| solidbody_pipeline/totalsegmentator.py:132 | `np.allclose(atol=...)` | `0.0001` |
| solidbody_pipeline/totalsegmentator.py:173 | `sorted(reverse=...)` | `true` |
| solidbody_pipeline/totalsegmentator.py:181 | `open(encoding=...)` | `"utf-8"` |
| solidbody_pipeline/totalsegmentator.py:302 | `np.allclose(atol=...)` | `0.0001` |
| solidbody_pipeline/totalsegmentator.py:317 | `np.allclose(atol=...)` | `0.0001` |
| solidbody_pipeline/totalsegmentator.py:396 | `codecs.getincrementaldecoder('utf-8')(errors=...)` | `"replace"` |
| solidbody_pipeline/totalsegmentator.py:416 | `open(encoding=...)` | `"utf-8"` |
| solidbody_pipeline/totalsegmentator.py:416 | `open(errors=...)` | `"replace"` |
| solidbody_pipeline/totalsegmentator.py:418 | `effective_device` | `"cpu"` |
| solidbody_pipeline/totalsegmentator.py:477 | `open(encoding=...)` | `"utf-8"` |
| solidbody_pipeline/totalsegmentator.py:477 | `open(errors=...)` | `"replace"` |
