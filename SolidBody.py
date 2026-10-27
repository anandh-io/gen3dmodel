"""Slicer entry point for the modular SolidBody segmentation pipeline."""

import os
import sys

script_directory = os.path.dirname(os.path.abspath(__file__))
if script_directory not in sys.path:
    sys.path.insert(0, script_directory)

from solidbody_pipeline.pipeline import run_pipeline


OUTER_BODY_MODE = 0

run_pipeline(outer_body=OUTER_BODY_MODE)
