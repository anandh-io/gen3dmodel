"""HTTP entry point. Processing scripts and downloads are built by adjacent modules."""
import json
import hashlib
import os
from pathlib import Path
import secrets
from datetime import datetime, timezone
from typing import Literal
import uuid

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, HTTPBasic, HTTPBasicCredentials

from api.configuration import ConfigurationInvalid, SCHEMA_VERSION, metadata, request_schema, resolve_configuration
from solidbody_pipeline.config import INTERNAL_MAPPING_VERSION, NAME, VERSION
from api.artifacts import (PIPELINE_MODULES, artifact, build_configured_script,
                           module_sources,
                           build_pipeline_script, build_ct_enhancement_script)
from api.database import database

app = FastAPI(title=NAME + " API", version="%.1f" % VERSION)
bearer_scheme = HTTPBearer(auto_error=False)


@app.get("/health")
def health_check():
    """Lightweight Render health check; does not require MongoDB or auth."""
    return {"status": "ok", "service": NAME}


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


@app.get("/version")
def get_version():
    """Return a small public build fingerprint for Slicer deployment checks."""
    current_metadata = metadata()
    sources = module_sources(PIPELINE_MODULES)
    pipeline_revision = hashlib.sha256(
        "".join(name + "\n" + sources[name] for name in PIPELINE_MODULES).encode("utf-8")
    ).hexdigest()
    return {
        "api": NAME,
        "api_version": "%.1f" % VERSION,
        "pipeline": "solidbody",
        "schema_version": SCHEMA_VERSION,
        "schema_revision": current_metadata["schema_revision"],
        "mapping_version": INTERNAL_MAPPING_VERSION,
        "pipeline_revision": pipeline_revision,
    }


@app.post("/auth/verify")
async def verify_access_key(request: Request):
    """Validate a team access key without returning the key itself."""
    try:
        body = await request.json()
    except Exception:
        return _error("MALFORMED_JSON", "Request must contain a JSON object.", status_code=400)
    if not isinstance(body, dict) or not isinstance(body.get("access_key"), str):
        return {"verified": False}
    access_key = body["access_key"].strip()
    if not access_key or len(access_key) > 256:
        return {"verified": False}
    try:
        record = database().team_credentials.find_one(
            {"access_key": access_key},
            {"_id": 0, "team_name": 1, "user_name": 1, "role": 1},
        )
    except Exception:
        raise HTTPException(status_code=503, detail="Credential service is unavailable.")
    if record is None:
        return {"verified": False}
    return {"verified": True, **record}


@app.post("/monitor/auth/verify")
async def verify_monitor_access_token(request: Request):
    """Validate credentials for the separate clinical monitoring module."""
    try:
        body = await request.json()
    except Exception:
        return {"verified": False}
    if not isinstance(body, dict) or not isinstance(body.get("access_token"), str):
        return {"verified": False}
    access_token = body["access_token"].strip()
    if not access_token or len(access_token) > 256:
        return {"verified": False}
    try:
        record = database().team_credentials.find_one(
            {"access_key": access_token},
            {"_id": 0, "team_name": 1, "user_name": 1, "role": 1},
        )
    except Exception:
        raise HTTPException(status_code=503, detail="Credential service is unavailable.")
    return {"verified": record is not None, **(record or {})}


def _monitor_credential(access_token):
    if not isinstance(access_token, str):
        return None
    access_token = access_token.strip()
    if not access_token or len(access_token) > 256:
        return None
    return database().team_credentials.find_one(
        {"access_key": access_token},
        {"_id": 0, "team_name": 1, "user_name": 1, "role": 1},
    )


def _session_time(value):
    now = datetime.now(timezone.utc)
    if value:
        try:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if stamp.tzinfo:
                now = min(now, stamp.astimezone(timezone.utc))
        except (ValueError, OverflowError):
            pass
    return now.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _record_session(body, closing):
    body = body if isinstance(body, dict) else {}
    record = _monitor_credential(body.get("access_token"))
    if record is None:
        return {"recorded": False, "verified": False}
    raw_id = body.get("session_id")
    if closing and not raw_id:
        return {"recorded": False, "verified": True}
    sid = str(uuid.UUID(str(raw_id))) if raw_id else str(uuid.uuid4())
    usage = database().monitor_usage
    owner = {"team_name": record.get("team_name", ""), "user_name": record.get("user_name", "")}
    query = {**owner, "sessions.session_id": sid}
    # A close may arrive before the login acknowledgement. Create the row
    # once, even when the client retries an event after a lost response.
    if not closing or body.get("login_at"):
        started = _session_time(body.get("login_at"))
        day = {**owner, "day": started[:10]}
        usage.update_one(day, {"$setOnInsert": {**day, "role": record.get("role", "")}}, upsert=True)
        entry = {"session_id": sid, "login_at": started, "logout_at": None}
        usage.update_one({**day, "sessions.session_id": {"$ne": sid}}, {"$push": {"sessions": entry}})
    projection = {"_id": 0, "sessions": {"$elemMatch": {"session_id": sid}}}
    doc = usage.find_one(query, projection)
    if not doc:
        return {"recorded": False, "verified": True}
    entry = doc["sessions"][0]
    if closing and not entry.get("logout_at"):
        reason = body.get("logout_reason")
        if reason not in ("manual", "slicer_closed", "recovered"):
            reason = "manual"
        ended = max(entry["login_at"], _session_time(body.get("logout_at")))
        usage.update_one(
            {**owner, "sessions": {"$elemMatch": {"session_id": sid, "logout_at": None}}},
            {"$set": {"sessions.$.logout_at": ended, "sessions.$.logout_reason": reason,
                      "sessions.$.estimated": reason == "recovered"}})
        entry = usage.find_one(query, projection)["sessions"][0]
    return {**record, **entry, "verified": True, "recorded": not closing or bool(entry.get("logout_at"))}


