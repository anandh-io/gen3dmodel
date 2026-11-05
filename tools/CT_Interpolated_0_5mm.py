"""Create a separate, 0.5-mm isotropic interpolated CT in 3D Slicer."""

import os
import sys


script_directory = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if script_directory not in sys.path:
    sys.path.insert(0, script_directory)

from solidbody_pipeline.ct_resampling_0_5mm import run_ct_interpolation


run_ct_interpolation(
    output_name="CT_Interpolated_0_5mm",
    target_spacing_xyz_mm=(0.5, 0.5, 0.5),
)
