"""Modular implementation of the SolidBody segmentation workflow.

``pipeline`` coordinates the run; ``body``, ``totalsegmentator``, ``bone``,
and ``air_fat`` own their respective stages. ``slicer_support`` contains
Slicer UI and volume helpers, while ``config`` keeps shared parameters.
"""
