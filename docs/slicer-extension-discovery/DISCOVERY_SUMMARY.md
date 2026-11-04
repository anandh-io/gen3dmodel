# Backend discovery and Gen3DModel handoff

Source snapshot: `ae2955326f8a9bb514dfc545f060a91026a004b4`, 4 November 2026. This is documentation only: no backend or extension implementation, deployment or application-source changes.

## Start here, extension-building agent

Build the user-specified `gen3dmodel/Gen3DModel/Resources/UI/Gen3DModel.ui` as a stable shell with empty containers for backend-defined controls. [06_DYNAMIC_GUI_ARCHITECTURE.md](06_DYNAMIC_GUI_ARCHITECTURE.md) specifies its suggested object names, connection/authentication area, local input bindings, dynamic settings/presets, validation, execution/progress, logs and results. `Gen3DModel.py` will render metadata and coordinate Slicer execution; CMake files and icon are the other agent's responsibility. None is created here.

**Current backend is not yet ready for fully dynamic POST integration.** The extension shell and generic renderer can be built against the proposed fixtures, but production metadata/POST execution requires the backend changes in [10](10_BACKEND_GAP_ANALYSIS.md). Do not present proposed endpoints or advanced settings as currently available.

## Current backend and GET contract

Python/FastAPI 0.115.0 assembles trusted local source modules into executable Python returned as `text/plain; charset=utf-8`. Processing occurs in local 3D Slicer, not on the backend. Both custom endpoints require a shared Bearer token. Actual credentials are omitted.

| Endpoint | Accepted query settings |
|---|---|
| `GET /pipeline` | `outer_body`, `target`, `speed`, `higher_order_resampling` |
| `GET /ct-enhancement` | `target` only |

| Setting | Type | Current default | Allowed values |
|---|---|---|---|
| `outer_body` | integer | `0` | 0 manual, 1 TotalSegmentator |
| `target` | string | `original` | `original`, `2.5`, `1`, `0.5` |
| `speed` | string | `normal` | `normal`, `fast`, `fastest` |
| `higher_order_resampling` | boolean | `false` | true/false via FastAPI boolean parsing |

Example: `GET https://scripts-iitmed.vercel.app/pipeline?target=original&speed=normal&outer_body=1&higher_order_resampling=true` with `Authorization: Bearer <TOKEN>` supplied separately. Native `original`/`2.5` preserve original spacing; they do not resample to 2.5 mm. Pipeline target 1/0.5 requires a previously created and validated canonical interpolated CT. Enhancement and segmentation are distinct operations.

Current HTTP errors include explicit JSON 401 and framework query-validation 422; generation failures have no custom error envelope. Local inference failures occur after the HTTP response and cannot become an HTTP error. Sources and full formats: [02](02_CURRENT_GET_API_CONTRACT.md), [api/index.py](../../api/index.py).

## Configuration scope and dependencies

Discovery covers 4 distinct public query keys, 29 `config.py` declarations, 41 other module declarations and 37 function-default declarations. These counts include aliases, implementation state and dormant values; they are not 111 independent user settings. [03](03_COMPLETE_CONFIGURATION_INVENTORY.md) lists names, types, defaults, allowed/undeclared constraints, stages, source locations, usages and candidate future fields. [04](04_CONFIGURATION_DEPENDENCIES.md) traces request parsing through generated calls and runtime outputs.

Important current defaults include one outward skin voxel layer, 10 mm skin opening-close radius, Air threshold -150 HU and Air minimum island size **1000 voxels**. Earlier conversation values do not override the checked source. Skin voxel thickness depends on CT spacing. Public speed changes total/body quality, while specialist tasks stay normal. The higher-order flag concerns TotalSegmentator resampling; enhancement helpers themselves use linear interpolation. Eye aggregation includes left/right optic nerves. Internal names, class ordering, provenance and cache values must not all become editable controls.

## Proposed dynamic integration

Authenticated proposed `GET /api/config/schema?pipeline_id=solidbody` returns versioned JSON Schema plus declarative UI metadata, presets, dependencies and local input-role descriptors. Generic Qt widgets bind to JSON Pointer paths. Defaults, options, constraints and visibility come from metadata; the renderer does not permanently know setting names. Optional dynamic option services must use trusted same-origin descriptors. Unsupported required semantics block execution.

