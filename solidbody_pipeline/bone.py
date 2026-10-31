"""Bone, eye, and jugular-vein extraction from TotalSegmentator outputs."""

import glob
import os
import subprocess
import tempfile
import time

import numpy as np
import vtk
from scipy import ndimage as ndi

from .config import (
    BONE_POSTERIOR_CUT_RAS_Y_MM,
    BONE_SMOOTHING_KERNEL_MM,
    BONE_TOTALSEG_DEVICE,
)


def create_bone_from_totalsegmentator(
    slicer,
    volume,
    ct,
    total_segmentation,
    update_progress,
    progress_label,
    add_final_segment,
):
    """Create Bone, Eyes, Parotid, and jugular-vein labels from TS outputs."""
    update_progress()
    slicer_bin = slicer.app.applicationDirPath()
    slicer_root = os.path.dirname(slicer_bin)
    python_slicer = os.path.join(slicer_bin, "PythonSlicer.exe")
    totalsegmentator_exe = os.path.join(
        slicer_root, "lib", "Python", "Scripts", "TotalSegmentator.exe"
    )
    missing_programs = [
        path for path in (python_slicer, totalsegmentator_exe)
        if not os.path.isfile(path)
    ]
    if missing_programs:
        raise RuntimeError(
            "Could not find the TotalSegmentator command-line programs: %s"
            % ", ".join(missing_programs)
        )

    exact_bone_names = {
        "skull", "mandible", "teeth_upper", "teeth_lower",
        "sternum", "sacrum", "hyoid",
    }
    bone_name_prefixes = (
        "vertebrae_", "vertebra_", "rib_", "clavicula_", "clavicle_",
        "scapula_", "humerus_", "zygomatic_arch_", "styloid_process_",
    )
    craniofacial_only = {"skull", "teeth_upper", "teeth_lower"}
    eye_label_names = {"eye_left", "eye_right"}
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

    def label_name_from_file(filepath):
        name = os.path.basename(filepath).lower()
        if name.endswith(".nii.gz"):
            return name[:-7]
        if name.endswith(".nii"):
            return name[:-4]
        return os.path.splitext(name)[0]

    def is_selected_bone_label(label_name):
        return (
            label_name in exact_bone_names
            or label_name.startswith(bone_name_prefixes)
        )

    def start_bone_task(ct_path, output_dir, task_name, log_file):
        os.makedirs(output_dir, exist_ok=True)
        print(
            "TotalSegmentator CLI task '%s' input/reference volume: %s (%s); "
            "the task receives this volume saved to NIfTI."
            % (task_name, volume.GetName(), volume.GetID())
        )
        command = [
            python_slicer,
            totalsegmentator_exe,
            "-i", ct_path,
            "-o", output_dir,
            "--device", BONE_TOTALSEG_DEVICE,
            "--task", task_name,
            "--higher_order_resampling",
        ]
        # Omitting acceleration flags selects Normal quality and the
        # normal-resolution model.
        output_log = open(log_file, "w", encoding="utf-8")
        try:
            process = subprocess.Popen(
                command, stdout=output_log, stderr=subprocess.STDOUT
            )
        except Exception:
            output_log.close()
            raise
        return process, output_log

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

    eyes_mask = np.zeros(ct.shape, dtype=bool)
    parotid_mask = np.zeros(ct.shape, dtype=bool)
    jugular_veins_mask = np.zeros(ct.shape, dtype=bool)
    craniofacial_found = set()
    eye_labels_found = set()
    parotid_labels_found = set()
    jugular_labels_found = set()
    with tempfile.TemporaryDirectory(prefix="SlicerBoneSeg_") as work_dir:
        ct_path = os.path.join(work_dir, "input_ct.nii.gz")
        if not slicer.util.saveNode(volume, ct_path):
            raise RuntimeError("Could not save the CT as a temporary NIfTI.")

        task_names = (
            "craniofacial_structures",
            "headneck_bones_vessels",
            "head_glands_cavities",
        )
        task_processes = {}
        try:
            for task_name in task_names:
                task_output_dir = os.path.join(work_dir, task_name)
                progress_label.setText(
                    "Starting the {} task in parallel. Please wait.".format(
                        task_name
                    )
                )
                slicer.app.processEvents()
                task_processes[task_name] = start_bone_task(
                    ct_path,
                    task_output_dir,
                    task_name,
                    os.path.join(task_output_dir, "totalsegmentator.log"),
                )

            progress_label.setText(
                "Running the Bone tasks in parallel. Please wait."
            )
            while any(
                process.poll() is None
                for process, _ in task_processes.values()
            ):
                slicer.app.processEvents()
                time.sleep(0.1)

            task_failures = []
            for task_name, (process, _) in task_processes.items():
                if process.returncode == 0:
                    continue
                task_output_dir = os.path.join(work_dir, task_name)
                log_file = os.path.join(task_output_dir, "totalsegmentator.log")
                try:
                    with open(
                        log_file, "r", encoding="utf-8", errors="replace"
                    ) as f:
                        log_text = f.read()[-5000:]
                except Exception:
                    log_text = "Could not read the TotalSegmentator log."
                task_failures.append(
                    "TotalSegmentator task '%s' failed.\n\n%s"
                    % (task_name, log_text)
                )
            if task_failures:
                raise RuntimeError("\n\n".join(task_failures))
        finally:
            for process, output_log in task_processes.values():
                if process.poll() is None:
                    process.terminate()
                    process.wait()
                output_log.close()

        for task_name in task_names:
            task_output_dir = os.path.join(work_dir, task_name)
            for filepath in glob.glob(os.path.join(task_output_dir, "*.nii*")):
                label_name = label_name_from_file(filepath)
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
                if task_name == "craniofacial_structures":
                    craniofacial_found.add(label_name)
                if task_name == "head_glands_cavities":
                    if label_name in eye_label_names:
                        eye_labels_found.add(label_name)
                    if parotid_label_side is not None:
                        parotid_labels_found.add(parotid_label_side)
                if task_name == "headneck_bones_vessels" and label_name in jugular_label_names:
                    jugular_labels_found.add(label_name)
                label_node = slicer.util.loadLabelVolume(filepath)
                if not label_node:
                    raise RuntimeError(
                        "Could not load TotalSegmentator label: %s" % filepath
                    )
                try:
                    label_matrix = vtk.vtkMatrix4x4()
                    volume_matrix = vtk.vtkMatrix4x4()
                    label_node.GetIJKToRASMatrix(label_matrix)
                    volume.GetIJKToRASMatrix(volume_matrix)
                    if not np.allclose(
                        [
                            [label_matrix.GetElement(row, column) for column in range(4)]
                            for row in range(4)
                        ],
                        [
                            [volume_matrix.GetElement(row, column) for column in range(4)]
                            for row in range(4)
                        ],
                        atol=1e-4,
                    ):
                        raise RuntimeError(
                            "TotalSegmentator label geometry does not match "
                            "the selected 0.5-mm CT: %s" % label_name
                        )
                    label_array = slicer.util.arrayFromVolume(label_node)
                    if label_array.shape != ct.shape:
                        raise RuntimeError(
                            "Bone label geometry does not match the CT: %s"
                            % label_name
                        )
                    label_mask = label_array > 0
                    if label_name in eye_label_names:
                        eyes_mask |= label_mask
                    elif parotid_label_side is not None:
                        parotid_mask |= label_mask
                    elif label_name in jugular_label_names:
                        jugular_veins_mask |= label_mask
                    else:
                        bone_mask |= label_mask
                        labels_used.add(label_name)
                finally:
                    slicer.mrmlScene.RemoveNode(label_node)

        required_craniofacial = craniofacial_only
        missing_craniofacial = required_craniofacial - craniofacial_found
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
    print("Added one Eyes segment from left/right eye labels.")
    print("Added one Parotid segment combining left/right parotid labels.")
    print("Added one Internal jugular vein segment from left/right labels.")
    return bone_id
