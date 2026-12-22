"""Memory-bounded TotalSegmentator CLI execution and task-output auditing."""

import gc
import codecs
import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sysconfig
import tempfile
import time

import numpy as np

from .progress import TaskLogProgress, stop_process_tree
from .config import AI_TITLE, CONFIGURATION_IDENTITY, TOTAL_INDIVIDUAL_LABELS


_INPUT_FINGERPRINTS = {}
_THREADS_RESAMPLE = 1
_THREADS_SAVING = 1
_OPTIONAL_MISSING_LABELS = {"craniofacial_structures": {"teeth_upper", "teeth_lower"}}


def _input_fingerprint(slicer, volume):
    """Hash the input in small slabs so caching does not duplicate the CT."""
    import vtk

    image_data = volume.GetImageData()
    if image_data is None:
        raise RuntimeError("The TotalSegmentator input volume has no image data.")
    cache_key = (
        volume.GetID(),
        volume.GetMTime(),
        image_data.GetMTime(),
    )
    if cache_key in _INPUT_FINGERPRINTS:
        return _INPUT_FINGERPRINTS[cache_key]

    array = slicer.util.arrayFromVolume(volume)
    digest = hashlib.sha256()
    digest.update(str(tuple(image_data.GetDimensions())).encode("ascii"))
    digest.update(str(tuple(volume.GetSpacing())).encode("ascii"))
    digest.update(str(array.dtype).encode("ascii"))
    matrix = vtk.vtkMatrix4x4()
    volume.GetIJKToRASMatrix(matrix)
    digest.update(
        repr(
            tuple(
                matrix.GetElement(row, column)
                for row in range(4)
                for column in range(4)
            )
        ).encode("ascii")
    )
    for z_start in range(0, array.shape[0], 8):
        digest.update(np.ascontiguousarray(array[z_start:z_start + 8]).view(np.uint8))
    fingerprint = digest.hexdigest()
    _INPUT_FINGERPRINTS[cache_key] = fingerprint
    return fingerprint


def _installed_version(package_name):
    try:
        return importlib.metadata.version(package_name)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _command_paths(slicer):
    slicer_bin = slicer.app.applicationDirPath()
    python_slicer = shutil.which("PythonSlicer")
    if not python_slicer:
        python_slicer = os.path.join(slicer_bin, "PythonSlicer.exe")
    executable_dir = sysconfig.get_path("scripts")
    total_segmentator = os.path.join(executable_dir, "TotalSegmentator.exe")
    missing = [
        path for path in (python_slicer, total_segmentator)
        if not path or not os.path.isfile(path)
    ]
    if missing:
        raise RuntimeError(
            "Could not locate TotalSegmentator CLI executables: %s"
            % ", ".join(missing)
        )
    return python_slicer, total_segmentator


def _expected_labels(task_name):
    try:
        from totalsegmentator.map_to_binary import class_map
    except Exception as exc:
        raise RuntimeError(
            "Could not read the installed TotalSegmentator class map: %s" % exc
        )
    if task_name not in class_map:
        raise RuntimeError(
            "Installed TotalSegmentator does not define a class map for task %r."
            % task_name
        )
    return [str(name) for name in class_map[task_name].values()]


