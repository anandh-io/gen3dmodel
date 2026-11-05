"""Bone, eye, and jugular-vein extraction from TotalSegmentator outputs."""

import gc

import numpy as np
import vtk
from scipy import ndimage as ndi

from .config import (
    BONE_POSTERIOR_CUT_RAS_Y_MM,
    BONE_SMOOTHING_KERNEL_MM,
    BONE_TOTALSEG_DEVICE,
    EYE_SOURCE_LABELS,
)
from .totalsegmentator import run_total_task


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
    """Create Bone, Eyes, Parotid, and jugular-vein labels from TS outputs."""
    update_progress()
    exact_bone_names = {
        "skull", "mandible", "teeth_upper", "teeth_lower",
        "sternum", "sacrum", "hyoid",
        "costal_cartilages", "costalcartilages", "costal cartilages",
    }
    bone_name_prefixes = (
        "vertebrae_", "vertebra_", "rib_", "clavicula_", "clavicle_",
        "scapula_", "humerus_", "zygomatic_arch_", "styloid_process_",
    )
    craniofacial_only = {"skull", "teeth_upper", "teeth_lower"}
    eye_label_names = set(EYE_SOURCE_LABELS)
    def parotid_side(label_name):
        normalized_name = label_name.lower().replace("_", "").replace(" ", "")
        if normalized_name in ("parotidglandleft", "parotidleft"):
            return "left"
        if normalized_name in ("parotidglandright", "parotidright"):
            return "right"
        return None

    jugular_label_names = {
        "internal_jugular_vein_left",
        "internal_jugular_vein_right",
    }

    def is_selected_bone_label(label_name):
        return (
            label_name in exact_bone_names
            or label_name.startswith(bone_name_prefixes)
        )

    bone_mask = np.zeros(ct.shape, dtype=bool)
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
            ),
            None
        )
        if label_name is None:
            continue
        source_mask = slicer.util.arrayFromSegmentBinaryLabelmap(
            total_segmentation, source_id, volume
        ).astype(bool)
        if source_mask.shape != ct.shape:
            raise RuntimeError(
                "Bone label geometry does not match the CT: %s"
                % label_name
            )
        bone_mask |= source_mask
        labels_used.add(label_name)

    slicer.mrmlScene.RemoveNode(total_segmentation)
    gc.collect()

    eyes_mask = np.zeros(ct.shape, dtype=bool)
    parotid_mask = np.zeros(ct.shape, dtype=bool)
    jugular_veins_mask = np.zeros(ct.shape, dtype=bool)
    craniofacial_found = set()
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
        ),
        "head_glands_cavities": sorted(
            eye_label_names
            | {"parotid_gland_left", "parotid_gland_right"}
        ),
    }
    required_nonzero = {
        "craniofacial_structures": craniofacial_only,
        "headneck_bones_vessels": jugular_label_names,
        "head_glands_cavities": labels_to_import["head_glands_cavities"],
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
                        or parotid_side(name) is not None
                    ),
                    None,
                )
                if label_name is None:
                    continue
                parotid_label_side = parotid_side(label_name)
                if task_name == "head_glands_cavities":
                    if label_name not in eye_label_names and parotid_label_side is None:
                        continue
                elif task_name == "headneck_bones_vessels":
                    if (not is_selected_bone_label(label_name)
                            and label_name not in jugular_label_names):
                        continue
                elif not is_selected_bone_label(label_name):
                    continue
                if label_name in craniofacial_only and task_name != "craniofacial_structures":
                    continue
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
                if label_name in eye_label_names:
                    eyes_mask |= label_mask
                elif parotid_label_side is not None:
                    parotid_mask |= label_mask
                elif label_name in jugular_label_names:
                    jugular_veins_mask |= label_mask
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

    # These labels are supplied by different tasks. Check the combined result
    # only after every task has had a chance to contribute its predictions.
    missing_craniofacial = craniofacial_only - craniofacial_found
    if missing_craniofacial:
        raise RuntimeError(
            "craniofacial_structures did not produce required Bone labels: %s"
            % ", ".join(sorted(missing_craniofacial))
        )
    missing_eyes = eye_label_names - eye_labels_found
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

    if BONE_POSTERIOR_CUT_RAS_Y_MM is not None:
        ijk_to_ras = vtk.vtkMatrix4x4()
        volume.GetIJKToRASMatrix(ijk_to_ras)
        i_grid = np.arange(ct.shape[2], dtype=np.float32)[None, :]
        j_grid = np.arange(ct.shape[1], dtype=np.float32)[:, None]
        for slice_index in range(ct.shape[0]):
            ras_y = (
                ijk_to_ras.GetElement(1, 0) * i_grid
                + ijk_to_ras.GetElement(1, 1) * j_grid
                + ijk_to_ras.GetElement(1, 2) * slice_index
                + ijk_to_ras.GetElement(1, 3)
            )
            bone_mask[slice_index] &= (
                ras_y >= float(BONE_POSTERIOR_CUT_RAS_Y_MM)
            )

    if BONE_SMOOTHING_KERNEL_MM > 0:
        spacing_kji = volume.GetSpacing()[::-1]
        kernel_size = []
        for axis_spacing in spacing_kji:
            size = max(
                1, int(np.ceil(BONE_SMOOTHING_KERNEL_MM / axis_spacing))
            )
            if size % 2 == 0:
                size += 1
            kernel_size.append(size)
        bone_mask = ndi.median_filter(
            bone_mask.astype(np.uint8),
            size=tuple(kernel_size),
            mode="nearest"
        ).astype(bool)

    if not np.any(bone_mask):
        raise RuntimeError(
            "No Bone voxels were produced. Check TotalSegmentator outputs."
        )

    bone_id = add_final_segment(
        "Bone", bone_mask, (0.83, 0.83, 0.83), visible=True
    )
    add_final_segment("Eyes", eyes_mask, (0.35, 0.82, 0.92))
    add_final_segment("Parotid", parotid_mask, (0.72, 0.46, 0.75))
    add_final_segment(
        "Internal jugular vein", jugular_veins_mask, (0.85, 0.25, 0.35)
    )
    print(
        "Bone created from selected TotalSegmentator labels: %s"
        % ", ".join(sorted(labels_used))
    )
    print("Added one Eyes segment from both eyes and both optic nerves.")
    print("Added one Parotid segment combining left/right parotid labels.")
    print("Added one Internal jugular vein segment from left/right labels.")
    return bone_id
