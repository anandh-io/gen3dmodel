# Existing project architecture

**VERIFIED SOURCE**, snapshot `ae2955326f8a9bb514dfc545f060a91026a004b4`, 4 November 2026, Asia/Calcutta. Workspace: `D:/KS_ANANDH/HN_PROJECT/3D_Slicer/3D_Slicer_Scripts`. Application source was not modified. Production revision/behavior is NOT VERIFIED. Proposed interfaces are explicitly identified in the other documents.

The backend is a Python FastAPI ASGI application that reads project source files and returns executable Python. CT processing and inference run in the caller's Slicer installation. No CT upload, remote GPU execution, database or backend processing job is implemented. Sources: [api/index.py:44](../../api/index.py#L44), [api/index.py:94](../../api/index.py#L94).

## Components and entry points

| File / entry | Responsibility |
|---|---|
| `api/index.py:app` | FastAPI application; custom GET routes; shared bearer authentication |
| `build_pipeline_script` | Bundle ordered Python modules; serialize four selected parameters; invoke `run_pipeline` |
| `build_ct_enhancement_script` | Select original-validation, 1 mm or 0.5 mm workflow; bundle its source and entry |
| `SolidBody.py` | Local segmentation entry; original, normal, manual body, higher-order false |
| `CT_Interpolated_1mm.py` | Local 1 mm interpolation entry |
| `CT_Interpolated_0_5mm.py` | Local 0.5 mm entry with explicit output name/spacing |
| `Check_Unused_Voxels.py` | Independent voxel audit; optional separate diagnostic overlay; no API endpoint |
| `solidbody_pipeline/config.py` | 29 source declarations, including two dormant legacy values |
| `pipeline.py:run_pipeline` | Scene selection/resume, stages, confirmations, display, errors |
| `slicer_support.py` | CT selection, geometry/HU/provenance validation, display synchronization, editor effects |
| `body.py` | Manual/AI body, external envelope, voxel skin, compressed envelope persistence |
| `totalsegmentator.py` | CLI invocation, fingerprint cache, file auditing, import, class grouping |
| `bone.py` | Sequential specialists; Bone, Eyes/optic nerves, Parotid and jugular aggregation |
| `air_fat.py` | CT-derived Air, size filter, residual fill |
| `partition.py` | Priority ownership and final mask coverage verification |
| `progress.py` | Bounded parser of known CLI phases and inference windows |
| `tests/` | 44 tests in ten files; mocks, geometry arrays, AST/bundle checks |

These are source entry points, not independently available HTTP operations. Complete source-file hashes/line counts are preserved in [current-api-contract.json](current-api-contract.json).

## End-to-end flow

```mermaid
sequenceDiagram
    participant C as Slicer caller
    participant A as FastAPI backend
    participant F as Deployed source files
    participant S as Local Slicer runtime
    participant T as Local TotalSegmentator CLI
    C->>A: GET query and bearer header
    A->>A: Validate declared query and credential
    A->>F: Read ordered module sources
    A-->>C: UTF-8 text/plain Python script
    C->>S: Execute received source
    S->>S: Resolve scene input, validate, create/resume output
    S->>T: Local NIfTI input and model invocation
    T-->>S: Local mask files and logs
    S->>S: Audit, import, group, assign exclusive voxels, display
```

The current console download/exec pattern lives in user execution, not an HTTP client implementation in this repository. The generated code replaces package entries under `sys.modules['solidbody_pipeline']`; concurrent runs and another extension using that package name are potential conflicts. [Generator](../../api/index.py#L44).

## Framework and deployment

[requirements.txt](../../requirements.txt) pins FastAPI 0.115.0 and Uvicorn 0.30.6. [vercel.json](../../vercel.json) uses `@vercel/python` with `api/index.py` and routes `/(.*)` to it. No explicit Python runtime pin, environment configuration, CORS middleware, rate limiter, TLS/HSTS middleware, startup command, job queue or backend persistence is present. Successful inclusion of every bundled source file in the deployed artifact is a release check; the route rewrite does not establish that packaging guarantee.

The server needs only its web stack and source files. Slicer, PythonQt, VTK, NumPy, SciPy and installed model packages belong to local execution; they are not backend imports. There are no JavaScript application sources. JSON is used for deployment, bundling, audit records and stored attributes. [Imports and handlers](../../api/index.py#L1), [runtime imports](../../solidbody_pipeline/pipeline.py#L8).

## Existing documentation and tests

No tracked README or architecture Markdown existed at the inspected snapshot. `investigation_resolution/` is a local directory with no source-document files returned by this inventory. Earlier conversational conclusions are not treated as the current source of truth.

All **44 existing tests passed** using Slicer's Python runtime during this discovery. They cover Air filtering, native/interpolated selection, fingerprint geometry, envelope/skin geometry, CLI progress parsing, script AST/parameter forwarding, CLI/cache settings, terminology-renamed import IDs, specialist sequencing/optic aggregation, voxel partitioning and audit counts. See [tests](../../tests).

These are not live Slicer GUI, live HTTP, deployment-packaging or anatomical-accuracy tests. Local HTTP smoke tests could not be completed: the ordinary Python environment lacked TestClient's HTTPX dependency, while the combined Slicer environment had an AnyIO/typing-extensions incompatibility. No dependency installation or application change was made to resolve that. Source-derived framework behavior is distinguished from observations in 02.

## Main integration constraints

The current pipeline changes layouts, active modules, display properties and scene nodes; it uses modal prompts and creates local cached files. It catches some failures and can return `None` after displaying an error. Completion of `exec` is therefore not reliable evidence of successful segmentation. A future extension needs an explicit local result/event adapter and a run lock. [run_pipeline](../../solidbody_pipeline/pipeline.py#L63), [CLI runner](../../solidbody_pipeline/totalsegmentator.py#L210).
