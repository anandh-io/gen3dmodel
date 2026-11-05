"""POST transport, registry and generated import binding tests without inference."""

import ast
import asyncio
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

from api.artifacts import artifact, build_configured_script
from api.configuration import (ConfigurationInvalid, SCHEMA_REVISION, SCHEMA_VERSION,
                               backend_defaults, configuration_hash, metadata,
                               resolve_configuration)

ROOT = Path(__file__).resolve().parents[1]
API_TREE = ast.parse((ROOT / "api/index.py").read_text(encoding="utf-8"))
ORDER = next(ast.literal_eval(n.value) for n in API_TREE.body if isinstance(n, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == "PIPELINE_MODULES" for t in n.targets))
try:
    from api.index import app
except ModuleNotFoundError as exc:
    if exc.name != "fastapi":
        raise
    app = None


async def http(method, path, body=b"", token="unit-test-token", content_type="application/json", authorization=None):
    """Exercise the actual ASGI application; no external HTTP client required."""
    headers = []
    if authorization is not None:
        headers.append((b"authorization", authorization.encode()))
    elif token is not None:
        headers.append((b"authorization", ("Bearer " + token).encode()))
    if content_type:
        headers.append((b"content-type", content_type.encode()))
    route, _, query = path.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
             "method": method, "scheme": "https", "path": route, "raw_path": route.encode(),
             "query_string": query.encode(), "root_path": "", "headers": headers,
             "client": ("127.0.0.1", 1234), "server": ("testserver", 443)}
    sent = False
    messages = []

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        await asyncio.Event().wait()

    async def send(message):
        messages.append(message)

    await asyncio.wait_for(app(scope, receive, send), timeout=20)
    start = next(m for m in messages if m["type"] == "http.response.start")
    raw = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    headers = dict(start["headers"])
    return start["status"], headers, json.loads(raw) if b"application/json" in headers.get(b"content-type", b"") else raw if b"application/zip" in headers.get(b"content-type", b"") else raw.decode()


