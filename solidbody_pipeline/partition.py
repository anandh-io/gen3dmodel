"""Assign each output voxel to one class, with explicit anatomical priority."""

import numpy as np
from .air_fat import remove_small_air_islands


def partition_voxels(read_mask, write_mask, names, priority, interior, skin,
                     fill_gaps=True, diagnostic_name="RemovedBed_support", update=None,
                     air_minimum_size_voxels=0):
    """Stream one class at a time; higher-priority classes claim voxels first.

    The domain is the pre-shell body interior plus outward skin. The existing
    Fat class is the residual fill label, not a new HU-based fat prediction.
    Re-read written masks to verify the actual stored output before returning.
    """
    if interior.shape != skin.shape:
        raise ValueError("Skin and interior reference grids differ.")
    if len(names) != len(set(names)) or len(priority) != len(set(priority)):
        raise RuntimeError("Class names and priority entries must be unique.")
    unknown = set(names) - set(priority) - {diagnostic_name}
    if unknown:
        raise RuntimeError("No voxel priority defined for classes: %s" % ", ".join(sorted(unknown)))
    if "Body" not in names or (fill_gaps and "Fat" not in names):
        raise RuntimeError("Body and final residual Fat/fill classes are required.")
    if not priority or priority[0] != "Body" or priority[-1] != "Fat":
        raise RuntimeError("Priority must put Body first and residual Fat/fill last.")
    domain = interior | skin
    claimed = np.zeros(interior.shape, dtype=bool)
    report = {"classes": {}, "overlap_voxels": 0, "unassigned_voxels": 0, "outside_voxels": 0}

    def load(name):
        mask = np.asarray(read_mask(name), dtype=bool)
        if mask.shape != interior.shape:
            raise RuntimeError("Class %s does not match the reference CT grid." % name)
        return mask

    if "Bone" in names:
        # Reserve the original Bone mask before other classes claim voxels.
        claimed |= load("Bone")
        domain |= claimed
        report["classes"]["Bone"] = {
            "voxels": int(np.count_nonzero(claimed)),
            "overlapping_candidates": 0, "residual_fill_added": 0,
            "small_air_islands_removed": 0, "small_air_voxels_removed": 0,
        }

    for name in priority:
        if name not in names or name == "Bone":
            continue
        if update:
            update("Assigning exclusive voxel ownership: %s..." % name)
        mask = load(name)
        overlap = int(np.count_nonzero(mask & claimed))
        permitted = (skin & ~interior) if name == "Body" else interior
        clean = mask & permitted & ~claimed
        removed_islands = removed_air_voxels = 0
        if name == "Air":
            clean, removed_islands, removed_air_voxels = remove_small_air_islands(clean, air_minimum_size_voxels)
        filled = 0
        if name == "Fat" and fill_gaps:
            gaps = interior & ~claimed & ~clean
            filled = int(np.count_nonzero(gaps))
            clean |= gaps
        claimed |= clean
        write_mask(name, clean)
        report["classes"][name] = {"voxels": int(np.count_nonzero(clean)),
                                   "overlapping_candidates": overlap, "residual_fill_added": filled,
                                   "small_air_islands_removed": removed_islands,
                                   "small_air_voxels_removed": removed_air_voxels}

    # Keep removed-bed/support as a diagnostic outside the final solid domain.
    if diagnostic_name in names:
        write_mask(diagnostic_name, load(diagnostic_name) & ~domain)

    seen = np.zeros(interior.shape, dtype=bool)
    for name in priority:
        if name not in names:
            continue
        mask = load(name)
        report["overlap_voxels"] += int(np.count_nonzero(seen & mask))
        report["outside_voxels"] += int(np.count_nonzero(mask & ~domain))
        seen |= mask
    report["unassigned_voxels"] = int(np.count_nonzero(domain & ~seen))
    if diagnostic_name in names:
        report["overlap_voxels"] += int(np.count_nonzero(load(diagnostic_name) & seen))
    if report["overlap_voxels"] or report["outside_voxels"] or (fill_gaps and report["unassigned_voxels"]):
        raise RuntimeError("Voxel partition failed: overlap=%d, unassigned=%d, outside=%d."
                           % (report["overlap_voxels"], report["unassigned_voxels"], report["outside_voxels"]))
    return report