@app.post("/monitor/auth/login")
async def record_monitor_login(request: Request):
    try:
        return _record_session(await request.json(), False)
    except Exception as error:
        raise HTTPException(status_code=503, detail="Usage log service is unavailable.") from error


@app.post("/monitor/auth/logout")
async def record_monitor_logout(request: Request):
    try:
        return _record_session(await request.json(), True)
    except Exception as error:
        raise HTTPException(status_code=503, detail="Usage log service is unavailable.") from error


@app.post("/monitor/sessions")
async def get_monitor_sessions(request: Request):
    """Return only today's login sessions for the authenticated operator."""
    try:
        body = await request.json()
        record = _monitor_credential(body.get("access_token") if isinstance(body, dict) else None)
        if record is None:
            return {"verified": False, "day": "", "sessions": []}
        day = datetime.now(timezone.utc).date().isoformat()
        document = database().monitor_usage.find_one(
            {"team_name": record.get("team_name", ""), "user_name": record.get("user_name", ""), "day": day},
            {"_id": 0, "day": 1, "sessions": 1},
        ) or {}
        return {"verified": True, "day": day, "sessions": document.get("sessions", [])}
    except Exception as error:
        raise HTTPException(status_code=503, detail="Usage session service is unavailable.") from error


@app.post("/monitor/sync")
async def sync_monitor_metadata(request: Request):
    """Maintain one current record per monitoring MRB, across operators."""
    try:
        body = await request.json()
        body = body if isinstance(body, dict) else {}
        record = _monitor_credential(body.get("access_token"))
        snapshot = body.get("metadata")
        if record is None or not isinstance(snapshot, dict):
            return {"synced": False, "verified": False}
        try:
            identity = uuid.UUID(str(snapshot.get("monitoring_id", "")))
            if identity.version != 4:
                raise ValueError
        except ValueError:
            return {"synced": False, "reason": "missing_or_invalid_monitoring_id"}
        mid = snapshot["monitoring_id"] = str(identity)
        now = datetime.now(timezone.utc)
        try:
            captured = datetime.fromisoformat(str(body.get("snapshot_at", "")).replace("Z", "+00:00"))
            if captured.tzinfo is None:
                raise ValueError
            captured = min(captured.astimezone(timezone.utc), now)
        except (ValueError, OverflowError):
            return {"synced": False, "reason": "invalid_snapshot_time"}
        stamp = captured.isoformat(timespec="microseconds")
        synced_at = now.isoformat(timespec="microseconds").replace("+00:00", "Z")
        team, operator = record["team_name"], record["user_name"]
        # MongoDB's unique _id index prevents a second record for the same MRB.
        # A delayed request cannot replace a newer snapshot or another team's data.
        from pymongo.errors import DuplicateKeyError
        try:
            database().monitor_metadata_sync.update_one(
                {"_id": mid, "team_name": team, "snapshot_at": {"$lt": stamp}},
                {"$setOnInsert": {"monitoring_id": mid, "created_at": synced_at},
                 "$set": {"team_name": team, "user_name": operator, "role": record.get("role", ""),
                          "patient_id": snapshot.get("patient_id", ""), "synced_at": synced_at,
                          "last_synced_by": operator, "last_synced_at": synced_at, "snapshot_at": stamp,
                          "trigger": str(body.get("trigger") or "interval"), "metadata": snapshot},
                 "$addToSet": {"operators": operator}, "$inc": {"sync_count": 1}},
                upsert=True)
        except DuplicateKeyError:
            return {"synced": False, "reason": "stale_or_conflicting_snapshot"}
        return {"synced": True, "monitoring_id": mid, "synced_at": synced_at, "user_name": operator}
    except Exception as error:
        raise HTTPException(status_code=503, detail="Metadata sync service is unavailable.") from error


