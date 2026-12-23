"""Authoritative, Slicer-independent configuration registry for Gen3DModel."""

import ast
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

SCHEMA_VERSION = "1.0.0"
ROOT = Path(__file__).resolve().parents[1]


def _source_defaults():
    tree = ast.parse((ROOT / "solidbody_pipeline/config.py").read_text(encoding="utf-8"))
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            try:
                values[node.targets[0].id] = ast.literal_eval(node.value)
            except (ValueError, TypeError):
                pass
    pipeline = ast.parse((ROOT / "solidbody_pipeline/pipeline.py").read_text(encoding="utf-8"))
    run = next(n for n in pipeline.body if isinstance(n, ast.FunctionDef) and n.name == "run_pipeline")
    values.update({arg.arg: ast.literal_eval(default) for arg, default in zip(run.args.args[-len(run.args.defaults):], run.args.defaults)})
    return values


_DEFAULTS = _source_defaults()
# Each entry is (JSON type, group, description, extra verified/proposed choices).
_DEFINITIONS = {
    "tasks": ("array", "input", "Selected output stages. Execution order is Body, optional GTV, Bone/specialist classes, tissues and Air + Trachea.", {"items": {"type": "string", "enum": ["body", "gtv", "bone", "tissues", "air"]}, "minItems": 1, "uniqueItems": True}),
    "target": ("string", "input", "Original/2.5 retains native CT; 1/0.5 selects an existing validated interpolated CT.", {"enum": ["original", "2.5", "1", "0.5"]}),
    "speed": ("string", "inference", "Total inference quality; specialist tasks stay normal.", {"enum": ["normal", "fast", "fastest"]}),
    "outer_body": ("integer", "body", "0: Auto-v1 (legacy manual); 2: Auto-v2 (joint smoothing, outward mm shell); 1: Model-v1 (TotalSegmentator).", {"enum": [0, 2, 1]}),
    "higher_order_resampling": ("boolean", "inference", "Higher-order TotalSegmentator reconstruction; does not change CT interpolation.", {}),
    "HU_MIN": ("integer", "body", "Manual body uses CT values greater than this HU threshold.", {}),
    "POSTERIOR_CUT_DEPTH_MM": ("number", "body", "Posterior cut depth from candidate minimum RAS Y, in mm.", {}),
    "AUTO_V2_JOINT_SMOOTHING": ("number", "body", "Auto-v2 Joint smoothing factor.", {"minimum": 0, "maximum": 1}),
    "AUTO_V2_DISPLAY_SMOOTHING": ("number", "skin", "Auto-v2 closed-surface display smoothing factor; does not alter the binary shell.", {"minimum": 0, "maximum": 1}),
    "HOLLOW_THICKNESS_MM": ("number", "skin", "Auto-v2 outward shell thickness in mm.", {"exclusiveMinimum": 0}),
    "OPENING_MM": ("number", "body", "Body opening kernel diameter in mm; Slicer effect validates applicability.", {}),
    "CLOSING_MM": ("number", "body", "Body closing kernel diameter in mm; Slicer effect validates applicability.", {}),
    "GAUSSIAN_SIGMA_MM": ("number", "body", "Body Gaussian standard deviation in mm.", {}),
    "SKIN_LAYER_VOXELS": ("integer", "skin", "Outward skin thickness in voxel layers.", {"minimum": 1}),
    "SKIN_OPENING_CLOSE_RADIUS_MM": ("number", "skin", "External-envelope opening closure radius in mm.", {"minimum": 0}),
    "BONE_TOTALSEG_DEVICE": ("string", "bone", "Specialist inference device. API restricts choices to supported CPU/GPU branches.", {"enum": ["gpu", "cpu"]}),
    "BONE_TOOL": ("string", "bone", "Bone source: Skeleton library (MOOSE) or Core library (TotalSegmentator fallback).", {"enum": ["skeleton", "core"]}),
    "BONE_SMOOTHING_KERNEL_MM": ("number", "bone", "Retained for compatibility with saved settings. Bone smoothing is disabled.", {"deprecated": True}),
    "BONE_POSTERIOR_CUT_RAS_Y_MM": (["number", "null"], "bone", "Retained for compatibility with saved settings. Bone clipping is disabled.", {"deprecated": True}),
    "AIR_LATERAL_MARGIN_MM": ("number", "air", "Left/right clearance from the outer body in mm. Zero disables it.", {"minimum": 0}),
    "AIR_MAX_LATERAL_DISTANCE_MM": ("number", "air", "Half-width of the central left/right Air corridor around the trachea, in mm.", {"minimum": 1}),
    "AIR_PADDING_MM": ("number", "air", "Body-boundary clearance in mm; runtime clamps negative values to zero.", {}),
    "AIR_LENGTH_FROM_TOP_MM": ("number", "air", "Inferior air extent measured from superior body in mm.", {}),
    "AIR_MAX_HU": ("number", "air", "Maximum HU for air candidates.", {}),
    "AIR_OPENING_CLOSE_MM": ("number", "air", "Air opening closure radius in mm; negatives clamp to zero.", {}),
    "AIR_MIN_ISLAND_VOXELS": ("integer", "air", "Filter small connected regions in the combined airway while keeping each nonempty class. Zero disables the airway-specific filter.", {"minimum": 0}),
    "MIN_ISLAND_VOXELS": ("integer", "ownership", "Minimum island size for non-exempt segments. The last component is protected. Glands, named vessels, optic nerves and oesophagus are exempt. Zero disables this filter.", {"minimum": 0}),
    "TS_CPU_ONLY": ("boolean", "inference", "CPU-only flag for total inference; does not control specialists or AI body.", {}),
    "SEGMENTATION_NAME": ("string", "output", "Local output segmentation name prefix, not a filesystem path.", {}),
    "VOXEL_CLASS_PRIORITY": ("array", "ownership", "Every defined class exactly once, with Body first and Air last.", {"items": {"type": "string", "enum": _DEFAULTS["VOXEL_CLASS_PRIORITY"]}, "uniqueItems": True, "minItems": len(_DEFAULTS["VOXEL_CLASS_PRIORITY"]), "maxItems": len(_DEFAULTS["VOXEL_CLASS_PRIORITY"]), "prefixItems": [{"const": "Body"}] + [{} for _ in range(len(_DEFAULTS["VOXEL_CLASS_PRIORITY"]) - 2)] + [{"const": "Air"}]}),
}

