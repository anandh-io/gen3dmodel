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
# Common cleanup threshold applied to every generated class during final
# voxel ownership. Zero disables common island cleanup.
MIN_ISLAND_VOXELS = 1000
AIR_LATERAL_MARGIN_MM = 5.0    # Clearance from the outer body along patient left/right.
# Maximum lateral distance from the segmented central airway for CT-derived Air.
AIR_MAX_LATERAL_DISTANCE_MM = 40.0
AIR_PROFILE_VERSION = "internal-cavity-v10-lateral-margin"
TS_QUALITY = "normal"
TS_CPU_ONLY = False
TS_GROUP_NAMES = ["Brain", "SpinalCord", "Thyroid", "Air"]
# ---------------------------------------------------------------------------
SEGMENTATION_NAME = "SolidBody"
BODY_NAME = "Body"
REMOVED_NAME = "Support"
INTERNAL_LABEL_NAMES = [
    "Brain", "SpinalCord", "Thyroid", "Skull", "Mandible", "Eye_L", "Eye_R",
    "EyeLens_L", "EyeLens_R", "OpticNerve_L", "OpticNerve_R",
    "Submandibular_L", "Submandibular_R", "Parotid_L", "Parotid_R",
    "InternalJugular_L", "InternalJugular_R", "CricoidCartilage",
    "SubclavianArtery_L", "SubclavianArtery_R",
    "CommonCarotidArtery_L", "CommonCarotidArtery_R",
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
VOXEL_CLASS_PRIORITY = [
    "Body", "Skull", "Mandible",
    # Legacy names remain in the ownership order only so an older scene can
    # still be reopened/finalized safely. New runs never create these
    # duplicate outputs.
    "C1", "C2", "C3", "C4", "C5", "C6", "C7", "Bone",
    "Eye_L", "Eye_R", "EyeLens_L", "EyeLens_R", "OpticNerve_L", "OpticNerve_R",
    "Brain", "SpinalCord", "Submandibular_L",
    "Submandibular_R", "Parotid_L", "Parotid_R", "InternalJugular_L",
    "InternalJugular_R", "CricoidCartilage", "SubclavianArtery_L", "SubclavianArtery_R",
    "CommonCarotidArtery_L", "CommonCarotidArtery_R", "Thyroid", "Lung",
    "sacrum", "vertebrae_S1", "costal_cartilages", "sternum",
    "vertebrae_C1", "vertebrae_C2", "vertebrae_C3", "vertebrae_C4", "vertebrae_C5", "vertebrae_C6", "vertebrae_C7",
    "vertebrae_T1", "vertebrae_T2", "vertebrae_T3", "vertebrae_T4", "vertebrae_T5", "vertebrae_T6", "vertebrae_T7", "vertebrae_T8", "vertebrae_T9", "vertebrae_T10", "vertebrae_T11", "vertebrae_T12",
    "vertebrae_L1", "vertebrae_L2", "vertebrae_L3", "vertebrae_L4", "vertebrae_L5",
    "rib_left_1", "rib_left_2", "rib_left_3", "rib_left_4", "rib_left_5", "rib_left_6", "rib_left_7", "rib_left_8", "rib_left_9", "rib_left_10", "rib_left_11", "rib_left_12",
    "rib_right_1", "rib_right_2", "rib_right_3", "rib_right_4", "rib_right_5", "rib_right_6", "rib_right_7", "rib_right_8", "rib_right_9", "rib_right_10", "rib_right_11", "rib_right_12",
    "humerus_left", "humerus_right", "scapula_left", "scapula_right", "clavicula_left", "clavicula_right", "femur_left", "femur_right", "hip_left", "hip_right",
    "heart", "aorta", "pulmonary_vein", "brachiocephalic_trunk", "brachiocephalic_vein_left", "brachiocephalic_vein_right", "superior_vena_cava", "inferior_vena_cava", "atrial_appendage_left",
    "lung_upper_lobe_left", "lung_lower_lobe_left", "lung_upper_lobe_right", "lung_middle_lobe_right", "lung_lower_lobe_right",
    "vertebrae_L6", "rib_left_13", "rib_right_13", "Air",
]
FAT_LABEL_NAME = "OtherTissue"  # legacy setting name; no longer generated by default
AIR_LABEL_NAME = "Air"
# Fixed, distinct display colors. Training IDs do not depend on these colors.
SEGMENT_COLORS = {
    'Air': (0.4196078431372549, 0.8392156862745098, 0.8196078431372549),  # #6bd6d1
    'Body': (0.8, 0.48627450980392156, 0.3215686274509804),  # #cc7c52
    'Bone': (0.745, 0.749, 0.773),  # #BEBFC5
    'Brain': (0.6666666666666666, 0.5450980392156862, 0.8313725490196079),  # #aa8bd4
    'SpinalCord': (0.5450980392156862, 0.4313725490196078, 0.7843137254901961),
    'Eyes': (0.4823529411764706, 0.7490196078431373, 0.4470588235294118),  # #7bbf72
    'Lung': (0.45098039215686275, 0.6862745098039216, 0.8862745098039215),  # #73afe2
    'lung_upper_lobe_left': (0.34, 0.58, 0.70),
    'lung_lower_lobe_left': (0.38, 0.63, 0.74),
    'lung_upper_lobe_right': (0.30, 0.54, 0.66),
    'lung_middle_lobe_right': (0.42, 0.66, 0.76),
    'lung_lower_lobe_right': (0.36, 0.60, 0.71),
    'Thyroid': (0.9019607843137255, 0.803921568627451, 0.38823529411764707),  # #e6cd63
    'GTV': (0.7803921568627451, 0.30980392156862746, 0.615686274509804),  # #c74f9d
    'Eye_L': (0.35, 0.82, 0.92),
    'Eye_R': (0.25, 0.65, 0.85),
    'EyeLens_L': (0.28, 0.74, 0.78),
    'EyeLens_R': (0.22, 0.60, 0.68),
    'OpticNerve_L': (0.38, 0.70, 0.86),
    'OpticNerve_R': (0.30, 0.56, 0.76),
    'Parotid_L': (0.9490196078431372, 0.6509803921568628, 0.34509803921568627),  # #f2a658
    'Parotid_R': (0.85, 0.45, 0.25),
    'InternalJugular_L': (0.85, 0.25, 0.35),
    'InternalJugular_R': (0.65, 0.15, 0.25),
    'InternalCarotid_L': (0.88, 0.34, 0.26),
    'InternalCarotid_R': (0.68, 0.24, 0.20),
    'Skull': (0.745, 0.749, 0.773),  # #BEBFC5
    'Mandible': (0.698, 0.745, 0.710),  # #B2BEB5
    'sternum': (0.667, 0.596, 0.663),  # #AA98A9
    'costal_cartilages': (0.667, 0.596, 0.663),  # same family/color as sternum
    'CricoidCartilage': (0.92, 0.58, 0.32),
    'Submandibular_L': (0.38, 0.75, 0.45),
    'Submandibular_R': (0.25, 0.62, 0.35),
    'SubclavianArtery_L': (0.92, 0.25, 0.25),
    'SubclavianArtery_R': (0.72, 0.16, 0.16),
    'CommonCarotidArtery_L': (0.98, 0.38, 0.22),
    'CommonCarotidArtery_R': (0.78, 0.20, 0.12),
    'heart': (0.78, 0.22, 0.28),
    'aorta': (0.90, 0.30, 0.24),
    'pulmonary_vein': (0.72, 0.28, 0.38),
    'brachiocephalic_trunk': (0.96, 0.40, 0.20),
    'brachiocephalic_vein_left': (0.58, 0.28, 0.54),
    'brachiocephalic_vein_right': (0.48, 0.24, 0.48),
    'superior_vena_cava': (0.40, 0.42, 0.76),
    'inferior_vena_cava': (0.34, 0.36, 0.66),
    'atrial_appendage_left': (0.84, 0.34, 0.34),
    'Support': (0.5294117647058824, 0.5843137254901961, 0.6470588235294118),  # #8795a5
}


def segment_color(name):
    """Return a stable family color for labels not listed explicitly above."""
    label = str(name).lower()
    # Bone family: medium/dark grays only.
    if (label.startswith(("vertebrae_", "rib_", "humerus_", "scapula_", "clavicula_", "femur_", "hip_"))
            or label in {"sacrum", "vertebrae_s1"}):
        if label.startswith("rib_left_"):
            left_palette = ((0.569, 0.639, 0.690), (0.604, 0.667, 0.714),
                            (0.667, 0.596, 0.663), (0.698, 0.745, 0.710))
            return left_palette[sum(ord(c) for c in label) % len(left_palette)]
        elif label.startswith("rib_right_"):
            right_palette = ((0.549, 0.573, 0.675), (0.596, 0.624, 0.722),
                             (0.667, 0.596, 0.663), (0.698, 0.745, 0.710))
            return right_palette[sum(ord(c) for c in label) % len(right_palette)]
        else:
            shades = (0.596, 0.667, 0.698, 0.745)
            shade = shades[sum(ord(c) for c in label) % len(shades)]
            return (shade, shade, min(0.79, shade + 0.025))
    # Lung family: blue-gray shades distinct from Air/cavity cyan.
    if label.startswith("lung_"):
        shade = 0.30 + (sum(ord(c) for c in label) % 5) * 0.025
        return (shade, 0.54 + (sum(ord(c) for c in label) % 4) * 0.025,
                0.66 + (sum(ord(c) for c in label) % 4) * 0.02)
    # Blood-vessel family: red/orange/purple shades, distinct from organs.
    if any(token in label for token in ("artery", "carotid", "vein", "vena", "aorta", "brachiocephalic", "atrial")):
        shade = 0.48 + (sum(ord(c) for c in label) % 5) * 0.07
        return (min(0.98, shade + 0.25), 0.18 + (sum(ord(c) for c in label) % 4) * 0.04,
                0.20 + (sum(ord(c) for c in label) % 3) * 0.06)
    return (0.62, 0.50, 0.38)
EYE_SOURCE_LABELS = {
    "eye_left", "eye_right", "eye_lens_left", "eye_lens_right",
    "optic_nerve_left", "optic_nerve_right",
}
INTERNAL_MAPPING_VERSION = "han3d-headneck-29-classes-cervical-vessels-v1"

# Set by configured API artifacts before dependent modules import constants.
# None retains legacy local/GET resume and prediction-cache behavior.
CONFIGURATION_IDENTITY = None
tasks = ["body", "bone", "tissues", "air"]
