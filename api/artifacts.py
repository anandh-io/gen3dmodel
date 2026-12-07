"""Bundle pipeline modules into the Python scripts returned by the API."""
import hashlib
import json
from pathlib import Path
from textwrap import indent
import uuid

from .configuration import configuration_hash, resolve_configuration

ROOT = Path(__file__).resolve().parents[1]
PIPELINE_MODULES = (
    "config", "slicer_support", "progress", "air_fat", "partition",
    "totalsegmentator", "moose", "body", "bone", "task_selection", "rtstruct", "pipeline",
)
PUBLIC_PARAMETERS = ("outer_body", "target", "speed", "higher_order_resampling")
CT_MODULES = {"original": ("slicer_support",), "2.5": ("slicer_support",),
              "1": ("slicer_support", "ct_resampling"),
              "0.5": ("slicer_support", "ct_resampling_0_5mm")}


def module_sources(names):
    return {name: (ROOT / "solidbody_pipeline" / (name + ".py")).read_text(encoding="utf-8") for name in names}


def bundle(sources, entry, isolated=False):
    """One loader shared by configured, legacy and interpolation scripts."""
    package_name = "solidbody_pipeline_run_" + uuid.uuid4().hex if isolated else "solidbody_pipeline"
    header = f"""import sys
import types
_package_name = {package_name!r}
_sources = {sources!r}
_package = types.ModuleType(_package_name)
_package.__path__ = []
sys.modules[_package_name] = _package
"""
    body = """for _name, _source in _sources.items():
    _full_name = _package_name + '.' + _name
    _module = types.ModuleType(_full_name)
    _module.__package__ = _package_name
    sys.modules[_full_name] = _module
    setattr(_package, _name, _module)
    exec(compile(_source, '<' + _full_name + '>', 'exec'), _module.__dict__)
""" + entry + "\n"
    if not isolated:
        return header + body
    return header + "try:\n" + indent(body, "    ") + """finally:
    for _loaded in list(sys.modules):
        if _loaded == _package_name or _loaded.startswith(_package_name + '.'):
            del sys.modules[_loaded]
"""


def build_configured_script(configuration, module_order=PIPELINE_MODULES):
    effective = resolve_configuration({"configuration": configuration})
    sources = module_sources(module_order)
    constants = {key: value for key, value in effective.items() if key not in PUBLIC_PARAMETERS}
    # Task selection controls execution, not the identity of voxel/model settings.
    identity = {k: v for k, v in effective.items() if k != "tasks"}
    if effective["outer_body"] != 2:
        # New, inactive settings must not invalidate existing legacy results.
        for key in ("AUTO_V2_JOINT_SMOOTHING", "AUTO_V2_DISPLAY_SMOOTHING", "HOLLOW_THICKNESS_MM"):
            identity.pop(key, None)
    constants["CONFIGURATION_IDENTITY"] = configuration_hash(identity)
    # Inject settings before dependent modules import config constants.
    sources["config"] += "\nimport json as _configuration_json\nglobals().update(_configuration_json.loads(" + repr(json.dumps(constants, ensure_ascii=True, allow_nan=False)) + "))\n"
    arguments = ", ".join(name + "=" + repr(effective[name]) for name in PUBLIC_PARAMETERS)
    return bundle(sources, "_package.pipeline.run_pipeline(" + arguments + ")", isolated=True)


def build_pipeline_script(outer_body=0, target="original", speed="normal", higher_order_resampling=False):
    values = resolve_configuration({"configuration": dict(outer_body=outer_body, target=target,
        speed=speed, higher_order_resampling=higher_order_resampling)})
    arguments = ", ".join(name + "=" + repr(values[name]) for name in PUBLIC_PARAMETERS)
    sources = module_sources(PIPELINE_MODULES)
    if outer_body == 2:
        sources["config"] += "\nHU_MIN = " + repr(values["HU_MIN"]) + "\n"
    return bundle(sources, "_package.pipeline.run_pipeline(" + arguments + ")")


def build_ct_enhancement_script(target="original"):
    if target not in CT_MODULES:
        raise ValueError("target must be original, 2.5, 1 or 0.5")
    if target in ("original", "2.5"):
        entry = """import slicer
_original_ct = _package.slicer_support.get_pipeline_ct(slicer, 'original')
_package.slicer_support.validate_original_ct(slicer, _original_ct)
print('Original CT retained. No interpolation was requested or performed.')"""
    else:
        module = "ct_resampling" if target == "1" else "ct_resampling_0_5mm"
        entry = "_package." + module + ".run_ct_interpolation()"
    return bundle(module_sources(CT_MODULES[target]), entry)


def artifact(script):
    raw = script.encode("utf-8")
    return {"media_type": "text/x-python", "encoding": "utf-8", "script": script,
            "sha256": hashlib.sha256(raw).hexdigest(), "byte_length": len(raw)}
