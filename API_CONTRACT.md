# Gen3DModel backend API

Implemented source contract. No deployment was performed. Historical discovery documents are preserved locally in `discovery-before-cleanup.zip`; this document describes the implemented API.

## Authentication and environment

Set the managed server environment variable `SOLIDBODY_API_TOKEN`. There is no embedded credential or fallback. Processing and metadata routes require the header below. `GET /ui` is public and works without a token or configured server secret:

```http
Authorization: Bearer <TOKEN>
```

Missing/invalid Bearer credentials return 401 with `WWW-Authenticate: Bearer`. If credentials are supplied but the server secret is not configured, return 503. There is no role-based authorization layer or application-defined 403 policy; authentication must not be bypassed on empty requests. Do not put tokens in URLs, configuration, examples or logs. Existing FastAPI documentation routes retain framework defaults; deployment must decide their exposure separately.

## Existing GET routes, preserved

`GET /pipeline` accepts optional query parameters:

| Name | Type/default | Options |
|---|---|---|
| `target` | string, `original` | `original`, `2.5`, `1`, `0.5` |
| `speed` | string, `normal` | `normal`, `fast`, `fastest` |
| `outer_body` | integer, `0` | 0 manual; 1 TotalSegmentator |
| `higher_order_resampling` | boolean, `false` | FastAPI query boolean parsing |

`GET /ct-enhancement` accepts only `target`, with the same default/choices. Both return Python source as `text/plain; charset=utf-8`. GET authentication errors retain `{"detail":"Invalid or missing bearer token"}` and query errors retain FastAPI's 422 format. Internal POST fields are not new GET query parameters.

Native `original` and `2.5` preserve acquired spacing. Pipeline target 1/0.5 selects an existing validated interpolated CT; it does not perform enhancement. The enhancement route generates the requested interpolation workflow separately. No CT data is uploaded or remotely processed.

## POST /pipeline

```http
POST /pipeline
Authorization: Bearer <TOKEN>
Content-Type: application/json
Accept: application/json
```

```json
{
  "schema_version": "1.0.0",
  "configuration": {
    "target": "original",
    "speed": "normal",
    "outer_body": 1,
    "higher_order_resampling": true
  }
}
```

These four example values are explicit overrides, not backend defaults. The complete editable configuration has 22 fields, documented in [defaults.json](docs/gen3dmodel-api/defaults.json) and [the runtime mapping](docs/gen3dmodel-api/FIELD_TO_RUNTIME.md). Every field stays in the same flat `configuration` object with exact casing. No `settings`, `processing` or `options` wrappers are accepted.

### Resolution and validation

- No request body, `{}`, `{"configuration":{}}` and omitted `schema_version` use current backend defaults/version.
- Supplied fields override defaults. Arrays replace defaults. False, zero and an empty segmentation-name prefix remain explicit values.
- Only `BONE_POSTERIOR_CUT_RAS_Y_MM` accepts null. Null configuration/envelope bodies are invalid.
- Unknown envelope/configuration keys are rejected. No patient paths or CT payload fields are accepted. `SEGMENTATION_NAME` is a local node prefix and rejects path separators/NUL.
- JSON types are strict: booleans are not integers; integer fields require JSON integer literals; strings are not coerced to numbers. Number fields accept finite integers or decimals and normalize them to float.
- Explicit unsupported schema versions are rejected. Current version is `1.0.0`.
- Skin layers must be at least 1, skin closure radius at least 0, Air island minimum at least 0. Public enums are retained. Specialist device choices are restricted to the existing `gpu`/`cpu` branches.
- Priority must contain all 15 defined class names exactly once, Body first and Fat last; middle classes may be reordered.
- Numeric fields without verified bounds have no invented API limits. Slicer effects and runtime geometry can still reject values or produce empty results. Negative air padding/closure values retain existing runtime clamping behavior.
- Malformed UTF-8/JSON, duplicate keys and nonstandard NaN/Infinity literals are rejected. Maximum body size is 1 MiB; nonempty bodies require `application/json` (charset parameters are allowed).

The registry in [api/configuration.py](api/configuration.py) reads defaults from actual `run_pipeline` arguments and `config.py`, and owns types, descriptions, constraints and GUI annotations. Validation, metadata and configured generation share this registry. Internal/legacy constants are not editable fields.

### Successful response

Status 200, `Content-Type: application/json`:

```json
{
  "request_id": "<server-generated UUID>",
  "schema_version": "1.0.0",
  "effective_configuration": {"<all 22 fields>": "<resolved typed values>"},
  "artifact": {
    "media_type": "text/x-python",
    "encoding": "utf-8",
    "script": "<Python source string>",
    "sha256": "<lowercase SHA-256 hex>",
    "byte_length": 12345
  }
}
```

Placeholders and byte count above are illustrative. Actual responses include every editable field, the complete source string, SHA-256 of its exact UTF-8 encoding, and its actual byte length. A request ID identifies generation, not an executed job or idempotency guarantee. A 200 response means generation succeeded; it does not mean segmentation/model generation completed.

Configured artifacts load original config source, then apply validated overrides **before** dependent modules import constants. Each artifact uses a unique runtime package namespace and removes its module registrations in `finally`. The backend never mutates shared configuration for a request. Effective-configuration identity gates scene resume and prediction-cache reuse for POST artifacts. This is conservative: changes to postprocessing settings also invalidate configured prediction reuse. Legacy local/GET runs retain their existing unconfigured cache policy and do not resume POST results.

