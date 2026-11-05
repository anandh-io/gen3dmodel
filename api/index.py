import json
import os
from pathlib import Path
import secrets
from typing import Literal
import uuid

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, HTTPBasic, HTTPBasicCredentials

from api.configuration import ConfigurationInvalid, SCHEMA_VERSION, metadata, request_schema, resolve_configuration
from api.artifacts import artifact, build_configured_script

app = FastAPI(title="SolidBody API", version="1.0.0")
bearer_scheme = HTTPBearer(auto_error=False)
PIPELINE_MODULES = (
    "config",
    "slicer_support",
    "progress",
    "air_fat",
    "partition",
    "totalsegmentator",
    "body",
    "bone",
    "pipeline",
)
CT_ENHANCEMENT_TARGETS = {
    "original": {
        "modules": ("slicer_support",),
        "entry": None,
    },
    "2.5": {
        "modules": ("slicer_support",),
        "entry": None,
    },
    "0.5": {
        "modules": ("slicer_support", "ct_resampling_0_5mm"),
        "entry": "CT_Interpolated_0_5mm.py",
    },
    "1": {
        "modules": ("slicer_support", "ct_resampling"),
        "entry": "CT_Interpolated_1mm.py",
    },
}


def _authenticate(credentials):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    expected = os.environ.get("SOLIDBODY_API_TOKEN")
    if not expected:
        raise HTTPException(status_code=503, detail="Authentication service is not configured.")
    if not secrets.compare_digest(credentials.credentials.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token", headers={"WWW-Authenticate": "Bearer"})


async def require_auth(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)):
    _authenticate(credentials)


def _error(code, message, fields=None, status_code=422, headers=None):
    return JSONResponse(status_code=status_code, headers=headers, content={"error": {"code": code, "message": message, "fields": fields or []}})


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    if (request.method == "POST" and request.url.path == "/pipeline") or request.url.path == "/api/config/schema":
        codes = {401: "AUTHENTICATION_REQUIRED", 403: "FORBIDDEN", 503: "SERVICE_UNAVAILABLE"}
        return _error(codes.get(exc.status_code, "REQUEST_FAILED"), str(exc.detail), status_code=exc.status_code, headers=exc.headers)
    # Preserve the legacy GET HTTPException representation and headers.
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("Nonstandard JSON constant")


@app.post("/pipeline", dependencies=[Depends(require_auth)], openapi_extra={"requestBody": {"required": False, "content": {"application/json": {"schema": request_schema()}}}})
async def post_pipeline(request: Request):
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 1024 * 1024:
            return _error("REQUEST_TOO_LARGE", "Request exceeds 1 MiB.", status_code=413)
    if raw and request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        return _error("UNSUPPORTED_MEDIA_TYPE", "Use Content-Type: application/json.", status_code=415)
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_reject_constant) if raw else {}
    except (ValueError, UnicodeError, RecursionError):
        return _error("MALFORMED_JSON", "Request must contain valid UTF-8 JSON with unique keys.", status_code=400)
    try:
        effective = resolve_configuration(body)
    except ConfigurationInvalid as exc:
        return _error("CONFIGURATION_INVALID", "Configuration validation failed.", exc.fields)
    try:
        script = build_configured_script(effective, PIPELINE_MODULES)
        generated = artifact(script)
    except Exception:
        return _error("SCRIPT_GENERATION_FAILED", "Could not generate the pipeline artifact.", status_code=500)
    return {"request_id": str(uuid.uuid4()), "schema_version": SCHEMA_VERSION, "effective_configuration": effective, "artifact": generated}


@app.get("/api/config/schema", dependencies=[Depends(require_auth)])
async def get_configuration_schema(pipeline_id: str = "solidbody"):
    if pipeline_id != "solidbody":
        return _error("PIPELINE_UNKNOWN", "Unknown pipeline identifier.", [{"path": "/pipeline_id", "message": "Expected solidbody."}], status_code=404)
    return metadata()


def build_pipeline_script(outer_body: int, target: str = "original", speed: str = "normal", higher_order_resampling: bool = False) -> str:
    """Bundle the modular pipeline into one script that runs inside Slicer."""
    if target not in ("original", "2.5", "1", "0.5"):
        raise ValueError("target must be 'original', '2.5', '1', or '0.5'.")
    if speed not in ("normal", "fast", "fastest"):
        raise ValueError("speed must be 'normal', 'fast', or 'fastest'.")
    if not isinstance(higher_order_resampling, bool):
        raise ValueError("higher_order_resampling must be a boolean.")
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
        + ", target="
        + repr(target)
        + ", speed="
        + repr(speed)
        + ", higher_order_resampling="
        + repr(higher_order_resampling)
        + ")\n"
    )


