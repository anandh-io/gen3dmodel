# Outer-body methods

The UI lists Auto-v1, Auto-v2, Model-v1. Existing API values remain compatible: Auto-v1=0, Model-v1=1. Auto-v2=2. Default remains Auto-v1.

All three methods feed the existing saved-envelope/saved-shell and exclusive voxel ownership pipeline. Task selection, manual corrections, GTV/Bone/tissues/Air/OtherTissue order, dataset export, rollback and resumption remain shared.

## Body settings

- Auto-v1: existing HU threshold, posterior cut, Opening, Closing, Gaussian, external-envelope closure radius and voxel-layer skin. Processing unchanged.
- Auto-v2: existing HU threshold, posterior cut and Opening; Joint smoothing (default 0.50), outward shell thickness in mm (default 3.0), final 3D surface smoothing (default 0.60). No Closing or Gaussian stages. Internal enclosed slice cavities are filled before and after Joint smoothing. Largest 26-connected island is retained during cleanup and after native Hollow Inside surface. Open exterior passages may still produce internal surfaces.
- Model-v1: existing TotalSegmentator body prediction, processing quality and higher-order inference settings, followed by existing Opening/Closing/Gaussian and voxel-layer skin. Processing unchanged. HU threshold and posterior cut are inactive.

Only applicable Body settings are shown. Switching methods preserves inactive values; Save/Load continues to store all settings. Auto-v2 retains the original threshold posterior boundary before largest-island filtering. A fixed posterior depth may intersect anatomy on a differently positioned scan; inspect results.

Auto-v2 writes the exact solid envelope and outward shell into existing scene attributes. Subsequent tasks reserve that saved shell first. New inactive Auto-v2 settings are excluded from legacy configuration identity so existing legacy results remain discoverable. Selecting another body method selects a different result identity, rather than silently modifying an old method's result.

Example API configuration: `{"configuration":{"outer_body":2,"HU_MIN":-500,"POSTERIOR_CUT_DEPTH_MM":145,"OPENING_MM":3,"AUTO_V2_JOINT_SMOOTHING":0.5,"HOLLOW_THICKNESS_MM":3,"AUTO_V2_DISPLAY_SMOOTHING":0.6}}`.

Deploy the API source and pipeline files together, then use Reload in Gen3DModel. The extension loader is unchanged. This does not deploy the API automatically.

Auto-v2 selection starts with working-script defaults: HU -500, posterior depth 145 mm, Opening 3 mm, Joint 0.50, outward thickness 3 mm, display smoothing 0.60. UI edits are retained separately for each method during the session. Explicit saved/API overrides remain honored. Auto-v2 resets editing masks/overwrite before body effects, and new results use opacity 1.0 (2D fill 0.35); legacy defaults and opacity remain unchanged.

When a BodyShell exists, every internal output class (including Bone and GTV) is clipped to its saved solid interior and excludes the preserved shell. Exterior artifacts in protected/manual outputs are removed, while their inside-domain voxels remain protected. Support is the sole diagnostic exception outside the domain. Source RTSTRUCT nodes are not modified. Explicit Bone/GTV-only runs without BodyShell remain unbounded because they have no body reference. The final audit uses the fixed saved interior + shell, never an expanded Bone/GTV domain.
