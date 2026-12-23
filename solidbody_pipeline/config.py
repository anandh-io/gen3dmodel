"""User-adjustable parameters and shared segment names."""

# Product identity shared by the pipeline and generated API artifact.
NAME = "Gen3DModel"
VERSION = 2.0
DISPLAY_NAME = "%s v%.1f" % (NAME, VERSION)
AI_TITLE = "%s AI v%.1f" % (NAME, VERSION)

# -------------------------- Adjust these values ---------------------------
HU_MIN = -240
POSTERIOR_CUT_DEPTH_MM = 145.0  # Existing value retained; increase to cut farther toward the patient.
OPENING_MM = 3.0                # Morphology-kernel diameter.
CLOSING_MM = 5.0                # Morphology-kernel diameter.
GAUSSIAN_SIGMA_MM = 3.0         # Gaussian standard deviation.
HOLLOW_THICKNESS_MM = 3.0       # Auto-v2 outward shell thickness in millimeters.
AUTO_V2_JOINT_SMOOTHING = 0.50
AUTO_V2_DISPLAY_SMOOTHING = 0.60
SKIN_LAYER_VOXELS = 1          # Fixed outer skin thickness in voxel layers (not millimeters).
SKIN_OPENING_CLOSE_RADIUS_MM = 10.0  # Seal mouth/nasal openings before extracting the external skin.
BONE_TOTALSEG_DEVICE = "gpu"    # Change to "cpu" if GPU processing is unavailable.
BONE_TOOL = "skeleton"           # "skeleton" = MOOSE; "core" = TotalSegmentator fallback.
BONE_SMOOTHING_KERNEL_MM = 0.0  # Preserve Bone labels as produced by TotalSegmentator.
BONE_POSTERIOR_CUT_RAS_Y_MM = None  # Leave None to retain all segmented bone.
AIR_PADDING_MM = 2.5            # About one voxel of clearance at 2.5-mm CT spacing.
AIR_LENGTH_FROM_TOP_MM = 255.0  # Air spans from the superior end down this far (adjust to neck end).
AIR_MAX_HU = -150.0             # Includes partial-volume air at cavity boundaries.
AIR_OPENING_CLOSE_MM = 15.0     # Closes nasal/oral openings before filling air cavities.
AIR_MIN_ISLAND_VOXELS = 1000     # Remove connected Air islands smaller than this count.
# Common cleanup threshold applied to non-exempt classes during final
# voxel ownership. Zero disables common island cleanup.
MIN_ISLAND_VOXELS = 1000
AIR_LATERAL_MARGIN_MM = 5.0    # Clearance from the outer body along patient left/right.
# Maximum lateral distance from the segmented central airway for CT-derived Air.
AIR_MAX_LATERAL_DISTANCE_MM = 40.0
AIR_PROFILE_VERSION = "internal-cavity-v11-split-trachea"
TS_QUALITY = "normal"
TS_CPU_ONLY = False
TS_GROUP_NAMES = ["Brain", "SpinalCord", "Thyroid", "Oesophagus", "Trachea"]
# ---------------------------------------------------------------------------
SEGMENTATION_NAME = "SolidBody"
BODY_NAME = "Body"
REMOVED_NAME = "Support"
INTERNAL_LABEL_NAMES = [
    "Brain", "Brainstem", "SpinalCord", "Thyroid", "Oesophagus", "Skull", "Mandible", "Eye_L", "Eye_R",
    "EyeLens_L", "EyeLens_R", "OpticNerve_L", "OpticNerve_R",
    "Submandibular_L", "Submandibular_R", "Parotid_L", "Parotid_R",
    "InternalJugular_L", "InternalJugular_R", "CricoidCartilage", "ThyroidCartilage", "Hyoid",
    "SubclavianArtery_L", "SubclavianArtery_R",
    "CommonCarotidArtery_L", "CommonCarotidArtery_R",
    "InternalCarotid_L", "InternalCarotid_R",
]
# TotalSegmentator labels retained as individual outputs. Skull/Mandible are
# intentionally excluded here and remain owned by craniofacial_structures.
TOTAL_INDIVIDUAL_LABELS = [
    "sacrum", "vertebrae_S1", "costal_cartilages", "sternum",
    "vertebrae_C1", "vertebrae_C2", "vertebrae_C3", "vertebrae_C4", "vertebrae_C5", "vertebrae_C6", "vertebrae_C7",
    "vertebrae_T1", "vertebrae_T2", "vertebrae_T3", "vertebrae_T4", "vertebrae_T5", "vertebrae_T6", "vertebrae_T7", "vertebrae_T8", "vertebrae_T9", "vertebrae_T10", "vertebrae_T11", "vertebrae_T12",
    "vertebrae_L1", "vertebrae_L2", "vertebrae_L3", "vertebrae_L4", "vertebrae_L5",
    "rib_left_1", "rib_left_2", "rib_left_3", "rib_left_4", "rib_left_5", "rib_left_6", "rib_left_7", "rib_left_8", "rib_left_9", "rib_left_10", "rib_left_11", "rib_left_12",
    "rib_right_1", "rib_right_2", "rib_right_3", "rib_right_4", "rib_right_5", "rib_right_6", "rib_right_7", "rib_right_8", "rib_right_9", "rib_right_10", "rib_right_11", "rib_right_12",
    "humerus_left", "humerus_right", "scapula_left", "scapula_right",
    "clavicula_left", "clavicula_right", "femur_left", "femur_right",
    "hip_left", "hip_right", "heart", "aorta", "pulmonary_vein",
    "brachiocephalic_trunk", "brachiocephalic_vein_left",
    "brachiocephalic_vein_right", "superior_vena_cava", "inferior_vena_cava",
    "atrial_appendage_left", "lung_upper_lobe_left", "lung_lower_lobe_left",
    "lung_upper_lobe_right", "lung_middle_lobe_right", "lung_lower_lobe_right",
]
# MOOSE owns vertebrae and ribs in the Full Body workflow.  These
# labels are excluded from TotalSegmentator imports to prevent duplicates.
MOOSE_EXCLUSIVE_LABELS = [
    "sternum",
    "vertebrae_C1", "vertebrae_C2", "vertebrae_C3", "vertebrae_C4",
    "vertebrae_C5", "vertebrae_C6", "vertebrae_C7",
    "vertebrae_T1", "vertebrae_T2", "vertebrae_T3", "vertebrae_T4",
    "vertebrae_T5", "vertebrae_T6", "vertebrae_T7", "vertebrae_T8",
    "vertebrae_T9", "vertebrae_T10", "vertebrae_T11", "vertebrae_T12",
    "vertebrae_L1", "vertebrae_L2", "vertebrae_L3", "vertebrae_L4",
    "vertebrae_L5", "vertebrae_L6",
    "rib_left_1", "rib_left_2", "rib_left_3", "rib_left_4", "rib_left_5",
    "rib_left_6", "rib_left_7", "rib_left_8", "rib_left_9", "rib_left_10",
    "rib_left_11", "rib_left_12", "rib_left_13", "rib_right_1",
    "rib_right_2", "rib_right_3", "rib_right_4", "rib_right_5", "rib_right_6",
    "rib_right_7", "rib_right_8", "rib_right_9", "rib_right_10",
    "rib_right_11", "rib_right_12", "rib_right_13",
]
INTERNAL_LABEL_NAMES.extend(TOTAL_INDIVIDUAL_LABELS)
INTERNAL_LABEL_NAMES.extend(MOOSE_EXCLUSIVE_LABELS)
# Created once for operators. Keep these outside all replaceable inference outputs.
MANUAL_LABELS = ("Cochlea_L", "Cochlea_R", "OpticChiasm", "CavernousSinus")
VOXEL_CLASS_PRIORITY = [
    "Body", "Skull", "Mandible",
    # Legacy names remain in the ownership order only so an older scene can
    # still be reopened/finalized safely. New runs never create these
    # duplicate outputs.
    "C1", "C2", "C3", "C4", "C5", "C6", "C7", "Bone",
    "Eye_L", "Eye_R", "EyeLens_L", "EyeLens_R", "OpticNerve_L", "OpticNerve_R",
    "Brainstem", "Brain", "SpinalCord", "Submandibular_L",
    "Submandibular_R", "Parotid_L", "Parotid_R", "InternalJugular_L",
    "InternalJugular_R", "CricoidCartilage", "ThyroidCartilage", "Hyoid",
    "SubclavianArtery_L", "SubclavianArtery_R",
    "CommonCarotidArtery_L", "CommonCarotidArtery_R",
    "InternalCarotid_L", "InternalCarotid_R", "Thyroid", "Oesophagus", "Lung",
    "sacrum", "vertebrae_S1", "costal_cartilages", "sternum",
    "vertebrae_C1", "vertebrae_C2", "vertebrae_C3", "vertebrae_C4", "vertebrae_C5", "vertebrae_C6", "vertebrae_C7",
    "vertebrae_T1", "vertebrae_T2", "vertebrae_T3", "vertebrae_T4", "vertebrae_T5", "vertebrae_T6", "vertebrae_T7", "vertebrae_T8", "vertebrae_T9", "vertebrae_T10", "vertebrae_T11", "vertebrae_T12",
    "vertebrae_L1", "vertebrae_L2", "vertebrae_L3", "vertebrae_L4", "vertebrae_L5",
    "rib_left_1", "rib_left_2", "rib_left_3", "rib_left_4", "rib_left_5", "rib_left_6", "rib_left_7", "rib_left_8", "rib_left_9", "rib_left_10", "rib_left_11", "rib_left_12",
    "rib_right_1", "rib_right_2", "rib_right_3", "rib_right_4", "rib_right_5", "rib_right_6", "rib_right_7", "rib_right_8", "rib_right_9", "rib_right_10", "rib_right_11", "rib_right_12",
    "humerus_left", "humerus_right", "scapula_left", "scapula_right", "clavicula_left", "clavicula_right", "femur_left", "femur_right", "hip_left", "hip_right",
    "heart", "aorta", "pulmonary_vein", "brachiocephalic_trunk", "brachiocephalic_vein_left", "brachiocephalic_vein_right", "superior_vena_cava", "inferior_vena_cava", "atrial_appendage_left",
    "lung_upper_lobe_left", "lung_lower_lobe_left", "lung_upper_lobe_right", "lung_middle_lobe_right", "lung_lower_lobe_right",
    "vertebrae_L6", "rib_left_13", "rib_right_13", "Trachea", "Air",
]
FAT_LABEL_NAME = "OtherTissue"  # legacy setting name; no longer generated by default
AIR_LABEL_NAME = "Air"
TRACHEA_LABEL_NAME = "Trachea"
# Fixed, high-contrast display colors. These affect visualization only; model
# IDs, training mappings, and voxel ownership do not depend on the colors.
def _rgb(hex_value):
    value = str(hex_value).lstrip("#")
    # Keep every overlay in a dark, readable range over bright CT bone. The
    # cap applies to explicit and generated family colors alike.
    return tuple(min(int(value[index:index + 2], 16) / 255.0, 0.65) for index in (0, 2, 4))


