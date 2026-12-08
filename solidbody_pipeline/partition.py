"""Assign each output voxel to one class, with explicit anatomical priority."""

import numpy as np
import hashlib
from scipy import ndimage as ndi
from .config import BODY_NAME, FAT_LABEL_NAME, REMOVED_NAME
from .air_fat import remove_small_air_islands

# Direct TotalSegmentator cartilage output: valid small components must not be
# removed by the configurable common island threshold.
ISLAND_CLEANUP_EXEMPT_NAMES = {"costal_cartilages"}
# Costal cartilage is intentionally retained as a direct model output and can
# touch sternum/rib masks at their anatomical interface. Its priority owns
# those shared voxels instead of treating the interface as a pipeline error.
OVERLAP_EXEMPT_NAMES = {"costal_cartilages"}


def partition_voxels(read_mask, write_mask, names, priority, interior, skin,
                     fill_gaps=True, diagnostic_name=REMOVED_NAME, update=None,
                     air_minimum_size_voxels=0, minimum_island_voxels=0, locked_names=()):
    """Stream one class at a time; higher-priority classes claim voxels first.

    The domain is the pre-shell body interior plus outward skin. Residual
    unlabeled voxels remain background when no catch-all class is configured.
    Re-read written masks to verify the actual stored output before returning.
    """
    if interior.shape != skin.shape:
        raise ValueError("Skin and interior reference grids differ.")
    if len(names) != len(set(names)) or len(priority) != len(set(priority)):
        raise RuntimeError("Class names and priority entries must be unique.")
    if minimum_island_voxels < 0:
        raise ValueError("Common minimum island size must be nonnegative.")

    def remove_small_components(mask, minimum):
        if minimum <= 1:
            return mask, 0, 0
        labels, count = ndi.label(mask, structure=ndi.generate_binary_structure(3, 1))
        if count == 0:
            return mask, 0, 0
        sizes = np.bincount(labels.ravel())
        keep = sizes >= int(minimum)
        keep[0] = False
        small = (sizes[1:] > 0) & (sizes[1:] < int(minimum))
        return keep[labels], int(np.count_nonzero(small)), int(sizes[1:][small].sum())
    if "GTV" in names and "GTV" not in priority:
        priority = [priority[0], "GTV"] + list(priority[1:])
    unknown = set(names) - set(priority) - {diagnostic_name}
    if unknown:
        raise RuntimeError("No voxel priority defined for classes: %s" % ", ".join(sorted(unknown)))
    # Legacy results used BodyShell; treat it as the Body class for ownership
    # checks so existing scenes remain resumable.
    body_name = (BODY_NAME if BODY_NAME in names else
                 ("BodyShell" if "BodyShell" in names else BODY_NAME))
    fat_name = FAT_LABEL_NAME if FAT_LABEL_NAME in names else ("Other" if "Other" in names else None)
    without_body = body_name not in names
    if without_body and (fill_gaps or np.any(skin) or set(names) - {"Bone", "GTV", diagnostic_name}):
        raise RuntimeError("Body is required for this operation.")
    if not priority or (body_name == "BodyShell" and priority[0] not in (BODY_NAME, "Body", "BodyShell")) \
            or (body_name != "BodyShell" and priority[0] not in (BODY_NAME, "Body")):
        raise RuntimeError("Priority must put Body first.")
    # Internal tissue ordering remains configurable within these fixed stages.
    # Keep dedicated craniofacial bone classes ahead of the generic Bone mask;
    # otherwise the generic prediction consumes their voxels and Skull/Mandible
    # appear as disconnected remnants.
    named_bone_classes = {"Skull", "Mandible", "C1", "C2", "C3", "C4", "C5", "C6", "C7"}
    priority = ([body_name] + (["GTV"] if "GTV" in priority else [])
                + [name for name in priority if name in named_bone_classes]
                + (["Bone"] if "Bone" in priority else [])
                + [name for name in priority if name not in (BODY_NAME, "Body", "BodyShell", "GTV", "Bone", "Air", FAT_LABEL_NAME, "Other")
                   and name not in named_bone_classes]
                + (["Air"] if "Air" in priority else [])
                + ([fat_name] if fat_name is not None else []))
    domain = interior | skin
    claimed = skin.copy()
    report = {"classes": {}, "overlap_voxels": 0, "unassigned_voxels": 0, "outside_voxels": 0}

    def load(name):
        mask = np.asarray(read_mask(name), dtype=bool)
        if mask.shape != interior.shape:
            raise RuntimeError("Class %s does not match the reference CT grid." % name)
        return mask

    locked = set(locked_names) & set(names)
    fingerprints = {}
    clipped_locked = set()
    def fingerprint(mask):
        return hashlib.sha256(np.packbits(mask).tobytes()).hexdigest()
    # Validate all protected edits before writing any output mask.
    for name in priority:
        if name not in locked:
            continue
        mask = load(name)
        if name == body_name:
            if not np.array_equal(mask, skin):
                raise RuntimeError("Protected Body differs from the saved shell. Resolve the shell edit explicitly before continuing.")
        else:
            if not without_body:
                outside = int(np.count_nonzero(mask & ~domain))
                if outside:
                    clipped_locked.add(name)
                # Only outside-domain artifacts may be removed from protected edits.
                mask = mask & domain
                report["classes"][name] = {"outside_candidates_removed": outside}
            if np.any(mask & claimed):
                raise RuntimeError("Protected manual segments overlap at %s. Resolve overlaps in Segment Editor; no protected voxels were changed." % name)
            if not without_body and np.any(mask & ~interior):
                raise RuntimeError("Protected %s extends outside the body interior. Correct its geometry explicitly before continuing." % name)
            claimed |= mask
            if without_body:
                domain |= mask
        fingerprints[name] = fingerprint(mask)
        report["classes"].setdefault(name, {}).update({"voxels": int(np.count_nonzero(mask)), "protected": True})
    if diagnostic_name in locked:
        fingerprints[diagnostic_name] = fingerprint(load(diagnostic_name))

    # Write only after all protected edits passed preflight validation.
    for name in clipped_locked:
        write_mask(name, load(name) & domain)

    for name in priority:
        if name not in names or name in locked:
            continue
        if update:
            update("Assigning exclusive voxel ownership: %s..." % name)
        mask = load(name)
        candidate = skin if name == body_name else mask if without_body else mask & interior
        for protected in priority[priority.index(name) + 1:]:
            if protected in locked and np.any(candidate & load(protected)):
                raise RuntimeError("Updating %s conflicts with protected %s. Include %s in the update or resolve the overlap manually." % (name, protected, protected))
        overlap = int(np.count_nonzero(mask & claimed))
        if name == body_name:
            # Restore the exact saved shell, even if a previous run damaged it.
            clean = skin.copy()
        elif without_body:
            # Explicit Bone/GTV-only runs have no body boundary to clip against.
            clean = mask & ~claimed
            domain |= clean
        else:
            clean = mask & interior & ~claimed
        removed_islands = removed_air_voxels = 0
        if name == "Air":
            clean, removed_islands, removed_air_voxels = remove_small_air_islands(clean, air_minimum_size_voxels)
        common_removed_islands = common_removed_voxels = 0
        if name != diagnostic_name:
            if name in ISLAND_CLEANUP_EXEMPT_NAMES:
                common_removed_islands, common_removed_voxels = 0, 0
            else:
                clean, common_removed_islands, common_removed_voxels = remove_small_components(
                    clean, minimum_island_voxels
                )
        filled = 0
        if name == fat_name and fill_gaps:
            gaps = interior & ~claimed & ~clean
            filled = int(np.count_nonzero(gaps))
            clean |= gaps
        claimed |= clean
        write_mask(name, clean)
        report["classes"][name] = {"voxels": int(np.count_nonzero(clean)),
                                   "overlapping_candidates": overlap, "residual_fill_added": filled,
                                   "outside_candidates_removed": int(np.count_nonzero(mask & ~domain)) if not without_body else 0,
                                   "small_air_islands_removed": removed_islands,
                                   "small_air_voxels_removed": removed_air_voxels,
                                   "common_small_islands_removed": common_removed_islands,
                                   "common_small_voxels_removed": common_removed_voxels}

    # Keep removed-bed/support as a diagnostic outside the final solid domain.
    if diagnostic_name in names and diagnostic_name not in locked:
        write_mask(diagnostic_name, load(diagnostic_name) & ~domain)

    seen = np.zeros(interior.shape, dtype=bool)
    seen_names = set()
    for name in priority:
        if name not in names:
            continue
        mask = load(name)
        if name not in OVERLAP_EXEMPT_NAMES and not (seen_names & OVERLAP_EXEMPT_NAMES):
            report["overlap_voxels"] += int(np.count_nonzero(seen & mask))
        report["outside_voxels"] += int(np.count_nonzero(mask & ~domain))
        seen |= mask
        seen_names.add(name)
    report["unassigned_voxels"] = int(np.count_nonzero(domain & ~seen))
    report["protected_segments"] = sorted(locked)
    report["effective_priority"] = priority
    for name, expected in fingerprints.items():
        if fingerprint(load(name)) != expected:
            raise RuntimeError("Protected segment changed during processing: " + name)
    report["shell_changed_voxels"] = int(np.count_nonzero(load(body_name) ^ skin)) if not without_body else 0
    if diagnostic_name in names:
        report["overlap_voxels"] += int(np.count_nonzero(load(diagnostic_name) & seen))
    if report["shell_changed_voxels"]:
        raise RuntimeError("Preserved shell verification failed: %d changed voxels." % report["shell_changed_voxels"])
    if report["overlap_voxels"] or report["outside_voxels"] or (fill_gaps and report["unassigned_voxels"]):
        raise RuntimeError("Voxel partition failed: overlap=%d, unassigned=%d, outside=%d."
                           % (report["overlap_voxels"], report["unassigned_voxels"], report["outside_voxels"]))
    return report
