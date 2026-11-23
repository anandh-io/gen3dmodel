"""User-adjustable parameters and shared segment names."""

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
BONE_SMOOTHING_KERNEL_MM = 0.0  # Preserve Bone labels as produced by TotalSegmentator.
BONE_POSTERIOR_CUT_RAS_Y_MM = None  # Leave None to retain all segmented bone.
AIR_PADDING_MM = 2.5            # About one voxel of clearance at 2.5-mm CT spacing.
AIR_LENGTH_FROM_TOP_MM = 300.0  # Air spans from the superior end down this far (adjust to neck end).
AIR_MAX_HU = -150.0             # Includes partial-volume air at cavity boundaries.
AIR_OPENING_CLOSE_MM = 15.0     # Closes nasal/oral openings before filling air cavities.
AIR_MIN_ISLAND_VOXELS = 1000     # Air only: remove connected islands smaller than this; 0 disables.
AIR_LATERAL_MARGIN_MM = 5.0    # Clearance from the outer body along patient left/right.
AIR_PROFILE_VERSION = "internal-cavity-v10-lateral-margin"
TS_QUALITY = "normal"
TS_CPU_ONLY = False
TS_GROUP_NAMES = ["Brain", "SpinalCord", "Lung", "Thyroid", "OtherOrgans", "Air"]
# ---------------------------------------------------------------------------
SEGMENTATION_NAME = "SolidBody"
BODY_NAME = "BodyShell"
REMOVED_NAME = "Support"
INTERNAL_LABEL_NAMES = [
    "Brain", "SpinalCord", "Lung", "Thyroid", "OtherOrgans", "Bone",
    "Eye_L", "Eye_R", "Parotid_L", "Parotid_R", "JugularVein_L", "JugularVein_R",
]
VOXEL_CLASS_PRIORITY = [
    "BodyShell", "Bone", "Eye_L", "Eye_R", "Brain", "SpinalCord",
    "Parotid_L", "Parotid_R", "JugularVein_L", "JugularVein_R", "Thyroid",
    "Lung", "OtherOrgans", "Air", "OtherTissue",
]
FAT_LABEL_NAME = "OtherTissue"
AIR_LABEL_NAME = "Air"
# Fixed, distinct display colors. Training IDs do not depend on these colors.
SEGMENT_COLORS = {
    'Air': (0.4196078431372549, 0.8392156862745098, 0.8196078431372549),  # #6bd6d1
    'BodyShell': (0.8, 0.48627450980392156, 0.3215686274509804),  # #cc7c52
    'Bone': (0.7490196078431373, 0.7490196078431373, 0.7490196078431373),  # #bfbfbf
    'Brain': (0.6666666666666666, 0.5450980392156862, 0.8313725490196079),  # #aa8bd4
    'SpinalCord': (0.5450980392156862, 0.4313725490196078, 0.7843137254901961),
    'Eyes': (0.4823529411764706, 0.7490196078431373, 0.4470588235294118),  # #7bbf72
    'Lung': (0.45098039215686275, 0.6862745098039216, 0.8862745098039215),  # #73afe2
    'Thyroid': (0.9019607843137255, 0.803921568627451, 0.38823529411764707),  # #e6cd63
    'OtherOrgans': (0.8509803921568627, 0.4235294117647059, 0.45098039215686275),  # #d96c73
    'OtherTissue': (0.8588235294117647, 0.6862745098039216, 0.5686274509803921),  # #dbaf91
    'GTV': (0.7803921568627451, 0.30980392156862746, 0.615686274509804),  # #c74f9d
    'Eye_L': (0.35, 0.82, 0.92),
    'Eye_R': (0.25, 0.65, 0.85),
    'Parotid_L': (0.9490196078431372, 0.6509803921568628, 0.34509803921568627),  # #f2a658
    'Parotid_R': (0.85, 0.45, 0.25),
    'JugularVein_L': (0.85, 0.25, 0.35),
    'JugularVein_R': (0.65, 0.15, 0.25),
    'Support': (0.5294117647058824, 0.5843137254901961, 0.6470588235294118),  # #8795a5
}
EYE_SOURCE_LABELS = {"eye_left", "eye_right", "optic_nerve_left", "optic_nerve_right"}
INTERNAL_MAPPING_VERSION = "han3d-15-classes-spinal-eyes-lungs-organs-tissue-jugular-v1"

# Set by configured API artifacts before dependent modules import constants.
# None retains legacy local/GET resume and prediction-cache behavior.
CONFIGURATION_IDENTITY = None
tasks = ["body", "bone", "tissues", "air", "fat"]
