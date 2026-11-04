# Current GET API contract

**VERIFIED SOURCE**, snapshot `ae2955326f8a9bb514dfc545f060a91026a004b4`. Production HTTP revision/behavior is NOT VERIFIED. No future capabilities are included in [current-api-contract.json](current-api-contract.json).

## Custom endpoints

| Method/path | Purpose | Handler/source | Authentication | Success |
|---|---|---|---|---|
| GET `/pipeline` | Generate segmentation script | [get_solidbody_code, api/index.py:156](../../api/index.py#L156) | HTTP Bearer | 200; `text/plain; charset=utf-8`; Python source |
| GET `/ct-enhancement` | Generate validation/interpolation script | [get_ct_enhancement_code, api/index.py:189](../../api/index.py#L189) | HTTP Bearer | 200; `text/plain; charset=utf-8`; Python source |

Exactly two custom routes exist. No custom POST, schema, options, presets, health, login, status, cancellation, upload or export endpoint is declared. The returned script runs locally; a 200 does not mean image processing has started or completed.

## Query declarations

| Endpoint | Key | Type | Default | Allowed values / bounds | Required |
|---|---|---|---|---|---|
| `/pipeline` | `outer_body` | integer | 0 | 0 or 1; `ge=0`, `le=1` | No |
| `/pipeline` | `target` | string enum | `original` | `original`, `2.5`, `1`, `0.5` | No |
| `/pipeline` | `speed` | string enum | `normal` | `normal`, `fast`, `fastest` | No |
| `/pipeline` | `higher_order_resampling` | boolean | false | Framework boolean query parsing; use `true`/`false` | No |
| `/ct-enhancement` | `target` | string enum | `original` | `original`, `2.5`, `0.5`, `1` | No |

No body is declared. Additional JSON/query properties are not forwarded into the script; the application has no explicit unknown-query rejection policy. Enum spellings are exact: `target=1.0` is not the declared `1`. Exact alternate boolean spellings/error details depend on the deployed validator and were not HTTP-tested. [Declarations](../../api/index.py#L155).

`target=2.5` aliases the native acquisition; it does not enforce 2.5 mm isotropic spacing. For segmentation, `1`/`0.5` select existing canonical named, validated volumes and do not run enhancement first. For enhancement, original/2.5 validates the original CT with no interpolation; the other targets use distinct source implementations. [Selection](../../solidbody_pipeline/slicer_support.py#L70), [enhancement generator](../../api/index.py#L94).

## Exact request form without credentials

```http
GET /pipeline?target=original&speed=normal&outer_body=1&higher_order_resampling=true HTTP/1.1
Host: scripts-iitmed.vercel.app
Authorization: Bearer <TOKEN>
Accept: text/plain
```

```http
GET /ct-enhancement?target=1 HTTP/1.1
Host: scripts-iitmed.vercel.app
Authorization: Bearer <TOKEN>
Accept: text/plain
```

Generate queries with a URL encoder. The current contract carries no CT, local path, node ID or voxel payload. The backend's version field is `1.0.0`, not a configuration-schema or script-build version. [Application declaration](../../api/index.py#L10).

## Error behavior

| Status | Current behavior | Evidence/limit |
|---|---|---|
| 401 | JSON `{"detail":"Invalid or missing bearer token"}` and `WWW-Authenticate: Bearer` | Explicit handler branches at lines 177-182 and 196-201 |
| 422 | Default FastAPI query validation; typical `{"detail":[{"loc":["query","target"],"msg":"...","type":"..."}]}` | Declared enum/bounds/types; exact text depends on Pydantic |
| 500 | Unhandled script-generation/file-read error; no application error envelope | Builders do not catch those errors |
| 404 | Framework unknown-path behavior | No catch-all application route; deployment rewrite forwards to FastAPI |
| 405 | Framework unsupported-method behavior expected, including POST to custom GET routes | No POST handler declared |

No guarantees are made about auth-versus-validation error precedence when both inputs are invalid. Builder `ValueError`s are not explicitly translated to application JSON errors; typed routes ordinarily reject those invalid public values before generation.

Slicer validation errors, insufficient local RAM, CLI failures and user skips happen after the completed HTTP request. They are shown locally, sometimes caught without a raised outer exception. They cannot become HTTP errors from that already returned script. [Runtime error branches](../../solidbody_pipeline/pipeline.py#L477).

## Framework endpoints

`FastAPI(...)` leaves its default setup enabled: GET/HEAD `/openapi.json`, `/docs`, `/redoc`, `/docs/oauth2-redirect`. No application auth dependency is attached to these documentation routes. Their content types are JSON for OpenAPI and HTML for the UI/redirect pages. This is source/framework-derived, not a live deployment observation. [Pinned FastAPI setup source](https://github.com/fastapi/fastapi/blob/0.115.0/fastapi/applications.py).

OpenAPI describes typed public inputs and HTTP security. It is a partial discovery mechanism, but has no custom GUI sections, presets, conditional controls or complete internal-processing configuration metadata. The live `/openapi.json` could not be retrieved by the web tool. No production token was sent for discovery. Local HTTP execution checks were not completed because of available environment dependency conflicts; source-based assertions are not labeled runtime measurements.
