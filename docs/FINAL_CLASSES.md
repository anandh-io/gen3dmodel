# HAN3D final classes

New patient segmentations use this fixed training schema:

| ID | Class | Sources |
|---:|---|---|
| 0 | Background | Unlabeled / hidden voxels |
| 1 | Air | CT cavity Air and trachea |
| 2 | BodyShell | Preserved outer shell |
| 3 | Bone | Bone and craniofacial bone predictions |
| 4 | Brain | Brain predictions |
| 5 | SpinalCord | Spinal cord prediction |
| 6 | Eye_L | Left eye and left optic nerve |
| 7 | Eye_R | Right eye and right optic nerve |
| 8 | Lung | All lung predictions |
| 9 | Thyroid | Thyroid gland |
| 10 | OtherOrgans | Remaining organs, including heart, liver and nerves |
| 11 | OtherTissue | Residual/fat fill |
| 12 | Parotid_L | Left parotid |
| 13 | Parotid_R | Right parotid |
| 14 | JugularVein_L | Left internal jugular vein |
| 15 | JugularVein_R | Right internal jugular vein |

`Support` remains a reference-only scene segment and is excluded from training
labels. `GTV` remains an optional RTSTRUCT auxiliary segment when selected, but
is not part of the fixed HAN3D training IDs. Existing patient scenes and old
dataset mappings are not renamed automatically; use this schema for the next
patient and a new compatible dataset mapping.

Processing order remains BodyShell → optional GTV → Bone/specialist classes →
tissues → Air → OtherTissue. Voxel ownership gives specialist classes
priority over OtherOrgans and OtherTissue, while preserving the body shell and
manual corrections.
