# GET-to-POST migration plan — no implementation in this task

## 1. Freeze and test existing behavior

Use [current-api-contract.json](current-api-contract.json) and [02](02_CURRENT_GET_API_CONTRACT.md) as the source-derived baseline. Add HTTP contract tests for authenticated success, invalid/missing auth, query validation, defaults, original/2.5 alias semantics and response type. Current tests passed but do not establish HTTP/deployed behavior. Preserve both current GET routes and their defaults.

## 2. Centralize exposed configuration

Create a registry owning public types/defaults/options, conditional rules, preset definitions, schema revision and trusted mappings to generation/runtime functions. Adopt the current four parameters first. Explicitly decide which internal settings become writable; do not expose all 29 configuration declarations or implementation constants wholesale. Preserve dormant/internal settings as such.

Generate GET query compatibility validation and future JSON configuration definitions from the same authoritative domain definitions where possible. Transport parsing differs, but shared normalized domain validation must not diverge. Changes to defaults or semantics require versioning, not accidental drift.

## 3. Publish metadata without breaking GET

Implement proposed authenticated schema retrieval, immutable revisions, ETags and renderer-feature requirements. Add a pipeline catalog only if needed for multiple operations. Test a generic renderer with schema fixtures before relying on production metadata. The extension's static `.ui` shell can be built now from [06](06_DYNAMIC_GUI_ARCHITECTURE.md); dynamic execution is blocked on missing contracts.

## 4. Introduce POST and trusted artifacts

Add `POST /pipeline` with strict envelope validation, selected-schema validation, preset normalization, compatibility checks and structured errors. Reuse source bundling after safe mapping of validated settings. Keep `GET /pipeline` and `GET /ct-enhancement` unchanged. Distinguish script generation from local execution; do not introduce an unnecessary remote inference queue.

Implement signed manifest/artifact responses and independent key provisioning. Add tamper, expired-artifact, wrong-request, wrong-config, wrong-source and unknown-key tests. Never use a server-provided hash alone as publisher verification.

## 5. Integrate local execution

Implement explicit input-role binding and output/event adapters. Remove reliance on uncontrolled TotalSegmentator widget state. Define confirmation handling, main-thread scheduling, run lock, failure signaling and partial-output behavior. Add cancellation only when actual cooperative cleanup is supported. Version full effective configuration in resume/cache identity.

Test original, 1 mm and 0.5 mm workflows separately. Enhancement creates interpolated volumes; pipeline target selection alone does not create them. Include ambiguous scenes, conflicting output names, memory failures, missing models, empty model labels and repeated runs.

## 6. Transition and retirement

Run old/new clients concurrently with redacted request/revision metrics. Publish a deprecation window and migration guide; do not log tokens or CT content. Keep supported old schema revisions immutable. Reject stale unsupported revisions with a refreshable conflict/retirement error instead of silently reinterpreting settings.

Retire GET only after supported clients migrate, equivalent settings produce validated equivalent generated behavior, new schema/preset/artifact/runtime tests pass, deployment compatibility is qualified, usage shows no required legacy clients, and the announced support window ends. Keep rollback and previously signed release policy explicit.

## Required future tests

Schema validation and valid/invalid examples; every published default/preset valid; boundary and cross-field rules; hidden fields omitted consistently; null versus absence; unknown keys; nested/array round-trip; schema addition/removal; preset revision mismatch; local input binding; credential redaction; structured errors; signature canonicalization vectors; GET regression tests; GUI main-thread/progress/outcome integration; model cache invalidation. Broader anatomical and clinical validation is a separate qualification activity.
