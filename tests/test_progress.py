"""Check log boundaries and bundled-script dependencies without launching Slicer."""

import ast
import json
from pathlib import Path
import unittest

from solidbody_pipeline.progress import TaskLogProgress, elapsed_text


class ProgressTests(unittest.TestCase):
    def test_partial_carriage_return_updates_and_model_passes(self):
        status = TaskLogProgress()
        status.feed("Predicting part 2 of 5 ...\n\x1b[32m 25%|##")
        self.assertIn("Model 2/5", status.phase)
        status.feed("| 10/40 [00:01]\x1b[0m\r")
        self.assertEqual(status.phase, "Model 2/5; inference windows 10/40 (25% of this pass)")
        status.feed("Predicting part 3 of 5 ...\n")
        self.assertEqual(status.phase, "Model 3/5; starting inference")

    def test_localization_is_separate_from_main_inference(self):
        status = TaskLogProgress()
        status.feed("Generating rough segmentation for cropping...\n100%|###| 8/8\rPredicted in 2s\n")
        status.feed("cropping from (100, 100, 100) to (50, 50, 50)\nResampling...\n")
        self.assertEqual(status.phase, "Resampling input to model spacing")
        status.feed("Predicting...\n50%|###| 5/10\r")
        self.assertEqual(status.phase, "inference windows 5/10 (50% of this pass)")
        status.feed("Predicted in 10s\nResampling...\n")
        self.assertEqual(status.phase, "Restoring input resolution")
        status.feed("Saving segmentations...\n")
        self.assertEqual(status.phase, "Saving segmentation files")

    def test_unknown_output_does_not_replace_status_or_grow_buffer(self):
        status = TaskLogProgress()
        status.feed("Resampling...\n/private/image/path.nii.gz\n")
        self.assertEqual(status.phase, "Resampling input to model spacing")
        status.feed("x" * 100000)
        self.assertLessEqual(len(status.pending), 4096)

    def test_invalid_counts_are_ignored(self):
        status = TaskLogProgress()
        initial = status.phase
        status.feed("150%|###| 15/10\r50%|###| 0/0\r")
        self.assertEqual(status.phase, initial)

    def test_elapsed_time(self):
        self.assertEqual(elapsed_text(65.9), "1m 05s")
        self.assertEqual(elapsed_text(3661), "1h 01m 01s")

    def test_api_bundle_contains_progress_before_consumers(self):
        api_path = Path(__file__).resolve().parents[1] / "api" / "index.py"
        tree = ast.parse(api_path.read_text(encoding="utf-8"))
        selected = [node for node in tree.body
                    if (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ("PIPELINE_MODULES", "CT_ENHANCEMENT_TARGETS") for t in node.targets))
                    or (isinstance(node, ast.FunctionDef) and node.name in ("build_pipeline_script", "build_ct_enhancement_script"))]
        namespace = {"Path": Path, "json": json, "__file__": str(api_path)}
        exec(compile(ast.Module(body=selected, type_ignores=[]), str(api_path), "exec"), namespace)
        order = namespace["PIPELINE_MODULES"]
        self.assertLess(order.index("progress"), order.index("totalsegmentator"))
        self.assertLess(order.index("air_fat"), order.index("partition"))
        for mode in (0, 1):
            for target in ("original", "2.5", "1", "0.5"):
                for speed in ("normal", "fast", "fastest"):
                    for higher_order in (False, True):
                        script = namespace["build_pipeline_script"](mode, target, speed, higher_order)
                        ast.parse(script)
                        self.assertIn("class TaskLogProgress", script)
                        self.assertIn("run_pipeline(outer_body=%d, target=%r, speed=%r, higher_order_resampling=%r)" % (mode, target, speed, higher_order), script)
        with self.assertRaises(ValueError):
            namespace["build_pipeline_script"](0, "3")
        with self.assertRaises(ValueError):
            namespace["build_pipeline_script"](0, speed="turbo")
        with self.assertRaises(ValueError):
            namespace["build_pipeline_script"](0, higher_order_resampling="false")
        self.assertTrue(namespace["build_pipeline_script"](0).endswith("run_pipeline(outer_body=0, target='original', speed='normal', higher_order_resampling=False)\n"))
        enhancement = namespace["build_ct_enhancement_script"]()
        ast.parse(enhancement)
        self.assertIn("No interpolation was requested or performed", enhancement)
        self.assertNotIn("run_ct_interpolation", enhancement)
        for target in ("1", "0.5"):
            enhancement = namespace["build_ct_enhancement_script"](target)
            ast.parse(enhancement)
            self.assertIn("run_ct_interpolation", enhancement)


if __name__ == "__main__":
    unittest.main()
