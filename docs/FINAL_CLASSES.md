# Fixed final classes

Training labels for new datasets use the following fixed names and default IDs:

| ID | Class | Sources |
|---|---|---|
| 0 | background | Unlabeled / hidden voxels |
| 1 | Air | Existing Air stage |
| 2 | Body | Preserved outer skin shell |
| 3 | Bone | Existing Bone predictions |
| 4 | Brain | Brain plus Spinal cord |
| 5 | Eyes | Both eyes and optic nerves |
| 6 | Lungs | All lung labels |
| 7 | Thyroid | Thyroid gland |
| 8 | CS | Internal jugular veins, Liver, Heart and remaining OtherOrg predictions |
| 9 | Other | Existing residual Fat fill |
| 10 | GTV | Optional source RTSTRUCT tumor; class stays in dataset.json even when absent |
| 11 | Parotid | Left and right parotids |

Support is the twelfth scene class: removed bed/support reference only. It has no training class ID, is excluded from label export, hidden by default but viewable in 3D using its visibility eye. Its closed-surface representation and reference labelmap remain intact. Its labelmap remains in the complete scene bundle. Exclude Support when manually exporting models; its 3D reference mesh is intended for inspection only. Dataset label export excludes it regardless of visibility.

Deep back muscle (autochthon) predictions are discarded, rather than merged into CS or Brain. Those voxels can be assigned by remaining classes, including residual Other, so complete body coverage is maintained. Brain/Spinal cord and all CS sources are merged by voxel union. The original RTSTRUCT nodes are unchanged.

Execution remains Body -> selected GTV -> Bone -> selected tissues -> Air -> Other. The API task key `fat` is retained for existing clients; the UI displays Other and writes an Other segment. Shell protection, fixed body clipping and manual inside-body corrections remain active.

This is a new class-schema version. Old scenes/results are not silently renamed or merged, and old exported dataset mappings are rejected. Use a new dataset folder for this class scheme. Existing data and class IDs are preserved. Existing settings files with the old VOXEL_CLASS_PRIORITY require updated defaults for this new schema.

Empty upper/lower teeth masks are allowed with an empty-label warning. Upper/lower teeth files may also be absent; available Bone is retained without them. Any teeth file that is present must remain readable and match CT geometry. Skull remains required/nonempty, and a completely empty combined Bone mask is rejected. This permits toothless cases without dropping valid skull/jaw/other Bone predictions.