SEGMENT_COLORS = {
    # Main grouped classes.
    "Air": _rgb("#0F766E"), "Trachea": _rgb("#A32752"),
    "Oesophagus": _rgb("#711B9E"),
    "Body": _rgb("#7C2D12"), "BodyShell": _rgb("#7C2D12"),
    "Bone": _rgb("#475569"), "Brain": _rgb("#6D28D9"), "Brainstem": _rgb("#00826B"), "SpinalCord": _rgb("#4338CA"),
    "Eyes": _rgb("#15803D"), "Lung": _rgb("#0284C7"), "Thyroid": _rgb("#A16207"),
    "GTV": _rgb("#BE123C"), "OtherOrgans": _rgb("#9A3412"),
    "OtherTissue": _rgb("#854D0E"), "Support": _rgb("#374151"),
    # Craniofacial and gland groups.
    "Skull": _rgb("#334155"), "Mandible": _rgb("#3F6212"),
    "Eye_L": _rgb("#0891B2"), "Eye_R": _rgb("#075985"),
    "EyeLens_L": _rgb("#0E7490"), "EyeLens_R": _rgb("#155E75"),
    "Cochlea_L": _rgb("#A32E67"), "Cochlea_R": _rgb("#007999"),
    "OpticChiasm": _rgb("#A34805"), "CavernousSinus": _rgb("#52780B"),
    "OpticNerve_L": _rgb("#1D4ED8"), "OpticNerve_R": _rgb("#3730A3"),
    "Parotid_L": _rgb("#C2410C"), "Parotid_R": _rgb("#713F12"),
    "Submandibular_L": _rgb("#166534"), "Submandibular_R": _rgb("#14532D"),
    "InternalJugular_L": _rgb("#9F1239"), "InternalJugular_R": _rgb("#881337"),
    "CricoidCartilage": _rgb("#92400E"),
    "ThyroidCartilage": _rgb("#174EA6"), "Hyoid": _rgb("#97166D"),
    # Vascular groups.
    "SubclavianArtery_L": _rgb("#B91C1C"), "SubclavianArtery_R": _rgb("#991B1B"),
    "CommonCarotidArtery_L": _rgb("#DC2626"), "CommonCarotidArtery_R": _rgb("#7F1D1D"),
    "InternalCarotid_L": _rgb("#0065A4"), "InternalCarotid_R": _rgb("#008042"),
    "heart": _rgb("#A21CAF"), "aorta": _rgb("#EA580C"), "pulmonary_vein": _rgb("#9D174D"),
    "brachiocephalic_trunk": _rgb("#F97316"),
    "brachiocephalic_vein_left": _rgb("#7E22CE"), "brachiocephalic_vein_right": _rgb("#581C87"),
    "superior_vena_cava": _rgb("#1E40AF"), "inferior_vena_cava": _rgb("#1E3A8A"),
    "atrial_appendage_left": _rgb("#831843"),
    # Bone/cartilage family. Costal cartilage intentionally matches sternum.
    "sternum": _rgb("#7C3AED"), "costal_cartilages": _rgb("#7C3AED"),
    # Distinct shoulder girdle and upper arm overlays for axial review.
    "clavicula_left": _rgb("#A22D32"), "clavicula_right": _rgb("#A35E15"),
    "scapula_left": _rgb("#145F9D"), "scapula_right": _rgb("#138548"),
    "humerus_left": _rgb("#6A30A3"), "humerus_right": _rgb("#A32978"),
    # Individual lung labels.
    "lung_upper_lobe_left": _rgb("#0C4A6E"), "lung_lower_lobe_left": _rgb("#0369A1"),
    "lung_upper_lobe_right": _rgb("#164E63"), "lung_middle_lobe_right": _rgb("#1F4E79"),
    "lung_lower_lobe_right": _rgb("#134E4A"),
}


