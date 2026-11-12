"""Exercise the actual optional-stage control flow without running inference."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest


class AirFatChoiceTests(unittest.TestCase):
    def run_choices(self, answers, air_complete=False, fat_complete=False):
        tree = ast.parse((Path(__file__).resolve().parents[1] / "solidbody_pipeline/pipeline.py").read_text())
        choice = next(node for node in ast.walk(tree) if isinstance(node, ast.If)
                      and isinstance(node.test, ast.Name) and node.test.id == "internals_complete")
        calls, prompts = [], []
        replies = iter(answers)
        def confirm(message, title):
            prompts.append(message)
            return next(replies)
        state = {"failed": False, "air_skipped": False, "fat_skipped": False}
        namespace = dict(internals_complete=True, air_is_present=air_complete, fat_is_present=fat_complete,
            extraction_state=state, updateProgress=lambda *args, **kwargs: None,
            cancellation=SimpleNamespace(check=lambda: None),
            slicer=SimpleNamespace(util=SimpleNamespace(confirmYesNoDisplay=confirm)),
            create_internal_air=lambda: calls.append("Air"), fill_remaining_as_fat=lambda: calls.append("Fat"))
        exec(compile(ast.Module(body=[choice], type_ignores=[]), "<actual optional stages>", "exec"), namespace)
        return calls, prompts, state

    def test_air_only_does_not_fill_fat(self):
        calls, prompts, state = self.run_choices([True, False])
        self.assertEqual(calls, ["Air"])
        self.assertEqual(len(prompts), 2)
        self.assertTrue(state["fat_skipped"])
        self.assertFalse(state["air_skipped"])

    def test_both_run_in_order(self):
        self.assertEqual(self.run_choices([True, True])[0], ["Air", "Fat"])

    def test_skip_air_can_still_choose_fat(self):
        self.assertEqual(self.run_choices([False, True])[0], ["Fat"])

    def test_skip_both(self):
        self.assertEqual(self.run_choices([False, False])[0], [])

    def test_resume_air_only_prompts_for_fat(self):
        calls, prompts, state = self.run_choices([True], air_complete=True)
        self.assertEqual(calls, ["Fat"])
        self.assertEqual(len(prompts), 1)

    def test_completed_stages_are_reused(self):
        self.assertEqual(self.run_choices([], air_complete=True, fat_complete=True)[0], [])