def _audit_output_directory(
    output_dir, expected_labels, expected_dimensions, expected_affine, optional_missing_labels=()
):
    import nibabel as nib

    generated = []
    missing = []
    zero_voxel = []
    invalid = []
    for label_name in expected_labels:
        path = os.path.join(output_dir, label_name + ".nii.gz")
        if not os.path.isfile(path):
            missing.append(label_name)
            continue
        try:
            image = nib.load(path)
            if tuple(image.shape[:3]) != tuple(expected_dimensions):
                raise ValueError(
                    "dimensions %s != %s"
                    % (tuple(image.shape[:3]), tuple(expected_dimensions))
                )
            if len(image.shape) != 3:
                raise ValueError("expected a 3D label image")
            if image.get_data_dtype().kind not in "biu":
                raise ValueError(
                    "expected an integer label datatype, got %s"
                    % image.get_data_dtype()
                )
            if not np.allclose(image.affine, expected_affine, atol=1e-4):
                raise ValueError("NIfTI affine does not match the CT reference")
            voxel_count = 0
            for z_start in range(0, image.shape[2], 8):
                slab = np.asanyarray(
                    image.dataobj[:, :, z_start:z_start + 8]
                )
                if slab.dtype.kind not in "biu":
                    if not np.all(np.isfinite(slab)):
                        raise ValueError("label image contains non-finite values")
                voxel_count += int(np.count_nonzero(slab))
            if voxel_count == 0:
                zero_voxel.append(label_name)
            generated.append(label_name)
        except Exception as exc:
            invalid.append("%s (%s)" % (label_name, exc))
    return {
        "expected": expected_labels,
        "generated": generated,
        "missing": missing,
        "zero_voxel": zero_voxel,
        "invalid": invalid,
        "optional_missing": sorted(set(missing) & set(optional_missing_labels)),
        "complete": not (set(missing) - set(optional_missing_labels)) and not invalid,
    }


def _write_audit(path, audit):
    temporary_path = path + ".tmp"
    with open(temporary_path, "w", encoding="utf-8") as audit_file:
        json.dump(audit, audit_file, indent=2, sort_keys=True)
    os.replace(temporary_path, path)


def _task_cache_directory(
    root, task_name, expected_labels, dimensions, affine, versions, settings
):
    candidates = [
        os.path.join(root, task_name),
    ]
    candidates.extend(
        os.path.join(root, name)
        for name in sorted(os.listdir(root), reverse=True)
        if name.startswith(task_name + "_attempt_")
    )
    for output_dir in candidates:
        manifest_path = os.path.join(output_dir, "task_audit.json")
        if not os.path.isfile(manifest_path):
            continue
        try:
            with open(manifest_path, "r", encoding="utf-8") as manifest_file:
                manifest = json.load(manifest_file)
            # Required nonempty labels are an acceptance policy, not a model
            # input. Re-audit successful inference when that policy changes.
            prediction_settings = {key: value for key, value in settings.items()
                                   if key != "required_nonzero_labels"}
            saved_settings = {key: value for key, value in manifest.get("settings", {}).items()
                              if key != "required_nonzero_labels"}
            if (
                manifest.get("exit_code") == 0
                and manifest.get("expected") == expected_labels
                and manifest.get("versions") == versions
                and saved_settings == prediction_settings
            ):
                audit = _audit_output_directory(
                    output_dir, expected_labels, dimensions, affine,
                    _OPTIONAL_MISSING_LABELS.get(task_name, ())
                )
                audit["required_nonzero_labels"] = sorted(settings.get("required_nonzero_labels", ()))
                audit["required_zero_voxel"] = sorted(
                    set(audit["required_nonzero_labels"]) & set(audit["zero_voxel"])
                )
                if audit["complete"] and not audit["required_zero_voxel"]:
                    audit["completed"] = True
                    return output_dir, audit
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return None, None


