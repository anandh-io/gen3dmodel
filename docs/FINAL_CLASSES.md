# HAN3D segmentation classes

Tissues adds four empty segments for manual contouring in Gen3DMonitor.
Search for Cochlea_L, Cochlea_R, OpticChiasm or CavernousSinus. These segments
start with no voxels. Rerunning Tissues keeps existing manual contours and colors.

New patient segmentations use this label schema:

| ID | Class | Sources |
|---:|---|---|
| — | Body | Preserved outer shell |
| — | Support | Reference-only bed/support mask |
| — | Lung | Lung predictions |
| — | Brain | Brain predictions after exclusive voxel assignment |
| - | Brainstem | Tissues uses the licensed TotalSegmentator task `brain_structures`. Only the brainstem mask is imported. It takes priority over Brain and SpinalCord. |
| — | SpinalCord | Spinal cord prediction |
| — | Skull, Mandible | Separate craniofacial bone labels |
| — | C1–C7 | Separate cervical vertebra labels |
| — | Bone | Remaining bone predictions |
| — | Eye_L, Eye_R | Left and right eyes |
| — | EyeLens_L, EyeLens_R | Separate left and right lens predictions |
| — | OpticNerve_L, OpticNerve_R | Separate left and right optic nerve predictions |
| — | Submandibular_L, Submandibular_R | Left/right submandibular glands |
| — | Parotid_L, Parotid_R | Left/right parotid glands |
| — | Thyroid | Thyroid gland |
| — | InternalJugular_L, InternalJugular_R | Left/right internal jugular veins |
| — | CricoidCartilage | Cricoid cartilage |
| — | ThyroidCartilage | Thyroid cartilage from `headneck_bones_vessels`, separate from the thyroid gland |
| — | Hyoid | Hyoid bone from `headneck_bones_vessels` |
| — | SubclavianArtery_L, SubclavianArtery_R | Left/right subclavian arteries |
| — | CommonCarotidArtery_L, CommonCarotidArtery_R | Left/right common carotid arteries |
| — | InternalCarotid_L, InternalCarotid_R | Left and right internal carotid arteries from `headneck_bones_vessels` |
| — | Oesophagus | TotalSegmentator `total` label `esophagus`, retained by Tissues in dark violet (#711B9E) |
| — | Trachea | TotalSegmentator trachea prediction within the retained airway, dark rose (#A32752) |
| — | Air | Remaining retained air cavities, teal (#0F766E) |
| — | GTV | Optional RTSTRUCT auxiliary label |

`Support` remains a reference-only scene segment and is excluded from training
labels. `GTV` remains an optional RTSTRUCT auxiliary segment when selected, but
is not part of the fixed HAN3D training IDs. Existing patient scenes and old
dataset mappings are not renamed automatically; use this schema for the next
patient and a new compatible dataset mapping.

`OtherOrgans`, `OtherTissue`, and
the old `BodyShell`/`JugularVein_*` names are no longer generated for new
results. Existing scenes are not renamed automatically.

### Island cleanup

The pipeline applies body boundaries and exclusive voxel ownership first.
The thyroid, parotid and submandibular glands, lenses, optic nerves, oesophagus,
named blood vessels, hyoid, thyroid cartilage and costal cartilages keep all
remaining components regardless of size.

For other structures, if every component falls below the threshold, the largest
surviving component is kept. Both size filters protect Air and Trachea separately
while measuring connected regions on their combined mask. An empty prediction
or a label with no eligible voxels after clipping and overlap resolution stays
empty. Review small predictions against the CT before accepting them.

Processing order remains Body → optional GTV → bone and specialist structures
→ tissues → Air + Trachea. Support is reference-only and GTV is auxiliary.

Air + Trachea uses one task. Both labels share the existing body limits,
priority rules and small-island cleanup. Each retained voxel belongs to
exactly one of the two labels. To split an older combined Air segment,
rerun Air + Trachea and confirm replacement. Save a copy first if you
need to keep manual edits to the original Air mask.