def build_ct_enhancement_script(target: str = "original") -> str:
    """Bundle the requested isotropic CT interpolation workflow for Slicer."""
    if target not in CT_ENHANCEMENT_TARGETS:
        raise ValueError("target must be 'original', '2.5', '1', or '0.5'.")

    target_config = CT_ENHANCEMENT_TARGETS[target]
    target_modules = target_config["modules"]
    project_dir = Path(__file__).resolve().parent.parent
    package_dir = project_dir / "solidbody_pipeline"
    module_sources = {
        module_name: (package_dir / (module_name + ".py")).read_text(encoding="utf-8")
        for module_name in target_modules
    }
    entry_name = target_config["entry"]
    if entry_name is None:
        entry_name = "Original_CT.py"
        entry_source = (
            "import slicer\n"
            "from solidbody_pipeline.slicer_support import get_pipeline_ct, validate_original_ct\n"
            "_original_ct = get_pipeline_ct(slicer, 'original')\n"
            "validate_original_ct(slicer, _original_ct)\n"
            "print('Original CT retained. No interpolation was requested or performed.')\n"
        )
    else:
        entry_source = (project_dir / entry_name).read_text(encoding="utf-8")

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
    target: Literal["original", "2.5", "1", "0.5"] = Query(
        default="original",
        description="Segmentation reference: original/2.5 preserves the acquired CT grid; 1 or 0.5 selects the corresponding interpolated CT. Does not change model inference spacing.",
    ),
    speed: Literal["normal", "fast", "fastest"] = Query(
        default="normal",
        description="Total task: normal=1.5mm, fast=3mm, fastest=6mm. Head/neck specialist models remain normal; optional body uses fast for fast/fastest. Coarser models may lose anatomical detail.",
    ),
    higher_order_resampling: bool = Query(
        default=False,
        description="TotalSegmentator Higher-order resampling checkbox: smoother segmentation reconstruction with more runtime and memory. Does not change the model target spacing.",
    ),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> PlainTextResponse:
    _authenticate(credentials)

    script = build_pipeline_script(outer_body, target, speed, higher_order_resampling)
    return PlainTextResponse(content=script, media_type="text/plain; charset=utf-8")


@app.get("/ct-enhancement", response_class=PlainTextResponse)
def get_ct_enhancement_code(
    target: Literal["original", "2.5", "0.5", "1"] = Query(
        default="original",
        description="Default original/2.5 preserves the acquired CT without interpolation. Request 1 or 0.5 explicitly for isotropic interpolation.",
    ),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> PlainTextResponse:
    _authenticate(credentials)

    script = build_ct_enhancement_script(target)
    return PlainTextResponse(content=script, media_type="text/plain; charset=utf-8")


@app.get("/ui", response_class=PlainTextResponse)
def get_ui_code():
    """Public Slicer UI and defaults; processing routes require authentication."""
    source = Path(__file__).with_name("ui.py").read_text(encoding="utf-8")
    header = "import json\nMETADATA = json.loads(" + repr(json.dumps(metadata())) + ")\n"
    return PlainTextResponse(header + source, headers={"Cache-Control": "no-store"})


@app.get("/install.py", response_class=PlainTextResponse)
def get_installer():
    from api.hosting import installer_code
    return PlainTextResponse(installer_code(), headers={"Cache-Control": "no-store"})


@app.get("/module.py", response_class=PlainTextResponse)
def get_module():
    from api.hosting import module_code
    return PlainTextResponse(module_code(), headers={"Cache-Control": "no-store"})


@app.get("/icon.png")
def get_icon():
    from api.hosting import ROOT
    return Response((ROOT / "extension/Gen3DModel/Resources/Icons/Gen3DModel.png").read_bytes(), media_type="image/png")


download_auth = HTTPBasic(auto_error=False)


@app.get("/extension.zip", include_in_schema=False)
@app.get("/extension/download")
def download_extension(credentials: HTTPBasicCredentials | None = Depends(download_auth)):
    challenge = {"WWW-Authenticate": 'Basic realm="Gen3DModel download", charset="UTF-8"',
                 "Cache-Control": "no-store"}
    if credentials is None:
        raise HTTPException(401, "Enter the download username and API key as password.", headers=challenge)
    password = os.environ.get("SOLIDBODY_API_TOKEN")
    if not password:
        raise HTTPException(503, "Download authentication is not configured.", headers={"Cache-Control": "no-store"})
    username = os.environ.get("GEN3DMODEL_DOWNLOAD_USERNAME", "gen3dmodel")
    valid_user = secrets.compare_digest(credentials.username.encode("utf-8"), username.encode("utf-8"))
    valid_password = secrets.compare_digest(credentials.password.encode("utf-8"), password.encode("utf-8"))
    if not (valid_user and valid_password):
        raise HTTPException(401, "Invalid download credentials.", headers=challenge)
    from api.hosting import extension_zip
    return Response(extension_zip(), media_type="application/zip", headers={
        "Content-Disposition": 'attachment; filename="Gen3DModel-extension.zip"',
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
