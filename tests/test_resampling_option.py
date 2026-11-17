"""Verify CLI option construction and cache separation without inference."""

import ast
import json
import os
from pathlib import Path
import tempfile
import unittest


class ResamplingOptionTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "solidbody_pipeline" / "totalsegmentator.py"
        self.tree = ast.parse(path.read_text(encoding="utf-8"))

    def test_cli_flags_match_requested_resampling_and_quality(self):
        function = next(n for n in self.tree.body if isinstance(n, ast.FunctionDef) and n.name == "_run_cli_task")
        statements = []
        for node in function.body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "command" for t in node.targets):
                statements.append(node)
            elif isinstance(node, ast.If) and isinstance(node.test, (ast.Compare, ast.Name)):
                if (isinstance(node.test, ast.Name) and node.test.id == "higher_order_resampling"
                    or isinstance(node.test, ast.Compare) and isinstance(node.test.left, ast.Name) and node.test.left.id == "quality"):
                    statements.append(node)
        code = compile(ast.Module(body=statements, type_ignores=[]), "cli_flags", "exec")
        for enabled in (False, True):
            for quality, flag in (("normal", None), ("fast", "--fast"), ("faster", "--fastest")):
                ns = dict(python_slicer="PythonSlicer", total_segmentator="TotalSegmentator", input_path="input.nii.gz",
                          task_output_dir="output", task_name="total", _THREADS_RESAMPLE=1, _THREADS_SAVING=1,
                          cpu=False, quality=quality, higher_order_resampling=enabled)
                exec(code, ns)
                self.assertEqual("--higher_order_resampling" in ns["command"], enabled)
                if flag:
                    self.assertIn(flag, ns["command"])

    def test_cache_rejects_predictions_from_other_resampling_setting(self):
        function = next(n for n in self.tree.body if isinstance(n, ast.FunctionDef) and n.name == "_task_cache_directory")
        ns = dict(os=os, json=json, _OPTIONAL_MISSING_LABELS={}, _audit_output_directory=lambda *args: {"complete": True, "zero_voxel": []})
        exec(compile(ast.Module(body=[function], type_ignores=[]), "cache", "exec"), ns)
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as root:
            task = Path(root) / "total"
            task.mkdir()
            manifest = dict(completed=True, exit_code=0, expected=["brain"], versions={}, settings={"higher_order_resampling": False})
            (task / "task_audit.json").write_text(json.dumps(manifest), encoding="utf-8")
            args = (root, "total", ["brain"], (2, 2, 2), None, {})
            self.assertIsNotNone(ns["_task_cache_directory"](*args, {"higher_order_resampling": False})[0])
            self.assertEqual(ns["_task_cache_directory"](*args, {"higher_order_resampling": True}), (None, None))

    def test_cache_rejects_other_effective_configuration_identity(self):
        function = next(n for n in self.tree.body if isinstance(n, ast.FunctionDef) and n.name == "_task_cache_directory")
        ns = dict(os=os, json=json, _OPTIONAL_MISSING_LABELS={}, _audit_output_directory=lambda *args: {"complete": True, "zero_voxel": []})
        exec(compile(ast.Module(body=[function], type_ignores=[]), "cache", "exec"), ns)
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as root:
            task = Path(root) / "total"
            task.mkdir()
            manifest = dict(exit_code=0, expected=["brain"], versions={}, settings={"configuration_identity": "first"})
            (task / "task_audit.json").write_text(json.dumps(manifest), encoding="utf-8")
            args = (root, "total", ["brain"], (2, 2, 2), None, {})
            self.assertIsNotNone(ns["_task_cache_directory"](*args, {"configuration_identity": "first"})[0])
            self.assertEqual(ns["_task_cache_directory"](*args, {"configuration_identity": "changed"}), (None, None))
            # Also check the real CLI settings construction includes the identity.
            runner = next(n for n in self.tree.body if isinstance(n, ast.FunctionDef) and n.name == "_run_cli_task")
            identity_if = next(n for n in runner.body if isinstance(n, ast.If)
                               and "CONFIGURATION_IDENTITY" in ast.unparse(n.test))
            setting_code = compile(ast.Module(body=[identity_if], type_ignores=[]), "cache-identity", "exec")
            for identity in (None, "first", "changed"):
                scope = {"CONFIGURATION_IDENTITY": identity, "settings": {}}
                exec(setting_code, scope)
                self.assertEqual(scope["settings"], {} if identity is None else {"configuration_identity": identity})

    def test_cache_rechecks_nonempty_policy_without_repeating_successful_inference(self):
        function = next(n for n in self.tree.body if isinstance(n, ast.FunctionDef) and n.name == "_task_cache_directory")
        current_audit = {"complete": True, "zero_voxel": ["zygomatic_arch_left"]}
        ns = dict(os=os, json=json, _OPTIONAL_MISSING_LABELS={}, _audit_output_directory=lambda *args: dict(current_audit))
        exec(compile(ast.Module(body=[function], type_ignores=[]), "cache", "exec"), ns)
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as root:
            task = Path(root) / "headneck_bones_vessels"
            task.mkdir()
            expected = ["zygomatic_arch_left", "internal_jugular_vein_left"]
            settings = {"quality": "normal", "required_nonzero_labels": expected}
            manifest = dict(completed=False, exit_code=0, expected=expected, versions={}, settings=settings)
            path = task / "task_audit.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            args = (root, task.name, expected, (2, 2, 2), None, {})
            revised = dict(settings, required_nonzero_labels=["internal_jugular_vein_left"])
            cache_dir, audit = ns["_task_cache_directory"](*args, revised)
            self.assertEqual(cache_dir, str(task))
            self.assertTrue(audit["completed"])
            self.assertEqual(audit["required_zero_voxel"], [])
            # The empty component remains visible in the audit.
            self.assertEqual(audit["zero_voxel"], ["zygomatic_arch_left"])
            self.assertEqual(ns["_task_cache_directory"](*args, settings), (None, None))
            current_audit["complete"] = False
            self.assertEqual(ns["_task_cache_directory"](*args, revised), (None, None))
            current_audit["complete"] = True
            manifest["exit_code"] = 1
            path.write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(ns["_task_cache_directory"](*args, revised), (None, None))


if __name__ == "__main__":
    unittest.main()
