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
TS_GROUP_NAMES = [
    "Brain", "Spinal cord", "Lungs", "Thyroid gland", "Deep back muscle",
    "Liver", "Heart", "Air", "OtherOrg",
]
# ---------------------------------------------------------------------------

SEGMENTATION_NAME = "SolidBody"
BODY_NAME = "Body"
REMOVED_NAME = "RemovedBed_support"
INTERNAL_LABEL_NAMES = [
    "Brain", "Spinal cord", "Lungs", "Thyroid gland", "Deep back muscle",
    "Liver", "Heart", "OtherOrg", "Bone", "Eyes", "Parotid", "Internal jugular vein",
]
VOXEL_CLASS_PRIORITY = [
    "Body", "Bone", "Eyes", "Brain", "Spinal cord", "Internal jugular vein",
    "Parotid", "Thyroid gland", "Heart", "Lungs", "Liver", "Deep back muscle",
    "Air", "OtherOrg", "Fat",
]
FAT_LABEL_NAME = "Fat"
AIR_LABEL_NAME = "Air"
# Stable, distinct light colors for every final class and the diagnostic mask.
SEGMENT_COLORS = {
    "Body": (0.60, 0.84, 0.65),
    "Bone": (0.75, 0.75, 0.75),
    "GTV": (0.96, 0.49, 0.54),
    "Eyes": (0.55, 0.84, 0.87),
    "Brain": (0.77, 0.67, 0.90),
    "Spinal cord": (0.65, 0.73, 0.94),
    "Internal jugular vein": (0.53, 0.68, 0.83),
    "Parotid": (0.91, 0.65, 0.82),
    "Thyroid gland": (0.94, 0.73, 0.58),
    "Heart": (0.93, 0.58, 0.62),
    "Lungs": (0.61, 0.83, 0.96),
    "Liver": (0.77, 0.65, 0.55),
    "Deep back muscle": (0.80, 0.84, 0.53),
    "OtherOrg": (0.88, 0.76, 0.93),
    "Air": (0.60, 0.91, 0.80),
    "Fat": (0.98, 0.86, 0.53),
    "RemovedBed_support": (0.87, 0.68, 0.94),
}
EYE_SOURCE_LABELS = {"eye_left", "eye_right", "optic_nerve_left", "optic_nerve_right"}
INTERNAL_MAPPING_VERSION = "eyes-with-optic-nerves-costal-cartilage-raw-bone-v4"

# Set by configured API artifacts before dependent modules import constants.
# None retains legacy local/GET resume and prediction-cache behavior.
CONFIGURATION_IDENTITY = None
tasks = ["body", "bone", "tissues", "air", "fat"]