def _run_cli_task(
    slicer, volume, task_name, quality, cpu, update_progress,
    required_nonzero_labels=(),
    higher_order_resampling=False,
):
    import vtk

    start_time = time.time()
    expected_labels = _expected_labels(task_name)
    requested_device = "cpu" if cpu else "gpu"
    effective_device = requested_device
    versions = {
        "TotalSegmentator": _installed_version("TotalSegmentator"),
        "nnunetv2": _installed_version("nnunetv2"),
        "nibabel": _installed_version("nibabel"),
    }
    settings = {
        "quality": quality,
        "device": requested_device,
        "requested_device": requested_device,
        "nr_thr_resamp": _THREADS_RESAMPLE,
        "nr_thr_saving": _THREADS_SAVING,
        "higher_order_resampling": higher_order_resampling,
        "body_seg": False,
        "force_split": False,
        "remove_small_blobs": False,
        "required_nonzero_labels": sorted(required_nonzero_labels),
    }
    image_dimensions = tuple(volume.GetImageData().GetDimensions())
    if CONFIGURATION_IDENTITY is not None:
        settings["configuration_identity"] = CONFIGURATION_IDENTITY
    reference_matrix_vtk = vtk.vtkMatrix4x4()
    volume.GetIJKToRASMatrix(reference_matrix_vtk)
    reference_affine = np.asarray(
        [
            [
                reference_matrix_vtk.GetElement(row, column)
                for column in range(4)
            ]
            for row in range(4)
        ],
        dtype=np.float64,
    )

    cache_root = os.path.join(
        tempfile.gettempdir(),
        "SlicerTotalSegmentatorCache",
        _input_fingerprint(slicer, volume),
    )
    os.makedirs(cache_root, exist_ok=True)
    cached_dir, cached_audit = _task_cache_directory(
        cache_root,
        task_name,
        expected_labels,
        image_dimensions,
        reference_affine,
        versions,
        settings,
    )
    if cached_dir:
        update_progress("Reusing cached %s predictions; validating saved labels..." % task_name)
        with open(
            os.path.join(cached_dir, "task_audit.json"),
            "r",
            encoding="utf-8",
        ) as manifest_file:
            cached_manifest = json.load(manifest_file)
        print(
            "TotalSegmentator task '%s': reusing validated cache at %s."
            % (task_name, cached_dir)
        )
        audit = dict(cached_manifest)
        audit.update(cached_audit)
        audit.update(
            {
                "exit_code": 0,
                "cache_hit": True,
                "output_directory": cached_dir,
                "settings": settings,
            }
        )
        _print_task_audit(task_name, audit)
        return cached_dir, audit

    python_slicer, total_segmentator = _command_paths(slicer)
    import nibabel as nib

    input_path = os.path.join(cache_root, "input_ct.nii.gz")
    input_matches = False
    if os.path.isfile(input_path):
        try:
            input_image = nib.load(input_path)
            input_matches = (
                tuple(input_image.shape[:3]) == image_dimensions
                and np.allclose(input_image.affine, reference_affine, atol=1e-4)
            )
        except Exception as exc:
            print("Cached TotalSegmentator input could not be read: %s" % exc)
    if not input_matches:
        update_progress("Saving the CT input for %s (large volumes can take time)..." % task_name)
        if os.path.isfile(input_path):
            input_path = os.path.join(
                cache_root, "input_ct_rebuilt_%d.nii.gz" % int(time.time())
            )
        if not slicer.util.saveNode(volume, input_path):
            raise RuntimeError("Could not save the selected CT as temporary NIfTI.")
        input_image = nib.load(input_path)
        if (
            tuple(input_image.shape[:3]) != image_dimensions
            or not np.allclose(input_image.affine, reference_affine, atol=1e-4)
        ):
            raise RuntimeError(
                "The saved NIfTI input does not match the selected CT geometry."
            )

    task_output_dir = os.path.join(cache_root, task_name)
    if os.path.exists(task_output_dir):
        task_output_dir = tempfile.mkdtemp(
            prefix=task_name + "_attempt_", dir=cache_root
        )
    else:
        os.makedirs(task_output_dir)
    log_path = os.path.join(task_output_dir, "totalsegmentator.log")
    command = [
        python_slicer,
        total_segmentator,
        "-i", input_path,
        "-o", task_output_dir,
        "--task", task_name,
        "--nr_thr_resamp", str(_THREADS_RESAMPLE),
        "--nr_thr_saving", str(_THREADS_SAVING),
        "--device", "cpu" if cpu else "gpu",
    ]
    if quality == "fast":
        command.append("--fast")
    elif quality == "faster":
        command.append("--fastest")
    elif quality != "normal":
        raise ValueError("Unsupported TotalSegmentator quality setting: %s" % quality)
    if higher_order_resampling:
        command.append("--higher_order_resampling")
    print(
        "TotalSegmentator %s %s %s; nr_thr_resamp=%d, nr_thr_saving=%d, "
        "quality=%s, requested_device=%s, effective_device=%s, "
        "higher_order_resampling=%s, body_seg=False, force_split=False, "
        "remove_small_blobs=False."
        % (
            _installed_version("TotalSegmentator"),
            _installed_version("nnunetv2"),
            _installed_version("nibabel"),
            _THREADS_RESAMPLE,
            _THREADS_SAVING,
            quality,
            requested_device,
            effective_device,
            higher_order_resampling,
        )
    )
    print(
        "TotalSegmentator task '%s' start; input/reference=%s (%s); "
        "output=%s; expected labels=%d."
        % (
            task_name,
            volume.GetName(),
            volume.GetID(),
            task_output_dir,
            len(expected_labels),
        )
    )
    update_progress("Running %s task %s..." % (AI_TITLE, task_name))
    process = None
    exit_code = None
    task_error = None
    log_progress = TaskLogProgress()
    last_progress_refresh = 0.0
    child_environment = os.environ.copy()
    child_environment["PYTHONUNBUFFERED"] = "1"
    try:
        with open(log_path, "w", encoding="utf-8") as output_log:
            process = subprocess.Popen(
                command,
                stdout=output_log,
                stderr=subprocess.STDOUT,
                env=child_environment,
                **({"start_new_session": True} if os.name != "nt" else {}),
            )
            # Tail the existing log rather than using a pipe that could block
            # the GUI or fill up while a large model is running.
            with open(log_path, "rb") as progress_log:
                decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
                while process.poll() is None:
                    chunk = progress_log.read(65536)
                    if chunk:
                        log_progress.feed(decoder.decode(chunk))
                    now = time.monotonic()
                    if now - last_progress_refresh >= 1.0:
                        update_progress("%s: %s" % (task_name, log_progress.phase))
                        last_progress_refresh = now
                    else:
                        slicer.app.processEvents()
                    check_cancelled = getattr(update_progress, "check_cancelled", lambda: None)
                    check_cancelled()
                    time.sleep(0.2)
            exit_code = process.wait()
    except Exception as exc:
        task_error = exc
    finally:
        stop_process_tree(process)

    if requested_device == "gpu":
        try:
            with open(log_path, "r", encoding="utf-8", errors="replace") as log_file:
                if any("running on cpu" in line.lower() for line in log_file):
                    effective_device = "cpu"
        except OSError as log_error:
            print(
                "Could not inspect TotalSegmentator device fallback in %s: %s"
                % (log_path, log_error)
            )

    update_progress("Checking %s output files and reference geometry..." % task_name)
    audit = _audit_output_directory(
        task_output_dir, expected_labels, image_dimensions, reference_affine,
        _OPTIONAL_MISSING_LABELS.get(task_name, ())
    )
    audit.update(
        {
            "task": task_name,
            "started_at": start_time,
            "ended_at": time.time(),
            "elapsed_seconds": time.time() - start_time,
            "exit_code": exit_code,
            "output_directory": task_output_dir,
            "quality": quality,
            "device": effective_device,
            "requested_device": requested_device,
            "nr_thr_resamp": _THREADS_RESAMPLE,
            "nr_thr_saving": _THREADS_SAVING,
            "higher_order_resampling": higher_order_resampling,
            "body_seg": False,
            "force_split": False,
            "remove_small_blobs": False,
            "required_nonzero_labels": sorted(required_nonzero_labels),
            "required_zero_voxel": sorted(
                set(required_nonzero_labels) & set(audit["zero_voxel"])
            ),
            "completed": (
                exit_code == 0
                and audit["complete"]
                and not (
                    set(required_nonzero_labels) & set(audit["zero_voxel"])
                )
            ),
            "cache_hit": False,
            "versions": versions,
            "settings": settings,
            "command": command,
        }
    )
    _write_audit(os.path.join(task_output_dir, "task_audit.json"), audit)
    print(
        "TotalSegmentator task '%s' end; elapsed=%.1fs; exit_code=%s."
        % (task_name, audit["elapsed_seconds"], exit_code)
    )
    _print_task_audit(task_name, audit)
    if task_error is not None:
        raise RuntimeError(
            "Could not run TotalSegmentator task '%s': %s. Output and audit "
            "were retained at %s."
            % (task_name, task_error, task_output_dir)
        ) from task_error
    if exit_code != 0:
        try:
            with open(log_path, "r", encoding="utf-8", errors="replace") as log_file:
                log_tail = log_file.read()[-6000:]
        except OSError as cleanup_error:
            log_tail = "Could not read task log: %s" % cleanup_error
        raise RuntimeError(
            "TotalSegmentator task '%s' failed with exit code %s. "
            "Output and audit were retained at %s.\n%s"
            % (task_name, exit_code, task_output_dir, log_tail)
        )
    if not audit["complete"] or audit["required_zero_voxel"]:
        raise RuntimeError(
            "TotalSegmentator task '%s' did not produce a complete readable "
            "prediction with non-empty required labels %s. See task audit at %s."
            % (
                task_name,
                audit["required_zero_voxel"],
                os.path.join(task_output_dir, "task_audit.json"),
            )
        )
    return task_output_dir, audit


