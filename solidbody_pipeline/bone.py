"""Bone and specialist head/neck structure extraction from TotalSegmentator."""

import gc

import numpy as np

from .config import (
    BONE_TOTALSEG_DEVICE,
    BONE_TOOL,
    EYE_SOURCE_LABELS,
    MOOSE_EXCLUSIVE_LABELS,
    segment_color,
    TOTAL_INDIVIDUAL_LABELS,
)
from .totalsegmentator import run_total_task
from .moose import run_moose_tasks


def create_bone_from_totalsegmentator(
    slicer,
    volume,
    ct,
    total_segmentation,
    update_progress,
    progress_label,
    add_final_segment,
    higher_order_resampling=False,
):
    """Create the requested bone, gland, vessel, cartilage and eye labels."""
    update_progress()
    exact_bone_names = {
        "skull", "mandible", "teeth_upper", "teeth_lower",
        "sternum", "sacrum", "hyoid",
    }
    named_bone_names = {"skull", "mandible"} | {"vertebrae_c%d" % n for n in range(1, 8)}
    bone_name_prefixes = (
        "vertebrae_", "vertebra_", "rib_", "clavicula_", "clavicle_",
        "scapula_", "humerus_", "zygomatic_arch_", "styloid_process_",
    )
    # Keep the craniofacial outputs separate: skull and mandible are distinct
    # segments, while upper/lower teeth are merged into their corresponding jaw.
    craniofacial_only = {"skull", "mandible", "teeth_upper", "teeth_lower"}
    eye_label_names = set(EYE_SOURCE_LABELS)
    def parotid_side(label_name):
        normalized_name = label_name.lower().replace("_", "").replace(" ", "")
        if normalized_name in ("parotidglandleft", "parotidleft"):
            return "left"
        if normalized_name in ("parotidglandright", "parotidright"):
            return "right"
        return None

    def side_for_label(label_name, prefix):
        normalized_name = label_name.lower().replace("_", "").replace(" ", "")
        if normalized_name in (prefix + "left", prefix + "l"):
            return "left"
        if normalized_name in (prefix + "right", prefix + "r"):
            return "right"
        return None

    jugular_label_names = {
        "internal_jugular_vein_left",
        "internal_jugular_vein_right",
    }
    specialist_sources = {
        "submandibular_gland_left": "Submandibular_L",
        "submandibular_gland_right": "Submandibular_R",
        "cricoid_cartilage": "CricoidCartilage",
        "subclavian_artery_left": "SubclavianArtery_L",
        "subclavian_artery_right": "SubclavianArtery_R",
        "common_carotid_artery_left": "CommonCarotidArtery_L",
        "common_carotid_artery_right": "CommonCarotidArtery_R",
    }
    artery_sources = {
        "subclavian_artery_left", "subclavian_artery_right",
        "common_carotid_artery_left", "common_carotid_artery_right",
    }

    def is_selected_bone_label(label_name):
        return (
            label_name in exact_bone_names
            or label_name.startswith(bone_name_prefixes)
        )

    bone_mask = np.zeros(ct.shape, dtype=bool)
    # Cervical vertebrae are emitted as the independent vertebrae_C1..C7
    # labels by the selected bone tool.  Do not create the old duplicate C1..C7
    # classes; similarly, the generic Bone class is no longer emitted.
    named_bone_masks = {name: np.zeros(ct.shape, dtype=bool) for name in ("Skull", "Mandible")}
    core_bone_masks = {name: np.zeros(ct.shape, dtype=bool) for name in MOOSE_EXCLUSIVE_LABELS}
    core_bone_names = {name.lower(): name for name in MOOSE_EXCLUSIVE_LABELS}
    specialist_masks = {name: np.zeros(ct.shape, dtype=bool) for name in specialist_sources.values()}
    labels_used = set()
    total_seg = total_segmentation.GetSegmentation()
    for segment_index in range(total_seg.GetNumberOfSegments()):
        source_id = total_seg.GetNthSegmentID(segment_index)
        source_name = total_seg.GetSegment(source_id).GetName()
        candidates = (source_id, source_name)
        label_name = next(
            (
                name.lower() for name in candidates
                if name.lower() in exact_bone_names
                or name.lower().startswith(bone_name_prefixes)
                or name.lower() in specialist_sources
            ),
            None
        )
        if label_name is None:
            continue
        # The general `total` task has a broad skull mask that can include jaw
        # voxels. Craniofacial separation must come exclusively from the
        # dedicated craniofacial_structures task below.
        if label_name in {"skull", "mandible", "teeth_upper", "teeth_lower"} \
                or (label_name in {item.lower() for item in TOTAL_INDIVIDUAL_LABELS}
                    and not (BONE_TOOL == "core" and label_name in {item.lower() for item in MOOSE_EXCLUSIVE_LABELS})) \
                or (BONE_TOOL == "skeleton" and label_name in {item.lower() for item in MOOSE_EXCLUSIVE_LABELS}):
            continue
        if BONE_TOOL == "core" and label_name in {item.lower() for item in MOOSE_EXCLUSIVE_LABELS}:
            source_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                total_segmentation, source_id, volume
            ).astype(bool)
            canonical_name = core_bone_names[label_name]
            core_bone_masks[canonical_name] |= source_mask
            labels_used.add(canonical_name)
            continue
        source_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
            total_segmentation, source_id, volume
        ).astype(bool)
        if source_mask.shape != ct.shape:
            raise RuntimeError(
                "Bone label geometry does not match the CT: %s"
                % label_name
            )
        normalized = label_name.replace(" ", "").replace("_", "")
        if label_name in specialist_sources:
            specialist_masks[specialist_sources[label_name]] |= source_mask
        elif normalized == "skull":
            named_bone_masks["Skull"] |= source_mask
        elif normalized == "teethupper":
            named_bone_masks["Skull"] |= source_mask
        elif normalized == "mandible":
            named_bone_masks["Mandible"] |= source_mask
        elif normalized == "teethlower":
            named_bone_masks["Mandible"] |= source_mask
        else:
            bone_mask |= source_mask
        labels_used.add(label_name)

    # The caller still needs the general predictions for tissue assembly.
    # It owns this node and removes it only after all consumers have finished.
    gc.collect()

    eyes_mask = {"left": np.zeros(ct.shape, dtype=bool), "right": np.zeros(ct.shape, dtype=bool)}
    eye_component_masks = {
        name: np.zeros(ct.shape, dtype=bool)
        for name in eye_label_names
    }
    parotid_mask = {"left": np.zeros(ct.shape, dtype=bool), "right": np.zeros(ct.shape, dtype=bool)}
    jugular_veins_mask = {"left": np.zeros(ct.shape, dtype=bool), "right": np.zeros(ct.shape, dtype=bool)}
    craniofacial_found = set()
    craniofacial_present = set()
    eye_labels_found = set()
    parotid_labels_found = set()
    jugular_labels_found = set()
    task_names = (
        "craniofacial_structures",
        "headneck_bones_vessels",
        "head_glands_cavities",
    )
    labels_to_import = {
        "craniofacial_structures": sorted(craniofacial_only),
        "headneck_bones_vessels": sorted(
            {"hyoid"}
            | {
                "zygomatic_arch_right",
                "zygomatic_arch_left",
                "styloid_process_right",
                "styloid_process_left",
            }
            | jugular_label_names
            | {"cricoid_cartilage"}
        ),
        "head_glands_cavities": sorted(
            eye_label_names
            | {"parotid_gland_left", "parotid_gland_right"}
            | {"submandibular_gland_left", "submandibular_gland_right"}
        ),
    }
    required_nonzero = {
        "craniofacial_structures": {"skull"},  # Teeth/jaw may be absent at the scan boundary.
        "headneck_bones_vessels": jugular_label_names,
        # Optional specialist outputs may be absent from a patient's field of
        # view; the core eye/parotid labels remain the required checkpoint.
        "head_glands_cavities": {"eye_left", "eye_right", "optic_nerve_left", "optic_nerve_right"}
        | {"parotid_gland_left", "parotid_gland_right"},
    }
    for task_name in task_names:
        update_progress("Preparing anatomical task %s..." % task_name)
        slicer.app.processEvents()
        getattr(update_progress, "check_cancelled", lambda: None)()
        task_segmentation = run_total_task(
            slicer,
            volume,
            task_name,
            labels_to_import[task_name],
            update_progress,
            "normal",
            BONE_TOTALSEG_DEVICE == "cpu",
            higher_order_resampling=higher_order_resampling,
            required_nonzero_labels=required_nonzero[task_name],
        )
        try:
            from totalsegmentator.map_to_binary import class_map

            omitted_labels = sorted(
                set(class_map[task_name].values())
                - set(labels_to_import[task_name])
            )
            if omitted_labels:
                print(
                    "Task '%s' supports and produced these labels, but the "
                    "current SolidBody mapping does not include them: %s."
                    % (task_name, ", ".join(omitted_labels))
                )
            task_seg = task_segmentation.GetSegmentation()
            for segment_index in range(task_seg.GetNumberOfSegments()):
                source_id = task_seg.GetNthSegmentID(segment_index)
                source_name = task_seg.GetSegment(source_id).GetName()
                candidates = (source_id, source_name)
                label_name = next(
                    (
                        name.lower() for name in candidates
                        if name.lower() in exact_bone_names
                        or name.lower().startswith(bone_name_prefixes)
                        or name.lower() in eye_label_names
                        or name.lower() in jugular_label_names
                        or name.lower() in specialist_sources
                        or parotid_side(name) is not None
                    ),
                    None,
                )
                if label_name is None:
                    continue
                parotid_label_side = parotid_side(label_name)
                if task_name == "head_glands_cavities":
                    if (label_name not in eye_label_names and parotid_label_side is None
                            and label_name not in specialist_sources):
                        continue
                elif task_name == "headneck_bones_vessels":
                    if (not is_selected_bone_label(label_name)
                            and label_name not in jugular_label_names
                            and label_name not in specialist_sources):
                        continue
                elif not is_selected_bone_label(label_name) and label_name not in specialist_sources:
                    continue
                if label_name in craniofacial_only and task_name != "craniofacial_structures":
                    continue
                if task_name == "craniofacial_structures" and label_name in craniofacial_only:
                    craniofacial_present.add(label_name)
                label_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
                    task_segmentation, source_id, volume
                ).astype(bool)
                if label_mask.shape != ct.shape:
                    raise RuntimeError(
                        "TotalSegmentator label geometry does not match %s: %s"
                        % (volume.GetName(), label_name)
                    )
                if not np.any(label_mask):
                    print(
                        "TotalSegmentator label '%s' from task '%s' is empty; "
                        "review model support, field of view, and prediction."
                        % (label_name, task_name)
                    )
                    del label_mask
                    continue
                if (
                    label_name in craniofacial_only
                    and task_name == "craniofacial_structures"
                ):
                    craniofacial_found.add(label_name)
                if task_name == "head_glands_cavities":
                    if label_name in eye_label_names:
                        eye_labels_found.add(label_name)
                    if parotid_label_side is not None:
                        parotid_labels_found.add(parotid_label_side)
                if (
                    task_name == "headneck_bones_vessels"
                    and label_name in jugular_label_names
                ):
                    jugular_labels_found.add(label_name)
                eye_side = side_for_label(label_name, "eye")
                if eye_side is None and label_name in ("optic_nerve_left", "optic_nerve_right"):
                    eye_side = "left" if label_name.endswith("left") else "right"
                if label_name in eye_label_names:
                    eye_component_masks[label_name] |= label_mask
                    if label_name in ("eye_left", "eye_right"):
                        eyes_mask[eye_side] |= label_mask
                elif parotid_label_side is not None:
                    parotid_mask[parotid_label_side] |= label_mask
                elif label_name in jugular_label_names:
                    jugular_side = "left" if label_name.endswith("left") else "right"
                    jugular_veins_mask[jugular_side] |= label_mask
                elif label_name in specialist_sources:
                    specialist_masks[specialist_sources[label_name]] |= label_mask
                else:
                    normalized = label_name.replace(" ", "").replace("_", "")
                    named_name = None
                    if normalized in ("skull", "teethupper"):
                        named_name = "Skull"
                    elif normalized in ("mandible", "teethlower"):
                        named_name = "Mandible"
                    if named_name is not None:
                        named_bone_masks[named_name] |= label_mask
                    else:
                        bone_mask |= label_mask
                    labels_used.add(label_name)
                del label_mask
            slicer.mrmlScene.RemoveNode(task_segmentation)
            task_segmentation = None
            gc.collect()
        except Exception:
            slicer.mrmlScene.RemoveNode(task_segmentation)
            gc.collect()
            raise

    # Vertebrae, ribs, and sternum are supplied exclusively by MOOSE.  The
    # model configuration is checked by run_moose_tasks before any masks are
    # committed, so TotalSegmentator cannot create duplicate structures.
    moose_masks = {}
    if BONE_TOOL == "skeleton":
        moose_masks = run_moose_tasks(
            slicer, volume, ct, update_progress,
            device="cpu" if BONE_TOTALSEG_DEVICE == "cpu" else "gpu",
        )
    else:
        print("Bone tool: Core library (TotalSegmentator fallback); Skeleton library was not run.")

    # These labels are supplied by different tasks. Check the combined result
    # only after every task has had a chance to contribute its predictions.
    # Skull must be present/nonempty; teeth/jaw may be absent at the scan boundary.
    # Missing teeth in the anatomy must not reject otherwise valid predictions.
    missing_teeth = {"teeth_upper", "teeth_lower"} - craniofacial_present
    if missing_teeth:
        print("Optional teeth outputs missing: %s; continuing Bone without them." % ", ".join(sorted(missing_teeth)))
    missing_craniofacial = ({"skull"} - craniofacial_present) | ({"skull"} - craniofacial_found)
    if missing_craniofacial:
        raise RuntimeError(
            "craniofacial_structures did not produce required Bone labels: %s"
            % ", ".join(sorted(missing_craniofacial))
        )
    if "mandible" not in craniofacial_found:
        print("Optional mandible output was empty or unavailable; continuing without a jaw mask.")
    required_eye_labels = {"eye_left", "eye_right", "optic_nerve_left", "optic_nerve_right"}
    missing_eyes = required_eye_labels - eye_labels_found
    if missing_eyes:
        raise RuntimeError(
            "head_glands_cavities did not produce required eye labels: %s"
            % ", ".join(sorted(missing_eyes))
        )
    missing_parotid = {"left", "right"} - parotid_labels_found
    if missing_parotid:
        raise RuntimeError(
            "head_glands_cavities did not produce required Parotid labels: %s"
            % ", ".join(sorted(missing_parotid))
        )
    missing_jugular = jugular_label_names - jugular_labels_found
    if missing_jugular:
        raise RuntimeError(
            "headneck_bones_vessels did not produce required internal "
            "jugular vein labels: %s" % ", ".join(sorted(missing_jugular))
        )

    if (not np.any(bone_mask)
            and not any(np.any(mask) for mask in core_bone_masks.values())
            and not any(np.any(mask) for mask in named_bone_masks.values())
            and not any(np.any(mask) for mask in specialist_masks.values())):
        raise RuntimeError(
            "No Bone voxels were produced. Check TotalSegmentator outputs."
        )

    # Some craniofacial model outputs include jaw voxels in the skull mask.
    # Keep the final classes mutually exclusive: Mandible owns all jaw voxels,
    # and Skull contains only the remaining cranial voxels.
    named_bone_masks["Skull"] &= ~named_bone_masks["Mandible"]

    # Keep every bone family in a medium-to-dark gray range.  The shades are
    # intentionally distinct but avoid near-white colors that make adjacent
    # structures difficult to identify in the 3-D view.
    # Generic Bone is intentionally not added.  Skull, Mandible, vertebrae,
    # ribs, sternum and other bone structures remain independent outputs.
    bone_id = None
    for name, mask in named_bone_masks.items():
        if name == "Skull":
            named_color = (0.745, 0.749, 0.773)  # #BEBFC5
        elif name == "Mandible":
            named_color = (0.698, 0.745, 0.710)  # #B2BEB5
        else:
            named_color = (0.667, 0.596, 0.663)  # #AA98A9
        add_final_segment(name, mask, named_color, visible=True)
    if BONE_TOOL == "core":
        for name, mask in sorted(core_bone_masks.items()):
            if np.any(mask):
                add_final_segment(name, mask, segment_color(name), visible=True)
    for name, mask in sorted(moose_masks.items()):
        if np.any(mask):
            # Keep individual MOOSE structures visually distinct using only
            # medium-to-dark gray shades. Cervical, thoracic/lumbar and the
            # left/right rib families remain independently identifiable.
            if name.startswith("vertebrae_"):
                level = name.split("_")[-1]
                number = int(level[1:]) if level[1:].isdigit() else 0
                vertebra_palette = ((0.667, 0.596, 0.663), (0.698, 0.745, 0.710), (0.596, 0.506, 0.482), (0.745, 0.749, 0.773))
                moose_color = vertebra_palette[number % len(vertebra_palette)]
            elif name.startswith("rib_left_"):
                number = int(name.rsplit("_", 1)[-1])
                left_rib_palette = ((0.569, 0.639, 0.690), (0.604, 0.667, 0.714), (0.667, 0.596, 0.663), (0.698, 0.745, 0.710))
                moose_color = left_rib_palette[number % len(left_rib_palette)]
            else:
                number = int(name.rsplit("_", 1)[-1]) if name.rsplit("_", 1)[-1].isdigit() else 0
                right_rib_palette = ((0.549, 0.573, 0.675), (0.596, 0.624, 0.722), (0.667, 0.596, 0.663), (0.698, 0.745, 0.710))
                moose_color = right_rib_palette[number % len(right_rib_palette)]
            add_final_segment(name, mask, moose_color, visible=True)
    eye_output_names = {
        "eye_left": ("Eye_L", (0.35, 0.82, 0.92)),
        "eye_right": ("Eye_R", (0.25, 0.65, 0.85)),
        "eye_lens_left": ("EyeLens_L", (0.28, 0.74, 0.78)),
        "eye_lens_right": ("EyeLens_R", (0.22, 0.60, 0.68)),
        "optic_nerve_left": ("OpticNerve_L", (0.38, 0.70, 0.86)),
        "optic_nerve_right": ("OpticNerve_R", (0.30, 0.56, 0.76)),
    }
    for source_name, (output_name, output_color) in eye_output_names.items():
        component_mask = eye_component_masks[source_name]
        if np.any(component_mask):
            add_final_segment(output_name, component_mask, output_color, visible=True)
    optional_eye_labels = eye_label_names - required_eye_labels - eye_labels_found
    if optional_eye_labels:
        print("Optional eye components unavailable; continuing without: %s" % ", ".join(sorted(optional_eye_labels)))
    add_final_segment("Parotid_L", parotid_mask["left"], (0.95, 0.65, 0.35))
    add_final_segment("Parotid_R", parotid_mask["right"], (0.85, 0.45, 0.25))
    add_final_segment("InternalJugular_L", jugular_veins_mask["left"], (0.85, 0.25, 0.35))
    add_final_segment("InternalJugular_R", jugular_veins_mask["right"], (0.65, 0.15, 0.25))
    for name, mask in specialist_masks.items():
        add_final_segment(name, mask, (0.8, 0.35, 0.25), visible=True)
    print(
        "Bone created from selected TotalSegmentator labels: %s"
        % ", ".join(sorted(labels_used))
    )
    print("Added separate Eye_L/Eye_R segments from the eye and optic-nerve labels.")
    print("Added separate Parotid_L/Parotid_R segments.")
    print("Added separate InternalJugular_L/InternalJugular_R segments.")
    return bone_id
