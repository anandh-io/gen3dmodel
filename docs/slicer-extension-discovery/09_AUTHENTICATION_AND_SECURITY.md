# Authentication and trusted execution

## Existing behavior

[api/index.py](../../api/index.py) defines `HTTPBearer(auto_error=False)` and compares the supplied token with a hardcoded shared token using `secrets.compare_digest`. Both custom GET handlers explicitly return 401 with `Invalid or missing bearer token` and `WWW-Authenticate: Bearer` when authentication fails. The credential is deliberately omitted from this documentation and machine-readable inventory.

There is no source-defined per-user identity, role authorization, token expiry/rotation flow, rate limit, signing key, script signature verification, or client implementation. FastAPI's framework documentation routes do not inherit the handlers' authentication dependencies. See [02](02_CURRENT_GET_API_CONTRACT.md) for framework routes. [vercel.json](../../vercel.json) declares routing/build configuration; it does not establish a complete TLS or access-control policy. The supplied deployment URL uses HTTPS, but deployed behavior and infrastructure settings were not verified in this discovery.

Generated responses are executable Python text. The console pattern downloading then calling `exec` provides no application-level artifact validation. The backend generates code; that code operates with the local user's Slicer process privileges, including filesystem, network and scene access. A modified response or compromised trusted backend can therefore affect the machine, not only a segmentation.

## Proposed execution boundary

1. Allowlist approved HTTPS origins and validate TLS normally. Do not disable certificate verification or forward credentials across redirects/origins.
2. Move server credentials into managed secrets; rotate the exposed shared credential through deployment administration. Prefer scoped, short-lived user credentials where feasible. No real secrets in `.ui`, source, presets, URLs, logs or saved configuration.
3. Authenticate metadata and generation endpoints; authorize the selected operation and enforce payload/rate limits. Store local credentials through an approved OS-backed facility, or keep them session-only until such integration is available.
4. Require the expected HTTP status/content type and bounded JSON size. Never execute HTML errors, login pages, truncated responses or arbitrary text as a successful artifact.
5. Verify an Ed25519 signature using an independently installed/pinned verification key, not a key supplied solely by the same response. Bind the manifest to exact script SHA-256/UTF-8 byte length, configuration, request identity, schema, source revision and expiry. RFC 8785 canonicalization is a proposed signing convention requiring compatible implementations and test vectors.
6. Check runtime requirements and active local bindings before execution. Record a redacted audit with request ID, revisions, hashes, key ID and outcome. Retain script artifacts only under an explicit local policy.
7. Execute through the main-thread local adapter only after verification and readiness checks. Treat a valid signature as publisher provenance, not a sandbox or proof that the code is harmless.

A hash returned beside the script detects accidental mismatch but does not authenticate a malicious replacement. A signing service compromised together with the backend can still sign harmful code. Isolate signing authority, review releases, support revocation/key rotation, and restrict which source revisions may be signed. TLS, signatures and authorization solve different parts of the trust boundary.

## Data handling and safer evolution

Current generation requests need configuration only; CT inference is local. Do not upload CT arrays, DICOM identifiers or local paths merely to bind an input. Existing local TotalSegmentator cache includes `input_ct.nii.gz`, masks, audit JSON and logs under the temporary cache directory; no TTL/cleanup policy is implemented in [totalsegmentator.py](../../solidbody_pipeline/totalsegmentator.py). Define permissions, retention and a user-controlled cleanup policy. Redact tokens and identifying paths before sharing logs; keep detailed clinical diagnostics local by default.

A later design can return declarative instructions consumed by installed, reviewed local operations instead of arbitrary Python. This narrows remote authority only if the local operation registry is constrained and cannot evaluate arbitrary code. It requires a separately designed instruction schema and local adapters; it is not currently supported and should not be represented as a compatibility-preserving change already available.

No credential or backend security setting was changed by this documentation task.
