"""UI delivery, default parity and extension artifact integrity without Slicer."""
import ast
import asyncio
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from api.configuration import backend_defaults
from test_post_api import app, http

ROOT = Path(__file__).resolve().parents[1]


class UiTests(unittest.TestCase):
    def test_standalone_entry_defaults_match_api(self):
        tree = ast.parse((ROOT / "tools/SolidBody.py").read_text())
        constants = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
                     if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)}
        defaults = backend_defaults()
        for field, constant in {"outer_body": "OUTER_BODY_MODE", "target": "TARGET",
                                "speed": "SPEED", "higher_order_resampling": "HIGHER_ORDER_RESAMPLING"}.items():
            self.assertEqual(defaults[field], constants[constant])

    @unittest.skipIf(app is None, "FastAPI is required")
    def test_public_ui_embeds_current_metadata(self):
        with patch.dict(os.environ, {"SOLIDBODY_API_TOKEN": "unit-test-token"}):
            status, headers, code = asyncio.run(http("GET", "/ui", token=None))
        self.assertEqual(status, 200)
        self.assertEqual(headers[b"cache-control"], b"no-store")
        tree = ast.parse(code)
        assignment = next(n for n in tree.body if isinstance(n, ast.Assign)
                          and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "METADATA")
        metadata = json.loads(ast.literal_eval(assignment.value.args[0]))
        fields = metadata["configuration_schema"]["properties"]
        self.assertEqual({k: v["default"] for k, v in fields.items()}, backend_defaults())
        # Exercise the actual panel value reader with lightweight widget doubles.
        panel = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Panel")
        values = next(n for n in panel.body if isinstance(n, ast.FunctionDef) and n.name == "values")
        namespace = {"json": json, "METADATA": metadata}
        exec(compile(ast.Module(body=[values], type_ignores=[]), "<UI values>", "exec"), namespace)
        controls = {}
        for name, field in fields.items():
            value = field["default"]
            controls[name] = SimpleNamespace(currentIndex=field.get("enum", [value]).index(value),
                checked=value, text=value if field["type"] == "string" else json.dumps(value))
        self.assertEqual(namespace["values"](SimpleNamespace(fields=controls)), backend_defaults())
        controls["HU_MIN"].text = "0"
        controls["AIR_MIN_ISLAND_VOXELS"].text = "0"
        result = namespace["values"](SimpleNamespace(fields=controls))
        self.assertEqual(result["HU_MIN"], 0)
        self.assertEqual(result["AIR_MIN_ISLAND_VOXELS"], 0)
        self.assertIsNone(result["BONE_POSTERIOR_CUT_RAS_Y_MM"])
        self.assertIs(result["higher_order_resampling"], False)

    def test_extension_rejects_changed_artifact_before_execution(self):
        source = ROOT / "extension/Gen3DModel/Gen3DModel.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "execute_artifact")
        namespace = {"hashlib": hashlib}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "<loader>", "exec"), namespace)
        script = "raise AssertionError('must not execute')"
        artifact = {"media_type": "text/x-python", "encoding": "utf-8", "script": script,
                    "byte_length": len(script.encode()), "sha256": "0" * 64}
        with self.assertRaises(ValueError):
            namespace["execute_artifact"]({"artifact": artifact})


    def test_rejected_request_does_not_prompt_for_key(self):
        import queue
        path = ROOT / "extension/Gen3DModel/Gen3DModel.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        error = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "AuthenticationError")
        widget = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Gen3DModelWidget")
        poll = next(n for n in widget.body if isinstance(n, ast.FunctionDef) and n.name == "poll")
        prompts = []
        namespace = {"slicer": SimpleNamespace(util=SimpleNamespace(errorDisplay=lambda message: None)), "queue": queue, "qt": SimpleNamespace(QLineEdit=SimpleNamespace(Password=2),
            QInputDialog=SimpleNamespace(getText=lambda *args: prompts.append(args) or "replacement-key"))}
        exec(compile(ast.Module(body=[error, poll], type_ignores=[]), "<auth retry>", "exec"), namespace)
        panel = SimpleNamespace(setEnabled=lambda value: None, status=SimpleNamespace(text=""))
        state = SimpleNamespace(results=queue.Queue(), pending=lambda value: self.fail("Rejected artifact executed"),
            cancelButton=SimpleNamespace(enabled=True), loadButton=SimpleNamespace(enabled=False),
            runButton=SimpleNamespace(enabled=False), token=SimpleNamespace(text="rejected-key"),
            panel=panel, parent=None, status=SimpleNamespace(text=""))
        state.results.put((False, namespace["AuthenticationError"]("Rejected")))
        namespace["poll"](state)
        self.assertEqual(len(prompts), 0)
        self.assertEqual(state.token.text, "rejected-key")
        self.assertTrue(state.runButton.enabled)
        self.assertIsNone(state.pending)
