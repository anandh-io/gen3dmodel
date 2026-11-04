# Gen3DModel UI handoff — proposed, not implemented

The other agent owns this extension layout:

```text
gen3dmodel/
├── CMakeLists.txt
├── gen3dmodel.png
└── Gen3DModel/
    ├── CMakeLists.txt
    ├── Gen3DModel.py
    └── Resources/UI/Gen3DModel.ui
```

Do not put pipeline-specific controls permanently into `Gen3DModel.ui`. The UI file is a stable shell; `Gen3DModel.py` supplies a generic schema renderer and local execution adapter. No extension files are created by this discovery task.

## What to keep in Gen3DModel.ui

These are proposed object names for the implementing agent, not existing widgets.

| UI area | Suggested object names | Contents and responsibility |
|---|---|---|
| Connection | `backendUrlLineEdit`, `connectionStatusLabel`, `connectButton`, `refreshSchemaButton` | Backend address, connection/schema status, retry/refresh. Use an approved HTTPS origin; do not ship a credential in the UI file. |
| Authentication | `signInButton`, `signOutButton`, `authenticationStatusLabel` | Credential flow/status. If temporary token entry is required, use password echo and avoid saving it with configurations. |
| Operation | `pipelineComboBox`, `presetComboBox`, `presetDescriptionLabel` | Backend-provided pipelines/presets, never a permanent list of pipeline settings. |
| Local inputs | `inputBindingsContainer` | Dynamically created Slicer node selectors from input-role metadata; node objects remain local. |
| Settings | `configurationScrollArea`, `configurationContainer`, `configurationFormLayout` | Empty container populated from fetched schema. Basic/advanced sections, nested groups and validation messages live here. |
| Settings actions | `resetDefaultsButton`, `loadConfigurationButton`, `saveConfigurationButton`, `showAdvancedCheckBox` | Generic actions over the schema/value model. |
| Validation | `validationSummaryLabel`, `validationMessagesContainer` | Field errors plus a concise summary. Focus the first invalid visible control. |
| Execution | `runButton`, `cancelButton`, `executionStateLabel`, `stageLabel`, `progressBar`, `elapsedTimeLabel` | State, stage, real progress where available, elapsed time, cooperative cancellation when supported. |
| Logs | `logPlainTextEdit`, `copyLogButton` | Bounded, redacted local logs; no tokens or patient-identifying paths in default copied reports. |
| Results | `resultsContainer`, `showResultsButton` | Actual output nodes and completion/failure audit summary from the local adapter. |

The static file can use Slicer collapsible sections and layouts. It should resize with the module panel. Store semantic role/object names, not backend defaults, enums, numeric bounds or dependency expressions in the `.ui` file.

## Generic renderer responsibilities in Gen3DModel.py

| Schema/semantic metadata | Widget |
|---|---|
| Boolean | `QCheckBox` |
| Enum / labeled `oneOf` constants | `QComboBox`, retaining typed values in item data |
| Integer | `QSpinBox`, or validated text when bounds exceed Qt integer limits |
| Number | `QDoubleSpinBox` with explicit precision and permitted range |
| String | `QLineEdit`; metadata may request multiline `QPlainTextEdit` |
| Local file/directory role | Slicer-compatible path selector; never interpret a backend URL as a local path |
| Local volume role | `qMRMLNodeComboBox` filtered to the declared supported node class |
| Object | Nested form/group; optional objects have an explicit inclusion toggle |
| Array | Repeatable row editor with add/remove/reorder and item validation |
| Nullable value | Explicit unset/null/value state; do not equate `null`, `false`, zero and absence |
| Discriminated alternatives | Choice selector plus the selected branch's form |

Bind widgets to JSON Pointers in a separate value model. Discover sections/order/help/read-only flags from UI annotations. Resolve dependencies using a small declarative operator interpreter, not `eval`, Python callbacks, or executable metadata. Reject dependency cycles and unsupported required renderer features with an actionable compatibility message.

Populate defaults recursively, then merge a selected preset, then explicit overrides. Replace arrays rather than concatenating them. Apply the schema's declared inactive-field policy; preserve hidden edits only in local draft state and omit inactive fields from the submitted request. Recompute visibility, enablement, dynamic options and validation when dependencies change. Dynamic options must be same-origin allowlisted metadata services, versioned and validated again by the backend.

Reset uses the current schema defaults. Save configuration values with pipeline/schema/preset revisions, without credentials or patient data. Restore validates against that revision; migration requires backend-supplied declarative mapping or user review, never silent key guessing. Refresh schema without discarding edits: show changed/removed fields, validate retained values and require resolution before Run. Unknown keys are rejected or quarantined for review, not silently submitted. Ordinary new fields of supported schema types require no renderer change; new widget semantics or validation features can require an extension update.

## Current GET adapter versus future dynamic mode

Current source exposes no metadata endpoint. An interim GET form can only use a clearly versioned, source-derived bundled description of the four existing parameters; it cannot honestly claim automatic discovery. See [02](02_CURRENT_GET_API_CONTRACT.md). Do not enable advanced internal settings simply because they appear in the inventory: the GET API does not accept them.

Future mode fetches authenticated metadata, creates controls, validates values, posts a generic envelope, verifies the returned artifact and executes through a local adapter. The configuration model must not branch on names such as `target` or `speed`. Only a backend-specific legacy adapter may translate the old four GET fields during migration.

## Execution state and progress

Use states `disconnected → loading_schema → ready → validating → requesting_script → verifying_script → running → completed/failed/cancelled`. Disable concurrent runs and schema-changing actions while running. Network work may run off the GUI thread; MRML, Qt and the current pipeline must run on Slicer's main thread. Do not put `exec` in a worker thread to avoid a frozen UI.

Show stage and elapsed time even when percentage is unknown. Use an indeterminate bar for unknown work and label a subprocess percentage as that task's percentage. Do not invent total progress from nine equal stages. Current parsing and dialogs are in [progress.py](../../solidbody_pipeline/progress.py) and [pipeline.py](../../solidbody_pipeline/pipeline.py); integration requires an adapter to avoid duplicate dialogs and expose events. Current scripts have no cancellation contract; leave Cancel disabled with an explanation until cooperative cancellation and subprocess cleanup exist. A 200 response means script generation succeeded, not segmentation success.

## Acceptance criteria for the implementing agent

1. The `.ui` file contains containers and generic actions, with no fixed processing controls.
2. A schema fixture adds/removes a supported field without editing Python or `.ui` source.
3. Typed enums, null/absence, nested objects, repeated fields, dependencies, presets and backend field errors round-trip correctly.
4. Untrusted responses, unsupported schema features and stale revisions cannot execute.
5. Local input bindings determine the actual processed node; scene selection cannot silently substitute another CT.
6. Success reflects the local output/audit result; stage, elapsed time and honest progress remain visible.

This file is the main UI handoff. [07](07_FUTURE_POST_API_DESIGN.md), [08](08_DYNAMIC_METADATA_SCHEMA.md), [09](09_AUTHENTICATION_AND_SECURITY.md) and [12](12_SLICER_RUNTIME_REQUIREMENTS.md) define the supporting contracts and runtime boundaries.
