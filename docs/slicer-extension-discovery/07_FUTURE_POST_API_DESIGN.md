# Future POST API — proposed, not implemented

Use `POST /pipeline` alongside existing `GET /pipeline`; routing by method permits coexistence. This is a script-generation request, not a server-side CT upload or inference job. Keep existing GET parameter semantics unchanged. Current handlers and generation functions are in [api/index.py](../../api/index.py); no POST route exists there.

[proposed-post-contract.json](proposed-post-contract.json) defines the proposed envelope, example, artifact requirements and error shape. [proposed-gui-schema.json](proposed-gui-schema.json) provides one proposed backend configuration definition. The configuration object is intentionally generic in the outer request schema; a mandatory second validation phase applies the selected pipeline's immutable configuration schema. This permits arbitrary future backend-defined keys without making the request unvalidated.

Required envelope fields identify API version, pipeline, configuration version/revision, request UUID, configuration values and opaque input bindings. Optional client capability data, preset version and output bindings are supported by the proposed envelope. Output roles must be explicitly declared by metadata before use. Nested objects, arrays and null are legal only where the selected field schema permits them. An absent field receives a default if defined; explicit null never means default automatically. Store numbers and booleans as JSON numbers/booleans, not strings. Preserve enum types. Reject nonfinite numbers, duplicate JSON keys and excessive nesting/size.

Example configuration begins with the existing four settings, preserving `outer_body` as integer 0/1. The user's earlier illustrative boolean must not silently redefine the old integer contract. Additional `manual_body` and `air` groups in the proposed metadata demonstrate future exposure of internal settings; current GET does not support these groups. Do not send arbitrary inventory constants until the backend implements and validates their mapping.

## Request construction and validation

1. Fetch and verify metadata; retain its exact pipeline/schema revision.
2. Collect typed widget values by JSON Pointer and local input bindings by declared role.
3. Resolve defaults → versioned preset → explicit overrides. Recursively merge objects; replace arrays. Omit inactive fields according to metadata policy.
4. Validate with the supported JSON Schema dialect and supported declarative dependencies. Backend remains authoritative.
5. Send the envelope with `Content-Type: application/json`, `Accept: application/json` and an Authorization header. Do not put tokens in URLs.
6. Backend authenticates/authorizes, checks request limits and compatibility, resolves the exact schema/preset, normalizes and validates again, maps allowed values to trusted generation functions and returns effective configuration plus an artifact.

The backend must not convert configuration into Python by string interpolation. Keep source modules trusted and serialize validated data using JSON or safe literal serialization. Existing source bundling can be reused, but current `run_pipeline` accepts only four public controls; exposing additional settings needs an explicit mapping/application adapter before execution.

## Response and errors

Return 200 JSON containing request identity, schema revision, effective configuration and a signed script artifact. The manifest binds the exact UTF-8 script hash and byte count, source revision, effective configuration hash, request identity, expiry and runtime requirements. Verify before compiling or executing. A request UUID supports correlation, not proof that local execution is idempotent; do not automatically rerun a script after an ambiguous client failure.

Return structured JSON errors with stable codes, safe messages and JSON Pointer field paths. Use 422 for invalid values, 409 for stale revisions and appropriate auth/limit/service statuses listed in the contract. The proposed error format is not the current FastAPI error format. Do not expose traceback, source text or credentials in server errors.

Execution errors occur locally after HTTP success and need a separate local result/event contract. Existing dialogs/caught exceptions are insufficient for a reliable success signal. CT enhancement should have its own metadata/pipeline identity and may later reuse the same envelope through a proposed POST adapter. Neither a POST enhancement route nor automatic enhancement-before-pipeline is currently implemented.

Design reference: [FastAPI request bodies](https://fastapi.tiangolo.com/tutorial/body/). The current project pins FastAPI 0.115.0; adopting a schema validator/version is a future implementation decision.
