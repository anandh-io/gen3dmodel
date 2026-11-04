# Dynamic metadata — proposed, not implemented

Propose authenticated `GET /api/config/schema?pipeline_id=solidbody`. Return an immutable schema revision, API/metadata versions, pipeline identity, input/output roles, sections, presets, supported renderer features and a JSON Schema 2020-12 configuration schema. Use ETag for refresh and conditional retrieval. A future authenticated pipeline catalog can list available pipeline identities; current backend has no such catalog.

[proposed-gui-schema.json](proposed-gui-schema.json) is a metadata document containing a standard `configuration_schema`, not itself a claim that an endpoint exists or that every internal setting is writable. Defaults for the four public fields match current source. Proposed manual/air fields expose a small subset of existing internal defaults. Proposed bounds are marked; the complete inventory remains [03](03_COMPLETE_CONFIGURATION_INVENTORY.md). Internal names, cache versions, class mappings and security values stay backend-owned unless deliberately exposed later.

## Data and UI contract

Use `type`, `properties`, `required`, `enum` or labeled `oneOf` constants, numeric bounds, `multipleOf`, string lengths/patterns, array item schemas/counts/uniqueness, `$defs`/local `$ref`, and conditional `if/then/else` for actual constraints. Defaults are annotations: renderer/server must explicitly apply them. `required` belongs to the containing object. Optional values and nullable types are distinct. Unknown configuration keys fail validation with `additionalProperties: false` at configuration boundaries.

UI annotations provide label/title, description, section, order, widget hint, tooltip, placeholder, help, advanced status, read-only state, display increment, visibility, enablement and options-source descriptor. Use schema `readOnly` as an annotation and enforce write restrictions on the server. Backend-provided current values, if needed, belong to a separate versioned value document and never mutate schema defaults.

The renderer maps types and semantic roles to its supported widget registry. Numeric `x-ui.step` is an editor increment; only `multipleOf` constrains submitted values. Do not invent a backend minimum because a Qt spin box has a default limit. Use a validated numeric editor when a value cannot be represented safely by the selected widget.

## Dependencies and dynamic options

The proposed condition language uses JSON Pointer paths and a bounded operator set: `eq`, `neq`, `in`, `exists`, `and`, `or`, `not`. Composite operators contain child conditions; no code, regex execution callbacks, imports, shell commands or arbitrary URLs are permitted. Evaluate against the normalized draft model. Reject cycles, missing required dependency references and incompatible operators. Schema conditions enforce validity; UI conditions improve presentation and cannot authorize an invalid combination.

Example: manual-body settings are visible only when `outer_body` equals 0. The sample schema also rejects a submitted manual-body group when `outer_body` is 1. Resolve defaults before this rule. Omit inactive groups from serialized configuration; retain edits only in draft state. Apply the same normalization order on both sides.

Optional proposed `GET /api/config/options` supports dependent dropdowns using an allowlisted option-source identifier, schema revision and declared dependency values. It must return typed values with labels and an option revision. Restrict to the approved origin; no unrestricted metadata-provided URL fetching. Cache by schema/dependencies and invalidate when either changes. Backend must revalidate submitted choices against current authorized options.

Mutually exclusive choices should use discriminated `oneOf` branches or schema exclusions. Nested objects create nested groups; arrays create repeatable editors. Optional groups distinguish omitted from present-empty. A generic renderer must support these structures even though the initial SolidBody example does not need every widget type. Server-only cross-field rules return field errors; unsupported mandatory client rules block execution rather than being silently ignored.

## Presets and compatibility

Presets have immutable IDs/versions, descriptions, values and override policy. The example introduces a proposed `default` preset; there is no current preset service. Merge defaults, preset and explicit values in that order. If a preset prohibits overrides, the server enforces it.

API version, metadata version, configuration schema version and immutable revision serve different purposes. Renderer feature negotiation must reject unsupported required features. Do not infer compatibility from a version string alone. Supported Slicer version range is currently unknown; the observed 5.12.4 installation is not a tested supported range. Publish that range only after runtime qualification. Mark deprecated fields with replacements and retirement dates; retain old revisions during transition. Removed or renamed fields require an explicit migration policy.

Limit metadata depth, size, reference recursion and option counts. Resolve local references only by default; external schema references need an allowlisted trusted registry. Unrecognized optional presentation hints may fall back to a standard supported widget; unrecognized validation semantics must not be treated as valid.

Standards: [JSON Schema 2020-12 validation](https://json-schema.org/draft/2020-12/json-schema-validation), [conditional schemas](https://json-schema.org/understanding-json-schema/reference/conditionals). These inform the proposal; they are not features already implemented by this backend.
