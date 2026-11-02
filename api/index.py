import json
from pathlib import Path
import secrets
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

app = FastAPI(title="SolidBody API", version="1.0.0")
bearer_scheme = HTTPBearer(auto_error=False)
API_TOKEN = "anandh123"
PIPELINE_MODULES = (
    "config",
    "slicer_support",
    "totalsegmentator",
    "body",
    "air_fat",
    "bone",
    "pipeline",
)
CT_ENHANCEMENT_TARGETS = {
    "0.5": {
        "modules": ("slicer_support", "ct_resampling_0_5mm"),
        "entry": "CT_Interpolated_0_5mm.py",
    },
    "1": {
        "modules": ("slicer_support", "ct_resampling"),
        "entry": "CT_Interpolated_1mm.py",
    },
}


def build_pipeline_script(outer_body: int) -> str:
    """Bundle the modular pipeline into one script that runs inside Slicer."""
    project_dir = Path(__file__).resolve().parent.parent
    package_dir = project_dir / "solidbody_pipeline"
    module_sources = {
        module_name: (package_dir / (module_name + ".py")).read_text(encoding="utf-8")
        for module_name in PIPELINE_MODULES
    }

    return (
        "import sys\n"
        "import types\n\n"
        "_solidbody_package_name = 'solidbody_pipeline'\n"
        "_solidbody_package = sys.modules.get(_solidbody_package_name)\n"
        "if _solidbody_package is None:\n"
        "    _solidbody_package = types.ModuleType(_solidbody_package_name)\n"
        "    _solidbody_package.__path__ = []\n"
        "    sys.modules[_solidbody_package_name] = _solidbody_package\n\n"
        "_solidbody_module_sources = "
        + json.dumps(module_sources, ensure_ascii=True)
        + "\n"
        "_solidbody_module_order = "
        + json.dumps(PIPELINE_MODULES)
        + "\n"
        "for _solidbody_module_name in _solidbody_module_order:\n"
        "    _solidbody_full_name = _solidbody_package_name + '.' + _solidbody_module_name\n"
        "    _solidbody_module = types.ModuleType(_solidbody_full_name)\n"
        "    _solidbody_module.__package__ = _solidbody_package_name\n"
        "    sys.modules[_solidbody_full_name] = _solidbody_module\n"
        "    setattr(_solidbody_package, _solidbody_module_name, _solidbody_module)\n"
        "    exec(compile(_solidbody_module_sources[_solidbody_module_name], "
        "'<' + _solidbody_full_name + '>', 'exec'), _solidbody_module.__dict__)\n\n"
        "sys.modules['solidbody_pipeline.pipeline'].run_pipeline(outer_body="
        + str(outer_body)
        + ")\n"
    )


def build_ct_enhancement_script(target: str = "0.5") -> str:
    """Bundle the requested isotropic CT interpolation workflow for Slicer."""
    if target not in CT_ENHANCEMENT_TARGETS:
        raise ValueError("target must be '0.5' or '1'.")

    target_config = CT_ENHANCEMENT_TARGETS[target]
    target_modules = target_config["modules"]
    project_dir = Path(__file__).resolve().parent.parent
    package_dir = project_dir / "solidbody_pipeline"
    module_sources = {
        module_name: (package_dir / (module_name + ".py")).read_text(encoding="utf-8")
        for module_name in target_modules
    }
    entry_name = target_config["entry"]
    entry_source = (project_dir / entry_name).read_text(
        encoding="utf-8"
    )

    return (
        "import sys\n"
        "import types\n\n"
        "_solidbody_package_name = 'solidbody_pipeline'\n"
        "_solidbody_package = sys.modules.get(_solidbody_package_name)\n"
        "if _solidbody_package is None:\n"
        "    _solidbody_package = types.ModuleType(_solidbody_package_name)\n"
        "    _solidbody_package.__path__ = []\n"
        "    sys.modules[_solidbody_package_name] = _solidbody_package\n\n"
        "_ct_enhancement_module_sources = "
        + json.dumps(module_sources, ensure_ascii=True)
        + "\n"
        "_ct_enhancement_module_order = "
        + json.dumps(target_modules)
        + "\n"
        "for _ct_module_name in _ct_enhancement_module_order:\n"
        "    _ct_full_name = _solidbody_package_name + '.' + _ct_module_name\n"
        "    _ct_module = types.ModuleType(_ct_full_name)\n"
        "    _ct_module.__package__ = _solidbody_package_name\n"
        "    sys.modules[_ct_full_name] = _ct_module\n"
        "    setattr(_solidbody_package, _ct_module_name, _ct_module)\n"
        "    exec(compile(_ct_enhancement_module_sources[_ct_module_name], "
        "'<' + _ct_full_name + '>', 'exec'), _ct_module.__dict__)\n\n"
        "_ct_entry_source = "
        + json.dumps(entry_source, ensure_ascii=True)
        + "\n"
        "exec(compile(_ct_entry_source, "
        + repr("<" + entry_name + ">")
        + ", 'exec'), "
        + "{'__name__': '__main__', '__file__': "
        + repr(entry_name)
        + "})\n"
    )


@app.get("/pipeline", response_class=PlainTextResponse)
def get_solidbody_code(
    outer_body: int = Query(
        default=0,
        ge=0,
        le=1,
        description="Outer-body source: 0 uses the manual HU threshold; 1 uses TotalSegmentator.",
    ),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> PlainTextResponse:
    if credentials is None or not secrets.compare_digest(credentials.credentials, API_TOKEN):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    script = build_pipeline_script(outer_body)
    return PlainTextResponse(content=script, media_type="text/plain; charset=utf-8")


@app.get("/ct-enhancement", response_class=PlainTextResponse)
def get_ct_enhancement_code(
    target: Literal["0.5", "1"] = Query(
        default="0.5",
        description="Target isotropic spacing in millimeters: 0.5 or 1.",
    ),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> PlainTextResponse:
    if credentials is None or not secrets.compare_digest(credentials.credentials, API_TOKEN):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    script = build_ct_enhancement_script(target)
    return PlainTextResponse(content=script, media_type="text/plain; charset=utf-8")