def _print_task_audit(task_name, audit):
    status = (
        "INCOMPLETE"
        if not audit.get("complete") or not audit.get("completed", True)
        else "PASS_WITH_OPTIONAL_MISSING_LABELS"
        if audit.get("optional_missing")
        else "PASS_WITH_EMPTY_LABELS"
        if audit.get("zero_voxel")
        else "PASS"
    )
    print(
        "Task audit [%s]: expected labels=[%s]; generated/readable labels=[%s]; "
        "missing=%s; invalid=%s; zero-voxel=%s; status=%s; output=%s."
        % (
            task_name,
            ", ".join(audit.get("expected", [])),
            ", ".join(audit.get("generated", [])),
            audit.get("missing", []),
            audit.get("invalid", []),
            audit.get("zero_voxel", []),
            status,
            audit.get("output_directory", "<cache>"),
        )
    )


def run_total_task(
    slicer, volume, task_name, subset_labels, update_progress, quality, cpu,
    higher_order_resampling=False,
    required_nonzero_labels=None,
):
    """Run one synchronous task, audit its files, and import only complete output."""
    start_task = getattr(update_progress, "start_task", None)
    if start_task is not None:
        start_task(task_name)
    else:
        update_progress("Preparing %s task %s..." % (AI_TITLE, task_name))
    expected_labels = _expected_labels(task_name)
    labels_to_import = (
        expected_labels if subset_labels is None else list(subset_labels)
    )
    optional_teeth = _OPTIONAL_MISSING_LABELS.get(task_name, set())
    labels_to_import = [name for name in labels_to_import if name in expected_labels or name not in optional_teeth]
    unknown_labels = sorted(set(labels_to_import) - set(expected_labels))
    if unknown_labels:
        raise ValueError(
            "Task %s does not provide requested import labels: %s."
            % (task_name, ", ".join(unknown_labels))
        )
    required_labels = (
        labels_to_import if required_nonzero_labels is None and subset_labels is not None
        else list(required_nonzero_labels or ())
    )
    if set(required_labels) - set(labels_to_import):
        raise ValueError("Required nonempty labels must also be selected for import.")
    task_output_dir, audit = _run_cli_task(
        slicer,
        volume,
        task_name,
        quality,
        cpu,
        update_progress,
        required_nonzero_labels=required_labels,
        higher_order_resampling=higher_order_resampling,
    )
    absent_optional = optional_teeth & set(audit.get("missing", ()))
    if absent_optional:
        print("TotalSegmentator %s: optional teeth outputs missing (%s); continuing Bone without them." % (
            task_name, ", ".join(sorted(absent_optional))), flush=True)
        labels_to_import = [name for name in labels_to_import if name not in absent_optional]
    update_progress("Importing %s labels into Slicer..." % task_name)
    temp_name = slicer.mrmlScene.GenerateUniqueName(
        "_TS_Temporary_" + task_name
    )
    temp_segmentation = slicer.mrmlScene.AddNewNodeByClass(
        "vtkMRMLSegmentationNode", temp_name
    )
    temp_segmentation.CreateDefaultDisplayNodes()
    temp_segmentation.SetReferenceImageGeometryParameterFromVolumeNode(volume)
    temp_segmentation.SetAttribute("SolidBody.TemporaryOwner", "TotalSegmentator")
    temp_segmentation.SetAttribute("SolidBody.TotalSegmentatorTask", task_name)
    temp_segmentation.SetAttribute(
        "SolidBody.TotalSegmentatorOutputDirectory", task_output_dir
    )
    try:
        slicer.app.processEvents()
        widget = slicer.modules.totalsegmentator.widgetRepresentation().self()
        if widget.logic is None:
            raise RuntimeError("TotalSegmentator module did not initialize its logic.")
        widget.logic.useStandardSegmentNames = True
        if subset_labels is None and not absent_optional:
            widget.logic.readSegmentationFolder(
                temp_segmentation, task_output_dir, task_name
            )
        else:
            widget.logic.readSegmentationFolder(
                temp_segmentation,
                task_output_dir,
                None,
                subset=labels_to_import,
            )
        segmentation = temp_segmentation.GetSegmentation()
        # The extension creates segments with machine-label IDs, then may
        # rename their display names through Slicer terminology (for example
        # kidney_left -> "Kidney, left"). Validate identity, not presentation.
        actual_labels = {
            segmentation.GetNthSegmentID(index)
            for index in range(segmentation.GetNumberOfSegments())
        }
        missing_imports = sorted(set(labels_to_import) - actual_labels)
        if missing_imports:
            raise RuntimeError(
                "Task '%s' produced complete files but did not import these "
                "labels into Slicer: %s."
                % (task_name, ", ".join(missing_imports))
            )
        expected_shape = tuple(reversed(volume.GetImageData().GetDimensions()))
        for segment_index in range(segmentation.GetNumberOfSegments()):
            update_progress(
                "%s: validating imported label %d/%d..."
                % (task_name, segment_index + 1, segmentation.GetNumberOfSegments())
            )
            segment_id = segmentation.GetNthSegmentID(segment_index)
            label_array = slicer.util.arrayFromSegmentBinaryLabelmap(
                temp_segmentation, segment_id, volume
            )
            if tuple(label_array.shape) != expected_shape:
                raise RuntimeError(
                    "Imported TotalSegmentator label %s does not match the "
                    "reference volume dimensions."
                    % segmentation.GetSegment(segment_id).GetName()
                )
            del label_array
        print(
            "Imported TotalSegmentator task '%s': %d/%d labels; "
            "reference volume=%s (%s)."
            % (
                task_name,
                len(actual_labels),
                len(labels_to_import),
                volume.GetName(),
                volume.GetID(),
            )
        )
        return temp_segmentation
    except Exception:
        slicer.mrmlScene.RemoveNode(temp_segmentation)
        raise
    finally:
        gc.collect()


def normalize_label_name(name):
    """Normalize TS names so display names and machine labels map consistently."""
    return "".join(character.lower() for character in name if character.isalnum())


def group_total_label(segment_id):
    """Map a TotalSegmentator machine label to one final class."""
    name = normalize_label_name(segment_id)
    if name == "costalcartilages":
        return "costal_cartilages"
    if segment_id in TOTAL_INDIVIDUAL_LABELS:
        return segment_id
    if name in ("esophagus", "oesophagus"):
        return "Oesophagus"
    if name == "trachea":
        return "Trachea"
    if name == "spinalcord":
        return "SpinalCord"
    if name == "brain":
        return "Brain"
    if name.startswith("lung"):
        return "Lung"
    if name == "thyroidgland":
        return "Thyroid"
    if name.startswith("autochthon"):
        return "Discard"
    bone_exact = {"skull", "sacrum", "sternum", "costalcartilages"}
    bone_prefixes = (
        "vertebrae", "rib", "hip", "humerus", "scapula", "clavicula", "femur"
    )
    if name in bone_exact or name.startswith(bone_prefixes):
        return "Discard"
    # The final schema intentionally has no catch-all organ/tissue class.
    # Unsupported TotalSegmentator labels are omitted rather than merged.
    return "Discard"