class RegistryTests(unittest.TestCase):
    def test_defaults_are_source_derived_and_metadata_is_a_copy(self):
        defaults = backend_defaults()
        self.assertEqual(len(defaults), 22)
        self.assertEqual(defaults["outer_body"], 0)
        self.assertFalse(defaults["higher_order_resampling"])
        self.assertEqual(defaults["AIR_MIN_ISLAND_VOXELS"], 1000)
        self.assertEqual(resolve_configuration({}), defaults)
        self.assertEqual(resolve_configuration({"configuration": defaults}), defaults)
        schema = metadata()["configuration_schema"]
        self.assertEqual({k: v["default"] for k, v in schema["properties"].items()}, defaults)
        schema["properties"]["VOXEL_CLASS_PRIORITY"]["default"].clear()
        self.assertEqual(len(backend_defaults()["VOXEL_CLASS_PRIORITY"]), 15)

    def test_documented_defaults_metadata_and_examples_match_registry(self):
        docs = ROOT / "docs/gen3dmodel-api"
        self.assertEqual(json.loads((docs / "defaults.json").read_text(encoding="utf-8")), backend_defaults())
        self.assertEqual(json.loads((docs / "configuration-metadata.json").read_text(encoding="utf-8")), metadata())
        for name in ("request-default.json", "request-partial.json", "request-full.json"):
            self.assertEqual(len(resolve_configuration(json.loads((docs / name).read_text(encoding="utf-8")))), 22)

    def test_false_zero_empty_null_and_priority_replacement(self):
        priority = backend_defaults()["VOXEL_CLASS_PRIORITY"]
        priority[1], priority[2] = priority[2], priority[1]
        config = resolve_configuration({"configuration": {"higher_order_resampling": False,
            "HU_MIN": 0, "SEGMENTATION_NAME": "", "AIR_MIN_ISLAND_VOXELS": 0,
            "BONE_POSTERIOR_CUT_RAS_Y_MM": None, "VOXEL_CLASS_PRIORITY": priority}})
        self.assertEqual(config["SEGMENTATION_NAME"], "")
        self.assertEqual(config["HU_MIN"], 0)
        self.assertEqual(config["VOXEL_CLASS_PRIORITY"], priority)
        self.assertIsNone(config["BONE_POSTERIOR_CUT_RAS_Y_MM"])
        self.assertFalse(config["higher_order_resampling"])

    def test_rejects_invalid_types_envelopes_constraints_and_paths(self):
        priority = backend_defaults()["VOXEL_CLASS_PRIORITY"]
        bad_priorities = [[], priority[:-1], priority + ["Bone"], list(reversed(priority)),
                          priority[:1] + ["Unknown"] + priority[2:], [dict()] + priority[1:]]
        cases = [None, [], {"settings": {}}, {"schema_version": None}, {"schema_version": "2"},
                 {"configuration": None}, {"configuration": []}]
        invalid = {"SKIN_LAYER_VOXELS": [0, True, 1.0, "1", None],
                   "AIR_MIN_ISLAND_VOXELS": [-1, 0.5, False], "target": ["2", 1],
                   "speed": ["turbo"], "outer_body": [True, 2, "0"],
                   "higher_order_resampling": ["false", 0, None], "HU_MIN": [-240.5],
                   "AIR_MAX_HU": [float("nan"), float("inf"), True, "-150"],
                   "BONE_POSTERIOR_CUT_RAS_Y_MM": [True, "none"],
                   "SKIN_OPENING_CLOSE_RADIUS_MM": [-1], "BONE_TOTALSEG_DEVICE": ["cuda"],
                   "SEGMENTATION_NAME": ["C:\\patient\\ct", "/patient/ct"],
                   "VOXEL_CLASS_PRIORITY": bad_priorities, "UNKNOWN": [0]}
        cases.extend({"configuration": {name: value}} for name, values in invalid.items() for value in values)
        for body in cases:
            with self.subTest(body=body), self.assertRaises(ConfigurationInvalid):
                resolve_configuration(body)

    def test_does_not_invent_numeric_bounds(self):
        result = resolve_configuration({"configuration": {"AIR_MAX_HU": 9999,
            "AIR_PADDING_MM": -1, "BONE_SMOOTHING_KERNEL_MM": -1}})
        self.assertEqual(result["AIR_PADDING_MM"], -1)

    def test_configuration_identity_and_concurrent_request_isolation(self):
        before = backend_defaults()

        def build(i):
            effective = resolve_configuration({"configuration": {"HU_MIN": i}})
            script = build_configured_script(effective, ORDER)
            return effective, script

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(build, range(12)))
        self.assertEqual([c["HU_MIN"] for c, s in results], list(range(12)))
        self.assertEqual(len({configuration_hash(c) for c, s in results}), 12)
        self.assertEqual(len({s for c, s in results}), 12)
        self.assertEqual(backend_defaults(), before)
        self.assertEqual(metadata()["schema_revision"], SCHEMA_REVISION)

    def test_every_override_binds_before_actual_consumer_imports(self):
        defaults = backend_defaults()
        overrides = {"target": "1", "speed": "fastest", "outer_body": 1,
            "higher_order_resampling": True, "HU_MIN": -300, "POSTERIOR_CUT_DEPTH_MM": 120.5,
            "OPENING_MM": 2.5, "CLOSING_MM": 6.5, "GAUSSIAN_SIGMA_MM": 1.5,
            "SKIN_LAYER_VOXELS": 2, "SKIN_OPENING_CLOSE_RADIUS_MM": 8.5,
            "BONE_TOTALSEG_DEVICE": "cpu", "BONE_SMOOTHING_KERNEL_MM": 1.5,
            "BONE_POSTERIOR_CUT_RAS_Y_MM": -100.5, "AIR_PADDING_MM": 1.5,
            "AIR_LENGTH_FROM_TOP_MM": 250.5, "AIR_MAX_HU": -200.5,
            "AIR_OPENING_CLOSE_MM": 9.5, "AIR_MIN_ISLAND_VOXELS": 200,
            "TS_CPU_ONLY": True, "SEGMENTATION_NAME": "Custom_'\nUnicode_眼",
            "VOXEL_CLASS_PRIORITY": defaults["VOXEL_CLASS_PRIORITY"][:1]
                + list(reversed(defaults["VOXEL_CLASS_PRIORITY"][1:-1])) + ["Fat"]}
        self.assertEqual(set(overrides), set(defaults))
        effective = resolve_configuration({"configuration": overrides})
        script = build_configured_script(effective, ORDER)
        tree = ast.parse(script)
        source_node = next(n for n in tree.body if isinstance(n, ast.Assign)
                           and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "_sources")
        sources = ast.literal_eval(source_node.value)
        captured = {}
        capture_module = ModuleType("_gen3dmodel_test_capture")
        capture_module.capture = lambda name, value: captured.__setitem__(name, value)
        for name in ORDER:
            if name == "config":
                continue
            # Use the actual consumers' config import declarations; replace only
            # Slicer/image/inference work with a recorder, preserving load order.
            actual = ast.parse(sources[name])
            imports = [n for n in actual.body if isinstance(n, ast.ImportFrom) and n.level == 1 and n.module == "config"]
            names = [alias.asname or alias.name for n in imports for alias in n.names]
            stub = "\n".join(ast.unparse(n) for n in imports)
            stub += "\nfrom _gen3dmodel_test_capture import capture\n"
            stub += "capture(" + repr(name) + ", {k: globals()[k] for k in " + repr(names) + "})\n"
            if name == "pipeline":
                stub += "def run_pipeline(**kwargs):\n    capture('arguments', kwargs)\n"
            sources[name] = stub
        source_node.value = ast.parse(repr(sources), mode="eval").body
        ast.fix_missing_locations(tree)
        with patch.dict(sys.modules, {capture_module.__name__: capture_module}):
            exec(compile(tree, "configured-artifact", "exec"), {})
        public = {k: effective[k] for k in ("outer_body", "target", "speed", "higher_order_resampling")}
        self.assertEqual(captured.pop("arguments"), public)
        seen = set(public)
        for bindings in captured.values():
            for key, value in bindings.items():
                if key in effective:
                    self.assertEqual(value, effective[key], key)
                    seen.add(key)
                elif key == "CONFIGURATION_IDENTITY":
                    self.assertEqual(value, configuration_hash(effective))
        self.assertEqual(seen, set(effective))
        self.assertFalse(any(k.startswith("solidbody_pipeline_run_") for k in sys.modules))
        self.assertEqual(backend_defaults(), defaults)

    def test_artifact_hashes_exact_utf8_bytes(self):
        result = artifact("print('眼')\n")
        raw = result["script"].encode("utf-8")
        self.assertEqual(result["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["byte_length"], len(raw))

    def test_resume_filters_by_effective_configuration_identity(self):
        tree = ast.parse((ROOT / "solidbody_pipeline/pipeline.py").read_text(encoding="utf-8"))
        run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_pipeline")
        selection = next(n for n in run.body if isinstance(n, ast.Assign)
                         and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "matching_segmentations")
        code = compile(ast.Module(body=[selection], type_ignores=[]), "resume-selection", "exec")
        from types import SimpleNamespace
        defaults = backend_defaults()
        first_hash = configuration_hash(defaults)
        changed_hash = configuration_hash(resolve_configuration({"configuration": {"HU_MIN": -300}}))

        class Node:
            def __init__(self, identity):
                self.attrs = {"SolidBody.InputVolumeID": "ct", "SolidBody.PipelineVersion": "v",
                    "SolidBody.SkinLayerVoxels": "1", "SolidBody.SkinCloseRadiusMm": "10.0",
                    "SolidBody.OuterBodyMode": "manual", "SolidBody.ConfigurationIdentity": identity}

            def GetAttribute(self, key):
                return self.attrs.get(key)

            def GetSegmentation(self):
                return SimpleNamespace(GetSegmentIdBySegmentName=lambda name: "id")

        nodes = [Node(first_hash), Node(changed_hash), Node(None)]
        for identity, expected in ((first_hash, nodes[0]), (changed_hash, nodes[1]), (None, nodes[2])):
            ns = {**defaults, "CONFIGURATION_IDENTITY": identity, "BODY_NAME": "Body",
                  "REMOVED_NAME": "RemovedBed_support", "volume": SimpleNamespace(GetID=lambda: "ct"),
                  "pipeline_version": "v", "outer_body_mode": "manual", "json": json,
                  "slicer": SimpleNamespace(util=SimpleNamespace(getNodesByClass=lambda kind: nodes))}
            exec(code, ns)
            self.assertEqual(ns["matching_segmentations"], [expected])


@unittest.skipIf(app is None, "FastAPI required; run with backend Python")
class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {"SOLIDBODY_API_TOKEN": "unit-test-token"})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def request(self, method="POST", path="/pipeline", body=b"", **kwargs):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        return asyncio.run(http(method, path, body, **kwargs))

    def test_omitted_empty_and_partial_bodies(self):
        for body in (b"", {}, {"configuration": {}}, {"schema_version": SCHEMA_VERSION}):
            status, headers, data = self.request(body=body)
            self.assertEqual(status, 200)
            self.assertIn(b"application/json", headers[b"content-type"])
            self.assertEqual(data["effective_configuration"], backend_defaults())
            self.assertEqual(data["schema_version"], SCHEMA_VERSION)
            self.assertEqual(len(data["request_id"]), 36)
            self.assertEqual(data["artifact"], artifact(data["artifact"]["script"]))
        status, _, data = self.request(body={"configuration": {"outer_body": 1, "higher_order_resampling": True}})
        self.assertEqual(status, 200)
        self.assertEqual(data["effective_configuration"]["outer_body"], 1)
        self.assertEqual(data["effective_configuration"]["HU_MIN"], -240)

    def test_authenticated_metadata_defaults_and_unknown_pipeline(self):
        status, _, data = self.request("GET", "/api/config/schema?pipeline_id=solidbody")
        self.assertEqual(status, 200)
        self.assertEqual(data, metadata())
        self.assertEqual(self.request("GET", "/api/config/schema?pipeline_id=other")[0], 404)

    def test_full_typed_body_and_openapi_request_schema(self):
        full = backend_defaults()
        full.update({"HU_MIN": 0, "TS_CPU_ONLY": True, "AIR_MIN_ISLAND_VOXELS": 0,
                     "SEGMENTATION_NAME": "", "BONE_POSTERIOR_CUT_RAS_Y_MM": 0})
        status, _, data = self.request(body={"configuration": full})
        self.assertEqual(status, 200)
        self.assertEqual(data["effective_configuration"], full)
        self.assertIs(type(data["effective_configuration"]["BONE_POSTERIOR_CUT_RAS_Y_MM"]), float)
        self.assertNotIn("unit-test-token", data["artifact"]["script"])
        status, _, spec = self.request("GET", "/openapi.json")
        self.assertEqual(status, 200)
        request_body = spec["paths"]["/pipeline"]["post"]["requestBody"]
        self.assertFalse(request_body["required"])
        self.assertEqual(set(request_body["content"]["application/json"]["schema"]["properties"]["configuration"]["properties"]), set(full))

    def test_auth_is_required_before_body_parsing(self):
        for method, path in (("POST", "/pipeline"), ("GET", "/api/config/schema")):
            for token in (None, "incorrect", "unit-test-token眼"):
                status, headers, data = self.request(method, path, b"{", token=token)
                self.assertEqual(status, 401)
                self.assertEqual(headers[b"www-authenticate"], b"Bearer")
                self.assertIn("error", data)

    def test_validation_and_json_errors_are_safe_and_structured(self):
        for body in ({"configuration": {"SKIN_LAYER_VOXELS": 0}}, {"configuration": {"other": 1}},
                     {"schema_version": "2"}, {"configuration": {"HU_MIN": None}}):
            status, _, data = self.request(body=body)
            self.assertEqual(status, 422)
            self.assertEqual(data["error"]["code"], "CONFIGURATION_INVALID")
            self.assertTrue(data["error"]["fields"][0]["path"].startswith("/"))
        for raw in (b"{", b'{"configuration":{},"configuration":{}}', b'{"configuration":{"AIR_MAX_HU":NaN}}', b"\xff"):
            status, _, data = self.request(body=raw)
            self.assertEqual(status, 400)
            self.assertEqual(data["error"]["code"], "MALFORMED_JSON")
        self.assertEqual(self.request(body=b"null")[0], 422)
        self.assertEqual(self.request(body=b"{}", content_type="text/plain")[0], 415)
        self.assertEqual(self.request(body=b" " * (1024 * 1024 + 1))[0], 413)

    def test_missing_environment_secret_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.request()[0], 503)
            self.assertEqual(self.request(token=None)[0], 401)

    def test_generation_failures_do_not_leak_sensitive_detail(self):
        with patch("api.index.build_configured_script", side_effect=OSError("secret patient path")):
            status, _, data = self.request()
        self.assertEqual(status, 500)
        self.assertNotIn("secret patient path", json.dumps(data))

    def test_legacy_get_contract_and_authentication(self):
        status, headers, script = self.request("GET", "/pipeline?target=original&speed=normal&outer_body=1&higher_order_resampling=true")
        self.assertEqual(status, 200)
        self.assertIn(b"text/plain", headers[b"content-type"])
        self.assertTrue(script.endswith("run_pipeline(outer_body=1, target='original', speed='normal', higher_order_resampling=True)\n"))
        self.assertEqual(self.request("GET", "/pipeline?target=invalid")[0], 422)
        status, headers, data = self.request("GET", "/pipeline", token=None)
        self.assertEqual(status, 401)
        self.assertEqual(data, {"detail": "Invalid or missing bearer token"})
        self.assertEqual(headers[b"www-authenticate"], b"Bearer")
        status, headers, script = self.request("GET", "/ct-enhancement?target=original")
        self.assertEqual(status, 200)
        self.assertIn("No interpolation was requested", script)
        self.assertEqual(self.request("GET", "/ct-enhancement", token="wrong")[0], 401)


if __name__ == "__main__":
    unittest.main()
