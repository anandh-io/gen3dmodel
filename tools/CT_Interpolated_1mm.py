"""Create a separate, linearly interpolated CT volume inside 3D Slicer."""

import os
import sys


script_directory = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if script_directory not in sys.path:
    sys.path.insert(0, script_directory)

from solidbody_pipeline.ct_resampling import run_ct_interpolation


run_ct_interpolation()