### Structured errors for POST and metadata

```json
{
  "error": {
    "code": "CONFIGURATION_INVALID",
    "message": "Configuration validation failed.",
    "fields": [
      {
        "path": "/configuration/SKIN_LAYER_VOXELS",
        "message": "Must be at least 1."
      }
    ]
  }
}
```

`fields` is always an array, possibly empty. Paths are escaped JSON Pointers; the empty pointer identifies the root body. Invalid values, credentials, source snippets, tracebacks and filesystem paths are not echoed.

| Status | Code / meaning |
|---|---|
| 400 | `MALFORMED_JSON`: malformed/duplicate/nonstandard JSON or invalid UTF-8 |
| 401 | `AUTHENTICATION_REQUIRED`: missing/invalid Bearer authentication; includes challenge header |
| 404 | `PIPELINE_UNKNOWN`: metadata pipeline is not `solidbody` |
| 413 | `REQUEST_TOO_LARGE`: body exceeds 1 MiB |
| 415 | `UNSUPPORTED_MEDIA_TYPE`: nonempty body is not application/json |
| 422 | `CONFIGURATION_INVALID`: invalid envelope, version, types, keys or constraints |
| 500 | `SCRIPT_GENERATION_FAILED`: safe generic generation failure |
| 503 | `SERVICE_UNAVAILABLE`: managed authentication secret missing |

Framework routing errors outside these handlers retain framework behavior. Local Slicer processing errors occur after generation and are not HTTP errors from this request.

## GET /api/config/schema?pipeline_id=solidbody

Requires the same Bearer authentication. `pipeline_id` defaults to `solidbody`; unknown identifiers return structured 404. Returns:

- `pipeline_id`, actual `schema_version` and content-derived `schema_revision`.
- `configuration_schema`: JSON Schema 2020-12 with all 22 typed defaults, enums, verified bounds, priority ordering/uniqueness and descriptions.
- `sections` and `x-ui` annotations for grouping/order/advanced status.
- Declarative `enabledWhen` dependency for manual-body controls when `outer_body == 0`. Inactive manual values remain in effective configuration but affect only the manual branch; they are not silently discarded.
- `artifact_trust` declaring unsigned artifacts and execution based on the configured trusted HTTPS origin.

An actual metadata fixture is available in [configuration-metadata.json](docs/gen3dmodel-api/configuration-metadata.json). Defaults are annotations; clients must populate them explicitly. The server remains authoritative, including strict JSON integer types and contextual/runtime validation. A generic renderer can use these fields without permanent parameter-specific controls.

## Examples and security boundary

Request files: [default](docs/gen3dmodel-api/request-default.json), [partial](docs/gen3dmodel-api/request-partial.json), [full](docs/gen3dmodel-api/request-full.json). Full uses verified backend defaults. Partial demonstrates overrides including a minimum Air island size of 200 voxels; it does not change the backend default of 1000.

Artifacts are **unsigned**. SHA-256 detects a mismatch but does not authenticate the publisher. The simplified extension executes code from its configured trusted HTTPS origin after authentication and artifact validation. The server operator controls executable UI and processing code. No CT upload, signing service, deployment or credential provisioning was performed.

## Tests

Backend transport tests call the real ASGI app without external network services. Registry tests cover source-derived defaults, strict types, nullable values, priority rules, false/zero/empty handling, malformed requests, isolation and every override reaching actual config import declarations. Existing array/mock/AST tests cover runtime helpers. These tests do not execute complete inference or qualify clinical/anatomical accuracy.

Verification on 5 November 2026: 65 tests passed across backend Python and Slicer Python (each skips tests requiring the other runtime). The real Slicer UI smoke test printed its success marker after constructing the loader and panel and checking defaults, but the hidden Slicer process exited abnormally during shutdown. Complete CT inference has not been rerun. Python 3.15 emits a third-party Starlette deprecation warning.

```powershell
python -B -m unittest discover -s tests -p test_post_api.py -v
& 'C:\Users\Admin\AppData\Local\slicer.org\3D Slicer 5.12.4\bin\PythonSlicer.exe' -B -m unittest discover -s tests -q
```


## Server-owned UI

`GET /ui` returns public `text/plain` Python source with `Cache-Control: no-store`. It defines `create_panel(host)` and embeds current metadata/defaults from the same registry used by POST generation. The extension executes this code from its configured HTTPS origin, then submits explicit settings to `POST /pipeline` and executes its artifact after checking byte length and SHA-256. This intentionally replaces the old installed-source snapshot execution model. The digest checks integrity, not publisher identity. The extension checks returned effective settings equal the submitted values before execution. No CT content or node identifiers are sent to the API.


## GET /extension/download

Browser download endpoint. Uses HTTP Basic authentication, username `GEN3DMODEL_DOWNLOAD_USERNAME` (default `gen3dmodel`) and password `SOLIDBODY_API_TOKEN`. Missing/invalid credentials return 401 with a Basic `WWW-Authenticate` challenge, causing Chrome to prompt. An unconfigured password returns 503 after credentials are supplied. Success returns `application/zip` with attachment filename `Gen3DModel-extension.zip` and `Cache-Control: no-store`. The generated source ZIP contains the module, PNG icon, installer, setup README and CMake files under one directory. It contains no key, pipeline source or patient data. Extract before installing. `GEN3DMODEL_PUBLIC_URL` controls URLs embedded in downloads. Existing public UI/bootstrap endpoints remain public; pipeline authentication remains Bearer.