_REGISTRY = {}
for _order, (_name, (_type, _group, _description, _rules)) in enumerate(_DEFINITIONS.items()):
    _field = {"type": _type, "default": deepcopy(_DEFAULTS[_name]), "title": _name.replace("_", " ").title(), "description": _description, **deepcopy(_rules), "x-ui": {"section": _group, "order": _order, "advanced": _name.isupper()}}
    if _name in ("HU_MIN", "POSTERIOR_CUT_DEPTH_MM"):
        _field["x-ui"]["enabledWhen"] = {"path": "/outer_body", "operator": "in", "value": [0, 2]}
    if _name in ("AUTO_V2_JOINT_SMOOTHING", "AUTO_V2_DISPLAY_SMOOTHING", "HOLLOW_THICKNESS_MM"):
        _field["x-ui"]["enabledWhen"] = {"path": "/outer_body", "operator": "eq", "value": 2}
    if _name in ("CLOSING_MM", "GAUSSIAN_SIGMA_MM", "SKIN_LAYER_VOXELS", "SKIN_OPENING_CLOSE_RADIUS_MM"):
        _field["x-ui"]["enabledWhen"] = {"path": "/outer_body", "operator": "in", "value": [0, 1]}
    _REGISTRY[_name] = _field


def configuration_schema():
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object", "additionalProperties": False, "properties": deepcopy(_REGISTRY)}


def request_schema():
    configuration = configuration_schema()
    configuration.pop("$schema")
    return {"type": "object", "additionalProperties": False, "properties": {
        "schema_version": {"type": "string", "const": SCHEMA_VERSION, "default": SCHEMA_VERSION},
        "configuration": configuration,
    }}


def backend_defaults():
    return {name: deepcopy(field["default"]) for name, field in _REGISTRY.items()}