@app.get("/monitor/ui", response_class=PlainTextResponse)
def get_monitor_ui_code():
    """Return only the UI for the separate clinical monitoring module."""
    ui_path = Path(__file__).with_name("monitor_ui.py")
    source = ui_path.read_text(encoding="utf-8")
    # Vercel's read-only runtime filesystem can expose a fixed historical
    # mtime (often 2018), so it is not a valid cloud-update timestamp. Prefer
    # the deployment/commit timestamp exposed by Vercel and only use the file
    # mtime for local development.
    updated = (
        os.environ.get("GEN3D_UI_UPDATED_AT")
        or os.environ.get("VERCEL_GIT_COMMIT_COMMITTED_AT")
        or os.environ.get("VERCEL_DEPLOYMENT_CREATED_AT")
    )
    if not updated:
        updated = datetime.fromtimestamp(ui_path.stat().st_mtime, timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return PlainTextResponse(source, headers={"Cache-Control": "no-store", "X-Gen3D-UI-Updated": updated})


@app.get("/monitor/module.py", response_class=PlainTextResponse)
def get_monitor_module_code():
    from api.hosting import monitor_module_code
    source = monitor_module_code()
    return PlainTextResponse(source, headers={"Cache-Control": "no-store"})


@app.get("/monitor/install.py", response_class=PlainTextResponse)
def get_monitor_installer():
    from api.hosting import monitor_installer_code
    source = monitor_installer_code()
    return PlainTextResponse(source, headers={"Cache-Control": "no-store"})


@app.get("/monitor/icon.png")
def get_monitor_icon():
    icon_path = Path(__file__).resolve().parents[1] / "extension/Gen3DMonitor/Resources/Icons/Gen3DMonitor.png"
    return Response(icon_path.read_bytes(), media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/monitor/icon/{icon_name}.svg")
def get_monitor_svg_icon(icon_name: str):
    """Serve only the packaged custom monitor SVG icons."""
    if not icon_name.startswith("monitor_") or "/" in icon_name or "\\" in icon_name:
        raise HTTPException(status_code=404, detail="Icon not found")
    icon_path = Path(__file__).resolve().parents[1] / "extension/Gen3DMonitor/Resources/Icons" / (icon_name + ".svg")
    if not icon_path.is_file():
        raise HTTPException(status_code=404, detail="Icon not found")
    return Response(icon_path.read_bytes(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@app.get("/monitor/extension.zip", include_in_schema=False)
@app.get("/monitor/extension/download")
def download_monitor_extension():
    """Build and download the current standalone Gen3DMonitor extension."""
    from api.hosting import monitor_extension_zip
    return Response(monitor_extension_zip(), media_type="application/zip", headers={
        "Content-Disposition": 'attachment; filename="Gen3DMonitor-extension.zip"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })


@app.post("/pipeline", openapi_extra={"requestBody": {"required": False, "content": {"application/json": {"schema": request_schema()}}}})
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


@app.get("/pipeline", response_class=PlainTextResponse)
def get_solidbody_code(
    outer_body: int = Query(
        default=2,
        ge=0,
        le=2,
        description="Outer-body source: 0 Auto-v1 (legacy manual), 2 Auto-v2, 1 Model-v1 (TotalSegmentator).",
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
    script = build_ct_enhancement_script(target)
    return PlainTextResponse(content=script, media_type="text/plain; charset=utf-8")


@app.get("/ui", response_class=PlainTextResponse)
def get_ui_code():
    """Public Slicer UI and defaults; processing routes are public."""
    source = Path(__file__).with_name("ui.py").read_text(encoding="utf-8")
    header = "import json\nMETADATA = json.loads(" + repr(json.dumps(metadata())) + ")\n"
    exporter = Path(__file__).with_name("dataset_export.py").read_text(encoding="utf-8")
    header += "_dataset_namespace = {}\nexec(compile(" + repr(exporter) + ", '<Gen3DModel dataset export>', 'exec'), _dataset_namespace)\n"
    header += "DATASET_EXPORT = _dataset_namespace['export_dataset']\nDATASET_INSPECT = _dataset_namespace['inspect_dataset']\n"
    header += "DATASET_PATIENT_ID = _dataset_namespace['normalize_patient_id']\n"
    header += "DATASET_NEXT_NUMBER = _dataset_namespace['suggest_patient_number']\n"
    header += "DATASET_SUGGEST_ID = _dataset_namespace['suggest_patient_id']\n"
    rtstruct = (Path(__file__).resolve().parents[1] / "solidbody_pipeline/rtstruct.py").read_text(encoding="utf-8")
    header += "_rtstruct_namespace = {}\nexec(compile(" + repr(rtstruct) + ", '<Gen3DModel RTSTRUCT>', 'exec'), _rtstruct_namespace)\n"
    header += "FIND_RTSTRUCT_GTV = _rtstruct_namespace['find_rtstruct_gtv']\n"
    pseudonymization = Path(__file__).with_name("dicom_pseudonymization.py").read_text(encoding="utf-8")
    header += "_pseudonymization_namespace = {'__name__': 'gen3d_dicom_pseudonymization'}\n"
    header += "exec(compile(" + repr(pseudonymization) + ", '<Gen3DModel DICOM pseudonymization>', 'exec'), _pseudonymization_namespace)\n"
    header += "_pseudonymization_namespace['DICOM_WORKER_SOURCE'] = " + repr(pseudonymization) + "\n"
    header += "SHOW_DICOM_DECRYPTION = _pseudonymization_namespace['show_decryption']\n"
    header += "SHOW_PSEUDONYMIZATION = _pseudonymization_namespace['show_pseudonymization']\n"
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
