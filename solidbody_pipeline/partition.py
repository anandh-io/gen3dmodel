"""Assign each output voxel to one class, with explicit anatomical priority."""

import numpy as np
import hashlib
from .config import BODY_NAME, FAT_LABEL_NAME, MANUAL_LABELS, REMOVED_NAME
from .air_fat import remove_small_air_islands, remove_small_components

# Small direct predictions can fall below the general component threshold.
# Anatomy priority and body clipping still apply to all of these labels.
ISLAND_CLEANUP_EXEMPT_NAMES = {
    "Brainstem", "costal_cartilages", "Thyroid", "ThyroidCartilage", "Hyoid",
    "Submandibular_L", "Submandibular_R", "Parotid_L", "Parotid_R",
    "InternalCarotid_L", "InternalCarotid_R", "InternalJugular_L", "InternalJugular_R",
    "CommonCarotidArtery_L", "CommonCarotidArtery_R",
    "SubclavianArtery_L", "SubclavianArtery_R",
    "brachiocephalic_vein_left", "brachiocephalic_vein_right", "brachiocephalic_trunk",
    "aorta", "pulmonary_vein", "superior_vena_cava", "inferior_vena_cava", "Oesophagus",
    "EyeLens_L", "EyeLens_R", "OpticNerve_L", "OpticNerve_R",
}


def reconcile_support(mask, interior, skin, write, read):
    """Keep the bed reference outside the final envelope, including its outward skin."""
    mask = np.asarray(mask, dtype=bool)
    if mask.shape != interior.shape or mask.shape != skin.shape:
        raise RuntimeError("Support does not match the reference CT grid.")
    conflict = mask & (interior | skin)
    count = int(np.count_nonzero(conflict))
    if not count:
        return mask, 0
    cleaned = mask & ~conflict
    write(cleaned)
    if not np.array_equal(np.asarray(read(), dtype=bool), cleaned):
        raise RuntimeError("Support cleanup failed verification on the CT grid. "
                           "Check the Support and Body geometry before continuing.")
    return cleaned, count


