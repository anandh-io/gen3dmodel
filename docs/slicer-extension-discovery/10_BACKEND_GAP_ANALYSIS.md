# Backend gap analysis

Classifications concern the checked source snapshot, not verified deployed behavior. Sources: [API](../../api/index.py), [configuration](../../solidbody_pipeline/config.py), [pipeline](../../solidbody_pipeline/pipeline.py), [progress](../../solidbody_pipeline/progress.py), [tests](../../tests).

| Capability | Classification | Evidence / minimum future work |
|---|---|---|
| Dynamic configuration metadata | MISSING | No metadata route; publish a versioned registry and UI annotations. |
| JSON Schema | PARTIALLY IMPLEMENTED | FastAPI derives OpenAPI query schemas; no complete pipeline configuration schema or renderer metadata. Add explicit configuration schemas. |
| Dynamic option values | MISSING | Literal query enums and internal constants; introduce versioned authorized option sources only where needed. |
| POST request support | MISSING | Only GET custom routes; add a POST adapter while preserving GET. |
| JSON payload validation | MISSING | No declared JSON request model; validate envelope and selected configuration in two phases. |
| Configuration versioning | PARTIALLY IMPLEMENTED | Internal provenance/profile/mapping versions exist, but no public configuration revision or migration policy. |
| Preset management | MISSING | Speed modes are not a preset registry; add versioned presets and merge/override semantics. |
| Conditional fields | PARTIALLY IMPLEMENTED | Runtime branches exist, including manual versus AI body; no discoverable UI dependencies. |
| Cross-field validation | PARTIALLY IMPLEMENTED | Runtime input/geometry/class-priority constraints exist; no centralized request-time cross-field validation contract. |
| Structured errors | PARTIALLY IMPLEMENTED | HTTPException/FastAPI validation errors exist; runtime dialogs/logs lack a unified typed result. |
| Script integrity verification | MISSING | Plain generated Python response; no signed artifact manifest/client verifier. |
| Pipeline progress reporting | PARTIALLY IMPLEMENTED | Local Qt dialog and subprocess parsing; no reusable event interface or remote status service. |
| Cancellation | MISSING | No current cancellation contract; add cooperative checkpoints, process cleanup and explicit partial-output policy. |
| Compatibility checking | PARTIALLY IMPLEMENTED | CT/model geometry and source validation exist; no extension/API/schema/runtime capability negotiation. |
| Configuration discovery | PARTIALLY IMPLEMENTED | Public four-query OpenAPI definitions; internal configuration not exposed as machine-readable user settings. |
| Automated contract testing | PARTIALLY IMPLEMENTED | 44 array/mock/AST tests; no completed HTTP client, metadata/POST/signature or GUI integration suite. |
| Authentication | EXISTING | Shared Bearer comparison in both handlers. Managed secrets, identity/scopes/expiry and lifecycle controls require work. |
| Authorization beyond shared token | MISSING | No per-operation/user policy in source. |
| Deployment correctness | UNKNOWN | Build/routing files inspected; live deployment/environment not qualified. |
| Explicit local input/output binding | PARTIALLY IMPLEMENTED | Scene-based selection and canonical names; add binding adapter so a selected UI input is authoritative. |
| Reproducible body AI options | PARTIALLY IMPLEMENTED | Body task sets some widget options but inherits others from external TotalSegmentator GUI state. Set or explicitly report all relevant options. |
| Structured completion result | MISSING | Runtime catches some failures and can return without raising; add typed outcome/events and actual output IDs. |
| Full configuration cache invalidation | PARTIALLY IMPLEMENTED | Resume metadata covers some settings; derive a normalized effective-configuration fingerprint for future writable settings. |

## Minimum backend changes before claiming fully dynamic operation

1. Centralize exposed settings, defaults, validation, dependencies and script mappings in one registry; inventory constants do not automatically become public.
2. Publish authenticated metadata and schema revisions. Declare capabilities and supported renderer/runtime requirements honestly.
3. Add POST envelope/configuration validation and normalized effective-configuration responses, reusing trusted generation logic.
4. Deliver verifiable signed artifacts and structured safe errors. Provide an independent verification-key distribution policy.
5. Add a local execution adapter contract for explicit node bindings, progress, outcomes and run ownership. Refactor interactive prompts only in a later implementation task.
6. Qualify schema/default/preset consistency, GET compatibility, artifact verification and representative Slicer runs before enabling execution in production.

Cancellation, dynamic remote options and file export can be deferred if metadata accurately marks them unsupported and UI controls reflect that. Metadata, authoritative configuration validation and a working generation-to-runtime mapping cannot be deferred for a genuinely dynamic configuration UI.