Proposed `POST /pipeline` accepts API/pipeline/schema identity, request UUID, arbitrary backend-defined `configuration`, optional preset/client data, and opaque local input bindings. Validate the envelope, then the selected pipeline schema and server rules. Merge defaults → preset → explicit values and return effective configuration. Local MRML node objects/CT data stay in Slicer. Example and machine-readable contracts: [proposed-gui-schema.json](proposed-gui-schema.json), [proposed-post-contract.json](proposed-post-contract.json).

The proposed response is JSON containing a signed script artifact and manifest. Verify origin, content type/limits, independent trusted signature, exact hash/length, request/configuration identity, source revision and expiry before local main-thread execution. A signature establishes publisher provenance, not safe code or isolation from a compromised signing backend. See [09](09_AUTHENTICATION_AND_SECURITY.md).

## Minimum work and remaining decisions

Implement a central configuration registry → metadata endpoint/revisions → POST normalization/validation → signed artifacts/structured errors → explicit input/output/progress/result adapter → qualified integration tests. Preserve GET during migration. Cancellation and option services can follow later if advertised unsupported initially. [11](11_GET_TO_POST_MIGRATION_PLAN.md) defines regression tests and retirement criteria.

Resolve supported Slicer/OS/package/model versions through a test matrix; decide exposed advanced settings, managed credential/signing-key lifecycle, confirmation/cancellation policy, cache retention and safe local input binding. Current scene-name selection, inherited AI-body widget options, modal prompts and caught runtime errors prevent a generic GUI from reliably controlling execution without adapter work. See [12](12_SLICER_RUNTIME_REQUIREMENTS.md).

## Evidence and verification limits

All 29 inventoried source/config/test files were inspected; the current contract records their hashes and source revision. Existing 44 tests passed under Slicer's Python runtime. Documentation checks cover JSON parsing, local links, source-manifest hashes, credential omission and proposed example/default consistency. These do not constitute a full JSON Schema conformance certification or live Slicer GUI/model run. No complete HTTP/deployment test was achieved because available local web-client environments had dependency conflicts and live OpenAPI retrieval was unavailable. Deployment behavior and broad compatibility remain unverified.

## Deliverables

| File | Purpose |
|---|---|
| [01_EXISTING_PROJECT_ARCHITECTURE.md](01_EXISTING_PROJECT_ARCHITECTURE.md) | Source map, entry points, deployment, tests |
| [02_CURRENT_GET_API_CONTRACT.md](02_CURRENT_GET_API_CONTRACT.md) | Existing endpoints, auth, queries, responses, errors |
| [03_COMPLETE_CONFIGURATION_INVENTORY.md](03_COMPLETE_CONFIGURATION_INVENTORY.md) | Public/internal values, exact defaults, usages |
| [04_CONFIGURATION_DEPENDENCIES.md](04_CONFIGURATION_DEPENDENCIES.md) | Parsing, validation and downstream effects |
| [05_SCRIPT_GENERATION_AND_EXECUTION.md](05_SCRIPT_GENERATION_AND_EXECUTION.md) | Bundling and local execution flow |
| [06_DYNAMIC_GUI_ARCHITECTURE.md](06_DYNAMIC_GUI_ARCHITECTURE.md) | Main Gen3DModel.ui and renderer handoff |
| [07_FUTURE_POST_API_DESIGN.md](07_FUTURE_POST_API_DESIGN.md) | Proposed request/response/error design |
| [08_DYNAMIC_METADATA_SCHEMA.md](08_DYNAMIC_METADATA_SCHEMA.md) | Schema/UI/dependency/preset semantics |
| [09_AUTHENTICATION_AND_SECURITY.md](09_AUTHENTICATION_AND_SECURITY.md) | Existing security and proposed trust model |
| [10_BACKEND_GAP_ANALYSIS.md](10_BACKEND_GAP_ANALYSIS.md) | Capability classifications and minimum changes |
| [11_GET_TO_POST_MIGRATION_PLAN.md](11_GET_TO_POST_MIGRATION_PLAN.md) | Transition, tests and retirement |
| [12_SLICER_RUNTIME_REQUIREMENTS.md](12_SLICER_RUNTIME_REQUIREMENTS.md) | Local dependencies, scene/runtime constraints |
| [current-api-contract.json](current-api-contract.json) | Verified source contract and manifest |
| [proposed-gui-schema.json](proposed-gui-schema.json) | Nonimplemented metadata fixture |
| [proposed-post-contract.json](proposed-post-contract.json) | Nonimplemented POST contract/example |
| DISCOVERY_SUMMARY.md | This entry point and complete deliverable index |
