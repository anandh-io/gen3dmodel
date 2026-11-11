# API reference

Base URL: `https://scripts-iitmed.vercel.app`. The server only generates code and downloads; CT data and processing remain inside Slicer.

## Endpoints

| Method | Path | Auth | Returns |
| --- | --- | --- | --- |
| GET | `/ui` | Public | Python UI with current configuration schema/defaults |
| POST | `/pipeline` | Public | Validated configuration and processing artifact |
| GET | `/pipeline` | Public | Legacy processing script with four query options |
| GET | `/ct-enhancement?target=1` | Public | CT interpolation script |
| GET | `/api/config/schema` | Bearer key | Configuration schema, defaults and UI sections |
| GET | `/extension/download` | Browser Basic login | Fresh extension ZIP |
| GET | `/module.py` | Public | Small Slicer loader |
| GET | `/install.py` | Public | Bootstrap installer |
| GET | `/icon.png` | Public | Module icon |

`/extension.zip` remains an alias for old links. Download responses disable caching. The ZIP contains only extension files and installation instructions; it is generated from current deployed files for each request. Extract it before installation; it is a source ZIP, not a prebuilt Slicer Extension Manager package.

## Authentication

Processing routes require no API key. The configuration schema route retains Bearer authentication. ZIP downloads use HTTP Basic authentication: username `GEN3DMODEL_DOWNLOAD_USERNAME` (default `gen3dmodel`) and password `SOLIDBODY_API_TOKEN`. A missing/invalid ZIP login returns 401 with a Basic challenge so Chrome displays its credentials popup. Browsers can remember credentials within the session.

No key is embedded in downloaded files. Missing server authentication configuration returns 503 after credentials are supplied. Missing/invalid credentials return 401. UI/bootstrap requests require no credentials.

## POST /pipeline

Content type: `application/json`. An empty body or `{}` uses pipeline defaults.

```json
{
  "schema_version": "1.0.0",
  "configuration": {
    "target": "original",
    "speed": "normal",
    "outer_body": 0,
    "higher_order_resampling": false
  }
}
```

Only supplied fields override defaults. Fields use exact names and JSON types. Explicit zero, false and null values are preserved. Unknown fields, duplicate keys, invalid types, unsupported schema versions and nonfinite numbers are rejected. Request limit: 1 MiB. Consult `/api/config/schema` for the current complete field list and constraints; the schema is generated from pipeline source rather than stored as a second JSON copy.

The response contains `request_id`, `schema_version`, `effective_configuration` and `artifact`. The artifact has `media_type`, `encoding`, `script`, UTF-8 `byte_length` and `sha256`. The UI checks the effective settings against those submitted; the loader verifies byte length and digest before execution. Code is trusted based on the configured HTTPS server; a digest is not a publisher signature.

Examples: [defaults](examples/request-default.json), [partial overrides](examples/request-partial.json).

Errors use `{"error": {"code": "...", "message": "...", "fields": []}}` for POST and schema routes. Malformed JSON returns 400; oversized requests 413; unsupported content types 415; invalid settings 422; script-generation failures 500. Authentication and legacy GET errors retain their HTTP status and headers.

## Legacy query options

`GET /pipeline` accepts `target` (`original`, `2.5`, `1`, `0.5`), `speed` (`normal`, `fast`, `fastest`), `outer_body` (0 or 1) and `higher_order_resampling` (boolean). Defaults are original/normal/0/false. The original/2.5 target retains the acquired CT grid; 1 and 0.5 require the corresponding validated interpolated CT. Specialist models retain normal quality.

`GET /ct-enhancement` accepts the same target choices. Original/2.5 preserves the input; 1 and 0.5 create isotropic interpolated outputs. This is separate from model inference spacing and higher-order segmentation reconstruction.

## Deployment

Set `GEN3DMODEL_PUBLIC_URL` to change the public HTTPS origin embedded in downloads. Set the token and optional download username through server environment variables. Deploy the whole Scripts project; no external extension folder is read at runtime.