# Continue the same cycle across C7/T1 so adjacent vertebrae always differ.
_CERVICAL_THORACIC_PALETTE = tuple(_rgb(color) for color in ("#174EA6", "#A56A12", "#97166D"))


def segment_color(name):
    """Return a stable display color for labels not listed explicitly above."""
    label = str(name).lower()
    vertebra = label.removeprefix("vertebrae_")
    level = vertebra[1:]
    if vertebra.startswith(("c", "t")) and level.isascii() and level.isdigit():
        number = int(level)
        cervical = vertebra.startswith("c")
        if 1 <= number <= (7 if cervical else 12):
            index = number - 1 if cervical else 7 + number - 1
            return _CERVICAL_THORACIC_PALETTE[index % len(_CERVICAL_THORACIC_PALETTE)]
    # Bone family: dark blue/slate and earth tones, with left/right variation.
    if (label.startswith(("vertebrae_", "rib_", "humerus_", "scapula_", "clavicula_", "femur_", "hip_"))
            or label in {"sacrum", "vertebrae_s1"}):
        if label.startswith("rib_left_"):
            left_palette = tuple(_rgb(value) for value in ("#315A86", "#3F6B8F", "#51427A", "#6B4A32"))
            return left_palette[sum(ord(c) for c in label) % len(left_palette)]
        elif label.startswith("rib_right_"):
            right_palette = tuple(_rgb(value) for value in ("#244B68", "#356B5D", "#68406F", "#754B31"))
            return right_palette[sum(ord(c) for c in label) % len(right_palette)]
        else:
            shades = ("#475569", "#334155", "#52616F", "#5B6472")
            return _rgb(shades[sum(ord(c) for c in label) % len(shades)])
    # Lung family: dark blue shades distinct from Air/cavity teal.
    if label.startswith("lung_"):
        palette = tuple(_rgb(value) for value in ("#075985", "#0369A1", "#0C4A6E", "#0284C7", "#164E63"))
        return palette[sum(ord(c) for c in label) % len(palette)]
    # Blood-vessel family: dark red/orange/purple shades, distinct from organs.
    if any(token in label for token in ("artery", "carotid", "vein", "vena", "aorta", "brachiocephalic", "atrial")):
        palette = tuple(_rgb(value) for value in ("#B91C1C", "#9F1239", "#C2410C", "#7E22CE", "#1D4ED8"))
        return palette[sum(ord(c) for c in label) % len(palette)]
    return _rgb("#854D0E")
EYE_SOURCE_LABELS = {
    "eye_left", "eye_right", "eye_lens_left", "eye_lens_right",
    "optic_nerve_left", "optic_nerve_right",
}
INTERNAL_MAPPING_VERSION = "han3d-headneck-brainstem-v6"

# Set by configured API artifacts before dependent modules import constants.
# None retains legacy local/GET resume and prediction-cache behavior.
CONFIGURATION_IDENTITY = None
tasks = ["body", "bone", "tissues", "air"]
