"""Slicer entry point for the modular SolidBody segmentation pipeline."""

import os
import sys

script_directory = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if script_directory not in sys.path:
    sys.path.insert(0, script_directory)

from solidbody_pipeline.pipeline import run_pipeline


OUTER_BODY_MODE = 0  # 0: Auto-v1 (legacy), 2: Auto-v2, 1: Model-v1 (TotalSegmentator).
TARGET = "original"  # "original" (or "2.5"), "1", or "0.5".
SPEED = "normal"  # "normal", "fast", or "fastest"; specialist tasks stay normal.
HIGHER_ORDER_RESAMPLING = False  # TotalSegmentator's higher-order resampling checkbox.

run_pipeline(outer_body=OUTER_BODY_MODE, target=TARGET, speed=SPEED,
             higher_order_resampling=HIGHER_ORDER_RESAMPLING)
