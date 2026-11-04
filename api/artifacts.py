"""Generate isolated runtime modules without mutating backend configuration."""

import hashlib
import json
from pathlib import Path
import uuid

from .configuration import configuration_hash, resolve_configuration


def build_configured_script(configuration, module_order):
    effective = resolve_configuration({"configuration": configuration})
    package_name = "solidbody_pipeline_run_" + uuid.uuid4().hex
    root = Path(__file__).resolve().parents[1] / "solidbody_pipeline"
    sources = {name: (root / (name + ".py")).read_text(encoding="utf-8") for name in module_order}
    public = ("outer_body", "target", "speed", "higher_order_resampling")
    constants = {key: value for key, value in effective.items() if key not in public}
    constants["CONFIGURATION_IDENTITY"] = configuration_hash(effective)
    # This executes immediately after config.py and before any dependent import.
    sources["config"] += (
        "\nimport json as _configuration_json\n"
        "globals().update(_configuration_json.loads(" + repr(json.dumps(constants, ensure_ascii=True, allow_nan=False)) + "))\n"
    )
    arguments = ", ".join(name + "=" + repr(effective[name]) for name in public)
    script = (
        "import sys\nimport types\n"
        "_package_name = " + repr(package_name) + "\n"
        "_sources = " + repr(sources) + "\n"
        "_module_order = " + repr(tuple(module_order)) + "\n"
        "_package = types.ModuleType(_package_name)\n"
        "_package.__path__ = []\n"
        "sys.modules[_package_name] = _package\n"
        "try:\n"
        "    for _name in _module_order:\n"
        "        _full_name = _package_name + '.' + _name\n"
        "        _module = types.ModuleType(_full_name)\n"
        "        _module.__package__ = _package_name\n"
        "        sys.modules[_full_name] = _module\n"
        "        setattr(_package, _name, _module)\n"
        "        exec(compile(_sources[_name], '<' + _full_name + '>', 'exec'), _module.__dict__)\n"
        "    _package.pipeline.run_pipeline(" + arguments + ")\n"
        "finally:\n"
        "    for _loaded in list(sys.modules):\n"
        "        if _loaded == _package_name or _loaded.startswith(_package_name + '.'):\n"
        "            del sys.modules[_loaded]\n"
    )
    return script


def artifact(script):
    raw = script.encode("utf-8")
    return {"media_type": "text/x-python", "encoding": "utf-8", "script": script, "sha256": hashlib.sha256(raw).hexdigest(), "byte_length": len(raw)}