def partition_voxels(read_mask, write_mask, names, priority, interior, skin,
                     fill_gaps=True, diagnostic_name=REMOVED_NAME, update=None,
                     air_minimum_size_voxels=0, minimum_island_voxels=0, locked_names=()):
    """Stream one class at a time; higher-priority classes claim voxels first.

    The domain is the pre-shell body interior plus outward skin. Residual
    unlabeled voxels remain background when no catch-all class is configured.
    Re-read written masks to verify the actual stored output before returning.
    """
    interior = np.asarray(interior, dtype=bool)
    skin = np.asarray(skin, dtype=bool)
    if interior.shape != skin.shape:
        raise ValueError("Skin and interior reference grids differ.")
    if len(names) != len(set(names)) or len(priority) != len(set(priority)):
        raise RuntimeError("Class names and priority entries must be unique.")
    if minimum_island_voxels < 0:
        raise ValueError("Common minimum island size must be nonnegative.")

    if "GTV" in names and "GTV" not in priority:
        priority = [priority[0], "GTV"] + list(priority[1:])
    unknown = set(names) - set(priority) - set(MANUAL_LABELS) - {diagnostic_name}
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
                + [name for name in MANUAL_LABELS if name in names]
                + [name for name in priority if name in named_bone_classes]
                + (["Bone"] if "Bone" in priority else [])
                + [name for name in priority if name not in (BODY_NAME, "Body", "BodyShell", "GTV", "Bone", "Trachea", "Air", FAT_LABEL_NAME, "Other")
                   and name not in named_bone_classes and name not in MANUAL_LABELS]
                + (["Trachea"] if "Trachea" in priority else [])
                + (["Air"] if "Air" in priority else [])
                + ([fat_name] if fat_name is not None else []))
    # The specialist mask must precede both general masks even for a custom order.
    if "Brainstem" in names:
        first = min(priority.index(name) for name in ("Brainstem", "Brain", "SpinalCord") if name in priority)
        priority.remove("Brainstem")
        priority.insert(first, "Brainstem")
    domain = interior | skin
    claimed = skin.copy()
    report = {"classes": {}, "overlap_voxels": 0, "unassigned_voxels": 0, "outside_voxels": 0}

    def load(name):
        mask = np.asarray(read_mask(name), dtype=bool)
        if mask.shape != interior.shape:
            raise RuntimeError("Class %s does not match the reference CT grid." % name)
        return mask

    locked = (set(locked_names) | set(MANUAL_LABELS)) & set(names)
    paired_airway = {"Trachea", "Air"} <= (set(names) - locked)
    airway_fingerprints = {}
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
        if name not in names or name in locked or (paired_airway and name == "Trachea"):
            continue
        if update:
            update("Assigning exclusive voxel ownership: %s..." % name)
        mask = load(name)
        trachea_candidate = None
        # Preserve the former combined Air geometry through both island filters.
        # A connected airway can have small parts on either side of the split.
        if paired_airway and name == "Air":
            trachea_candidate = load("Trachea")
            mask = mask | trachea_candidate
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
            clean, removed_islands, removed_air_voxels = remove_small_air_islands(
                clean, air_minimum_size_voxels, trachea_candidate
            )
        common_removed_islands = common_removed_voxels = 0
        # The saved shell must survive exactly, including disconnected edge fragments.
        if name not in (body_name, diagnostic_name) and name not in ISLAND_CLEANUP_EXEMPT_NAMES:
            clean, common_removed_islands, common_removed_voxels = remove_small_components(
                clean, minimum_island_voxels, trachea_candidate
            )
        filled = 0
        if name == fat_name and fill_gaps:
            gaps = interior & ~claimed & ~clean
            filled = int(np.count_nonzero(gaps))
            clean |= gaps
        claimed |= clean
        if paired_airway and name == "Air":
            trachea = clean & trachea_candidate
            clean &= ~trachea_candidate
            airway_fingerprints["Trachea"] = fingerprint(trachea)
            airway_fingerprints["Air"] = fingerprint(clean)
            write_mask("Trachea", trachea)
            report["classes"]["Trachea"] = {"voxels": int(np.count_nonzero(trachea))}
            del trachea_candidate, trachea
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
        support = load(diagnostic_name)
        if np.any(support & domain):
            write_mask(diagnostic_name, support & ~domain)

    seen = np.zeros(interior.shape, dtype=bool)
    conflicts = {}
    for name in priority:
        if name not in names:
            continue
        mask = load(name)
        if name in airway_fingerprints and fingerprint(mask) != airway_fingerprints[name]:
            raise RuntimeError("Airway segment changed during storage: " + name)
        # Island cleanup exemptions never exempt a class or later classes from ownership.
        overlap = int(np.count_nonzero(seen & mask))
        if overlap:
            conflicts[name] = overlap
            report["overlap_voxels"] += overlap
        report["outside_voxels"] += int(np.count_nonzero(mask & ~domain))
        seen |= mask
    report["unassigned_voxels"] = int(np.count_nonzero(domain & ~seen))
    report["protected_segments"] = sorted(locked)
    report["effective_priority"] = priority
    for name, expected in fingerprints.items():
        if fingerprint(load(name)) != expected:
            raise RuntimeError("Protected segment changed during processing: " + name)
    report["shell_changed_voxels"] = int(np.count_nonzero(load(body_name) ^ skin)) if not without_body else 0
    if diagnostic_name in names:
        overlap = int(np.count_nonzero(load(diagnostic_name) & seen))
        if overlap:
            conflicts[diagnostic_name] = overlap
            report["overlap_voxels"] += overlap
    if report["shell_changed_voxels"]:
        raise RuntimeError("Preserved shell verification failed: %d changed voxels." % report["shell_changed_voxels"])
    if report["overlap_voxels"] or report["outside_voxels"] or (fill_gaps and report["unassigned_voxels"]):
        details = ["overlap=%d" % report["overlap_voxels"], "outside=%d" % report["outside_voxels"]]
        if fill_gaps:
            details.append("unassigned=%d" % report["unassigned_voxels"])
        if conflicts:
            details.append("overlaps with earlier classes: " + ", ".join(
                "%s=%d" % item for item in conflicts.items()))
        raise RuntimeError("Voxel partition failed: " + "; ".join(details) + ".")
    return report
