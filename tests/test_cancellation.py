"""Cancellation must escape recovery handlers and reap the owned CLI."""
import ast
import codecs
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from solidbody_pipeline.progress import PipelineCancellation, PipelineCancelled, TaskLogProgress, stop_process_tree


class CancellationTests(unittest.TestCase):
    def test_cancel_survives_stage_error_handlers(self):
        token = PipelineCancellation()
        token.check()
        token.cancel()
        with self.assertRaises(PipelineCancelled):
            try:
                token.check()
            except Exception:
                self.fail("A stage handler swallowed cancellation")

    def test_close_during_inference_reaps_child_without_following_stage(self):
        # Execute the actual CLI runner's polling/cleanup block using a harmless
        # sleeping child instead of a model. A processed close event cancels it.
        path = Path(__file__).resolve().parents[1] / "solidbody_pipeline/totalsegmentator.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        runner = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_run_cli_task")
        block = next(n for n in runner.body if isinstance(n, ast.Try) and n.finalbody
                     and "stop_process_tree" in ast.unparse(n.finalbody[0]))
        token = PipelineCancellation()
        def update(*args):
            token.cancel()
            token.check()
        update.check_cancelled = token.check
        with tempfile.TemporaryDirectory() as directory:
            namespace = dict(subprocess=subprocess, os=os, codecs=codecs, time=time,
                command=[sys.executable, "-c", "import time; time.sleep(60)"],
                log_path=str(Path(directory)/"inference.log"), child_environment=os.environ.copy(),
                log_progress=TaskLogProgress(), last_progress_refresh=0,
                update_progress=update, task_name="test", process=None,
                slicer=SimpleNamespace(app=SimpleNamespace(processEvents=token.cancel)),
                stop_process_tree=stop_process_tree)
            started = time.monotonic()
            with self.assertRaises(PipelineCancelled):
                exec(compile(ast.Module(body=[block], type_ignores=[]), "<CLI cancellation>", "exec"), namespace)
            self.assertIsNotNone(namespace["process"].poll())
            self.assertLess(time.monotonic()-started, 15)