def configuration_hash(configuration):
    return hashlib.sha256(json.dumps(configuration, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")).hexdigest()


SCHEMA_REVISION = configuration_hash(configuration_schema())


class ConfigurationInvalid(ValueError):
    def __init__(self, fields):
        self.fields = fields
        super().__init__("Configuration validation failed.")


def _pointer(value):
    return str(value).replace("~", "~0").replace("/", "~1")


def resolve_configuration(body):
    """Strict JSON types, absent-only defaults, no mutable shared request state."""
    errors = []

    def error(path, message):
        errors.append({"path": path, "message": message})

    if not isinstance(body, dict):
        raise ConfigurationInvalid([{"path": "", "message": "Request body must be an object."}])
    for key in body.keys() - {"schema_version", "configuration"}:
        error("/" + _pointer(key), "Unknown envelope field.")
    if "schema_version" in body and body["schema_version"] != SCHEMA_VERSION:
        error("/schema_version", "Unsupported schema version; expected " + SCHEMA_VERSION + ".")
    supplied = body.get("configuration", {})
    if not isinstance(supplied, dict):
        error("/configuration", "Must be an object.")
        raise ConfigurationInvalid(errors)
    result = backend_defaults()
    if type(supplied.get("outer_body")) is int and supplied["outer_body"] == 2:
        result.update(AUTO_V2_SCRIPT_DEFAULTS)
    for name, value in supplied.items():
        path = "/configuration/" + _pointer(name)
        if name not in _REGISTRY:
            error(path, "Unknown configuration field.")
            continue
        field = _REGISTRY[name]
        kinds = field["type"] if isinstance(field["type"], list) else [field["type"]]
        valid = ((value is None and "null" in kinds)
                 or (type(value) is bool and "boolean" in kinds)
                 or (type(value) is int and "integer" in kinds)
                 or (type(value) in (int, float) and "number" in kinds)
                 or (type(value) is str and "string" in kinds)
                 or (type(value) is list and "array" in kinds))
        if not valid:
            error(path, "Expected " + " or ".join(kinds) + ".")
            continue
        if type(value) in (int, float):
            try:
                finite = math.isfinite(value)
            except OverflowError:
                finite = False
            if not finite:
                error(path, "Must be a finite representable number.")
                continue
        if "enum" in field and value not in field["enum"]:
            error(path, "Must be one of the declared options.")
            continue
        if "minimum" in field and value < field["minimum"]:
            error(path, "Must be at least %s." % field["minimum"])
        if "maximum" in field and value > field["maximum"]:
            error(path, "Must be at most %s." % field["maximum"])
        if "exclusiveMinimum" in field and value <= field["exclusiveMinimum"]:
            error(path, "Must be greater than %s." % field["exclusiveMinimum"])
            continue
        if name == "tasks":
            allowed = {"body", "gtv", "bone", "tissues", "air"}
            if not value or any(type(item) is not str or item not in allowed for item in value) or len(value) != len(set(value)):
                error(path, "Select at least one unique task: body, gtv, bone, tissues or air.")
                continue
        if name == "VOXEL_CLASS_PRIORITY":
            expected = _REGISTRY[name]["default"]
            if (not all(type(item) is str for item in value)
                    or len(value) != len(expected) or set(value) != set(expected)
                    or value[0] != "Body" or value[-1] != "Air"):
                error(path, "Must contain every defined class exactly once, with Body first and Air last.")
                continue
        if name == "SEGMENTATION_NAME" and ("/" in value or "\\" in value or "\x00" in value):
            error(path, "Must be a node name prefix, not a path.")
            continue
        result[name] = float(value) if value is not None and "number" in kinds else deepcopy(value)
    if errors:
        raise ConfigurationInvalid(errors)
    return result


AUTO_V2_SCRIPT_DEFAULTS = {
    "HU_MIN": -500,
    "POSTERIOR_CUT_DEPTH_MM": 145.0,
    "OPENING_MM": 3.0,
    "AUTO_V2_JOINT_SMOOTHING": 0.50,
    "HOLLOW_THICKNESS_MM": 3.0,
    "AUTO_V2_DISPLAY_SMOOTHING": 0.60,
}


def metadata():
    schema = configuration_schema()
    return {"outer_body_defaults": {"2": deepcopy(AUTO_V2_SCRIPT_DEFAULTS)}, "pipeline_id": "solidbody", "schema_version": SCHEMA_VERSION, "schema_revision": SCHEMA_REVISION, "configuration_schema": schema, "sections": [{"id": group, "title": group.title()} for group in dict.fromkeys(field["x-ui"]["section"] for field in _REGISTRY.values())], "dependencies": {"manual_body": {"fields": ["HU_MIN", "POSTERIOR_CUT_DEPTH_MM"], "enabledWhen": {"path": "/outer_body", "operator": "in", "value": [0, 2]}, "inactive_policy": "retain; Auto-v1 and Auto-v2 consume these values"}}, "artifact_trust": {"signed": False, "production_execution": "trusted_https_origin"}}
