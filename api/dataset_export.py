"""Local-only dataset writer, embedded in /ui. No patient data is uploaded."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import zipfile


LEGACY_DATASET_CLASSES = (
    "Air", "Body", "Skull", "Mandible", "costal_cartilages",
    "Brain", "SpinalCord", "Eye_L", "Eye_R", "Submandibular_L", "Submandibular_R",
    "Parotid_L", "Parotid_R", "Thyroid", "InternalJugular_L", "InternalJugular_R",
    "CricoidCartilage", "SubclavianArtery_L", "SubclavianArtery_R",
    "CommonCarotidArtery_L", "CommonCarotidArtery_R",
)
# Append new IDs so the first 21 remain stable. Older scenes lack both labels.
NECK_CLASSES = ("ThyroidCartilage", "Hyoid")
COMBINED_AIR_CLASSES = LEGACY_DATASET_CLASSES + NECK_CLASSES
SPLIT_AIR_CLASSES = COMBINED_AIR_CLASSES + ("Trachea",)
OESOPHAGUS_CLASSES = SPLIT_AIR_CLASSES + ("Oesophagus",)
INTERNAL_CAROTIDS = ("InternalCarotid_L", "InternalCarotid_R")
CAROTID_CLASSES = OESOPHAGUS_CLASSES + INTERNAL_CAROTIDS
DATASET_CLASSES = CAROTID_CLASSES + ("Brainstem",)
TRAINING_CLASS_ORDER = DATASET_CLASSES
# This module also runs as a standalone script in Slicer. Keep in sync with config.MANUAL_LABELS.
MANUAL_CLASSES = ("Cochlea_L", "Cochlea_R", "OpticChiasm", "CavernousSinus")



PATIENT_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}"


def normalize_patient_id(patient, preserve_numeric=False):
    patient = str(patient).strip()
    # Retain compatibility with existing HN_### datasets. Source-derived IDs
    # can preserve numeric and mixed alphanumeric values exactly.
    has_hn_prefix = patient.upper().startswith("HN_")
    suffix = patient[3:] if has_hn_prefix else patient
    if not preserve_numeric and re.fullmatch(r"[0-9]+", suffix):
        suffix = suffix.zfill(3)
    if not suffix:
        raise ValueError("Enter the original patient ID.")
    # All exported patient stems use the project HN_ prefix. Source-derived
    # numeric and mixed IDs retain their original value after that prefix.
    patient = "HN_" + suffix
    if (not re.fullmatch(PATIENT_PATTERN, patient)
            or patient.endswith(".")
            or patient.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *{"COM%d" % n for n in range(1, 10)}, *{"LPT%d" % n for n in range(1, 10)}}):
        raise ValueError("Use a patient ID of 1–100 letters, digits, underscores, hyphens or dots; start with a letter/digit. No paths, spaces or reserved filenames.")
    return patient


def source_patient_identity(volume):
    """Read available DICOM identifiers locally; never infer identity from a node name."""
    identity = {}
    if volume is None:
        return identity
    getter = getattr(volume, "GetAttribute", lambda name: None)
    for field, attributes in {
        "sourcePatientId": ("DICOM.PatientID", "PatientID"),
        "studyInstanceUID": ("DICOM.StudyInstanceUID",),
    }.items():
        for attribute in attributes:
            value = getter(attribute)
            if value and str(value).strip():
                identity[field] = str(value).strip()
                break
    try:
        import slicer
        hierarchy = slicer.vtkMRMLSubjectHierarchyNode.GetSubjectHierarchyNode(slicer.mrmlScene)
        item = hierarchy.GetItemByDataNode(volume)
        while item:
            for field, attribute in (("sourcePatientId", "DICOM.PatientID"), ("studyInstanceUID", "DICOM.StudyInstanceUID")):
                value = hierarchy.GetItemAttribute(item, attribute)
                if value and field not in identity:
                    identity[field] = str(value).strip()
            item = hierarchy.GetItemParent(item)
    except (AttributeError, RuntimeError):
        pass
    try:
        import slicer
        uids = str(getter("DICOM.instanceUIDs") or "").split()
        if uids and slicer.dicomDatabase is not None:
            filename = slicer.dicomDatabase.fileForInstance(uids[0])
            if filename:
                for field, tag in (("sourcePatientId", "0010,0020"), ("studyInstanceUID", "0020,000D")):
                    value = slicer.dicomDatabase.fileValue(filename, tag)
                    if value and field not in identity:
                        identity[field] = str(value).strip()
    except (AttributeError, RuntimeError):
        pass
    return identity


def suggest_patient_id(volume, segmentation=None):
    """Find the original patient ID from metadata or source filenames."""
    candidates = [source_patient_identity(volume).get("sourcePatientId")]
    for node in (volume, segmentation):
        if node is None:
            continue
        getter = getattr(node, "GetAttribute", lambda name: None)
        for attribute in ("DICOM.PatientID", "PatientID", "Gen3DModel.PatientID"):
            candidates.append(getter(attribute))
        storage = node.GetStorageNode() if hasattr(node, "GetStorageNode") else None
        filename = storage.GetFileName() if storage is not None else None
        if filename:
            candidates.append(Path(str(filename)).name)
    try:
        import slicer
        scene_url = slicer.mrmlScene.GetURL()
        if scene_url:
            candidates.append(Path(str(scene_url)).name)
    except (ImportError, AttributeError, RuntimeError):
        pass
    generic = {"ct", "volume", "image", "scan", "2.5mm", "2_5mm", "original"}
    for candidate in candidates:
        if not candidate:
            continue
        value = str(candidate).strip()
        for suffix in (".nii.gz", ".nii", ".nrrd", ".mha", ".mhd", ".dcm", ".mrml"):
            if value.lower().endswith(suffix):
                value = value[:-len(suffix)]
                break
        if value.lower().endswith("_0000"):
            value = value[:-5]
        if value and value.lower() not in generic and re.fullmatch(PATIENT_PATTERN, value):
            return value
    return ""


def suggest_patient_number(root):
    """First unused positive number, reserving even incomplete patient entries."""
    root = Path(root).expanduser()
    used = set()
    for directory in (root / "Scenes",
                      root / "dataset" / "cts",
                      root / "dataset" / "labels"):
        if directory.is_dir():
            for path in directory.iterdir():
                match = re.fullmatch(r"HN_([0-9]+)(?:_0000\.nii\.gz|\.nii\.gz|\.mrb)", path.name)
                if match:
                    used.add(int(match[1]))
    candidate = 1
    while candidate in used:
        candidate += 1
    return candidate


def dataset_paths(root, patient, preserve_numeric=False):
    root = Path(root).expanduser().resolve()
    patient = normalize_patient_id(patient, preserve_numeric=preserve_numeric)
    dataset = root / "dataset"
    return root, dataset, (
        dataset / "cts" / (patient + "_0000.nii.gz"),
        dataset / "labels" / (patient + ".nii.gz"),
        root / "Scenes" / (patient + ".mrb"),
    )


def validate_mapping(metadata):
    labels = metadata.get("labels")
    if not isinstance(labels, dict) or labels.get("background") != 0:
        raise ValueError("dataset.json must define background as class 0.")
    if any(type(v) is not int or v < 0 for v in labels.values()):
        raise ValueError("Only integer class mappings are supported; existing mapping was not changed.")
    if len(set(labels.values())) != len(labels) or sorted(labels.values()) != list(range(len(labels))):
        raise ValueError("Existing class IDs must be unique and consecutive from 0; no IDs were changed.")
    if max(labels.values()) > 65535:
        raise ValueError("Class IDs exceed the supported uint16 range.")
    schemas = (TRAINING_CLASS_ORDER + MANUAL_CLASSES, TRAINING_CLASS_ORDER,
               CAROTID_CLASSES, OESOPHAGUS_CLASSES, SPLIT_AIR_CLASSES,
               COMBINED_AIR_CLASSES, LEGACY_DATASET_CLASSES)
    if not any(set(labels) == {"background", *schema} for schema in schemas):
        raise ValueError("This dataset uses a different class schema. Select a new dataset folder. Existing class IDs were not changed.")
    if metadata.get("channel_names") != {"0": "CT"} or metadata.get("file_ending") != ".nii.gz":
        raise ValueError("Expected single-channel CT with file_ending .nii.gz; existing metadata was not changed.")
    return labels


def verify_pair(image_path, label_path, labels):
    import nibabel as nib
    import numpy as np
    # Keep each gzip stream open: repeated proxy slices must not reopen and
    # decompress the file prefix for every slice.
    image = nib.load(str(image_path), keep_file_open=True)
    label = nib.load(str(label_path), keep_file_open=True)
    if len(image.shape) != 3 or image.shape != label.shape or not np.allclose(image.affine, label.affine, atol=1e-5, rtol=0):
        raise ValueError("CT/label geometry mismatch: " + image_path.name)
    allowed = set(labels.values())
    nonzero = False
    for z in range(image.shape[2]):
        ct_slice = np.asarray(image.dataobj[:, :, z])
        values = np.asarray(label.dataobj[:, :, z])
        if not np.isfinite(ct_slice).all() or not np.isfinite(values).all():
            raise ValueError("Nonfinite CT or labels: " + image_path.name)
        if not np.isin(values, list(allowed)).all():
            raise ValueError("Unknown class IDs in " + label_path.name)
        nonzero |= bool(np.any(values))
    if not nonzero:
        raise ValueError("Empty training labelmap: " + label_path.name)


def _file_stamp(path):
    stat = path.stat()
    return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns,
            "ctime_ns": stat.st_ctime_ns, "inode": stat.st_ino,
            "device": stat.st_dev}


def _pair_stamp(image_path, label_path, labels):
    return {"version": 1, "class_mapping": dict(labels),
            "ct": _file_stamp(image_path), "labelmap": _file_stamp(label_path)}


def inspect_dataset(root, patient, verify_existing=True, force_verify=False, progress=None, preserve_numeric=False):
    patient = normalize_patient_id(patient, preserve_numeric=preserve_numeric)
    root, dataset, paths = dataset_paths(root, patient, preserve_numeric=preserve_numeric)
    legacy_scene = root / "Original_Data"
    legacy_data = root / "nnUNet_Dataset" / "Dataset001_HeadNeck"
    if (legacy_scene.is_dir() and any(legacy_scene.iterdir())) or (legacy_data.is_dir() and any(legacy_data.iterdir())):
        raise ValueError("Existing data uses the previous folder layout. Move Original_Data to Scenes, "
                         "and nnUNet_Dataset/Dataset001_HeadNeck to dataset; rename imagesTr to cts "
                         "and labelsTr to labels. Keep dataset.json unchanged. No files were changed.")
    for directory in (root, root / "Scenes", dataset,
                      dataset / "cts", dataset / "labels"):
        if directory.exists() and not directory.is_dir():
            raise ValueError("Expected a folder: " + str(directory))
        if directory.is_symlink():
            raise ValueError("Linked dataset folders are unsupported: " + str(directory))
    metadata_path = dataset / "dataset.json"
    original = root / "Scenes"
    images, label_files = {}, {}
    for directory, pattern, target in ((dataset / "cts", "(" + PATIENT_PATTERN + r")_0000\.nii\.gz", images),
                                        (dataset / "labels", "(" + PATIENT_PATTERN + r")\.nii\.gz", label_files)):
        if directory.exists():
            for path in directory.iterdir():
                match = re.fullmatch(pattern, path.name)
                if not match or not path.is_file() or path.is_symlink():
                    raise ValueError("Unexpected file or patient subfolder: " + str(path))
                target[match[1]] = path
    if not metadata_path.exists() and (images or label_files or (original.exists() and any(original.iterdir()))):
        raise ValueError("Existing patient data has no dataset.json; cannot safely infer class IDs.")
    if metadata_path.exists():
        if metadata_path.is_symlink():
            raise ValueError("Linked dataset.json is unsupported.")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    else:
        metadata = {"channel_names": {"0": "CT"}, "labels": {"background": 0, **{name: i + 1 for i, name in enumerate(TRAINING_CLASS_ORDER)}},
                    "numTraining": 0, "file_ending": ".nii.gz"}
    labels = validate_mapping(metadata)
    extension_metadata = metadata.get("gen3dmodel", {"schema_version": 1, "patients": {}})
    if not isinstance(extension_metadata, dict) or not isinstance(extension_metadata.get("patients"), dict):
        raise ValueError("Invalid gen3dmodel patient metadata; no files changed.")
    records = extension_metadata["patients"]
    existing_ids = set(images) | set(label_files) | set(records)
    if original.exists():
        existing_ids.update(scene.name[:-4] for scene in original.glob("*.mrb"))
    for case in existing_ids:
        if case.casefold() == patient.casefold() and case != patient:
            raise ValueError("Patient ID matches existing entry %s ignoring case. Use that exact ID to update." % case)
    for case, record in records.items():
        if not isinstance(record, dict) or record.get("patientId") != case:
            raise ValueError("Invalid patient metadata for " + str(case))
    saved_verifications = extension_metadata.get("verifiedPairs", {})
    if not isinstance(saved_verifications, dict):
        saved_verifications = {}
    verified_pairs = {}
    problems = []
    for case in sorted(set(images) | set(label_files)):
        if case not in images or case not in label_files:
            problems.append(case + ": missing CT or labelmap")
        elif case != patient and verify_existing:
            try:
                stamp = _pair_stamp(images[case], label_files[case], labels)
                if force_verify or saved_verifications.get(case) != stamp:
                    if progress:
                        progress("Validating existing patient: " + case)
                    verify_pair(images[case], label_files[case], labels)
                    if _pair_stamp(images[case], label_files[case], labels) != stamp:
                        raise ValueError("Files changed during validation; retry export.")
                verified_pairs[case] = stamp
            except Exception as error:
                problems.append(case + ": " + str(error))
        if not (original / (case + ".mrb")).is_file():
            problems.append(case + ": missing Scenes scene")
    if original.exists():
        for scene in original.glob("*.mrb"):
            case = scene.name[:-4]
            if case not in images or case not in label_files:
                problems.append(case + ": scene has no complete CT/label pair")
    # An explicit update can repair only the selected patient's incomplete entry.
    other_problems = [problem for problem in problems if not problem.startswith(patient + ":")]
    if other_problems:
        raise ValueError("Dataset validation failed; no files changed:\n" + "\n".join(other_problems))
    return {"root": root, "dataset": dataset, "paths": paths, "metadata": metadata,
            "patients": set(images) & set(label_files), "exists": any(p.exists() for p in paths) or patient in records,
            "patient_records": records, "verified_pairs": verified_pairs,
            "warnings": problems}


def commit_dataset_files(staged, destinations):
    """Roll back this patient's files and metadata if a replacement fails."""
    backups, installed = [], []
    try:
        for index, (source, destination) in enumerate(zip(staged, destinations)):
            destination.parent.mkdir(parents=True, exist_ok=True)
            backup = source.parent / ("backup_%d" % index)
            if destination.exists():
                if destination.is_symlink() or not destination.is_file():
                    raise ValueError("Unsafe export destination: " + str(destination))
                os.replace(destination, backup)
                backups.append((destination, backup))
            os.replace(source, destination)
            installed.append(destination)
    except BaseException:
        for path in reversed(installed):
            path.unlink()
        for destination, backup in reversed(backups):
            os.replace(backup, destination)
        raise
    for destination, backup in backups:
        backup.unlink()


def export_dataset(root, patient, volume, segmentation, update=False, progress=lambda message: None, preserve_numeric=False):
    import nibabel as nib
    import numpy as np
    import slicer
    started = phase_started = time.monotonic()
    phase = None
    timings = {}
    notify = progress
    def progress(message):
        nonlocal phase, phase_started
        now = time.monotonic()
        if phase is not None:
            timings[phase] = timings.get(phase, 0.0) + now - phase_started
            print("Gen3DModel dataset export: %s took %.3f s" % (phase, now - phase_started), flush=True)
        phase, phase_started = message, now
        notify(message)
    patient = normalize_patient_id(patient, preserve_numeric=preserve_numeric)
    root, dataset, paths = dataset_paths(root, patient, preserve_numeric=preserve_numeric)
    root.mkdir(parents=True, exist_ok=True)
    lock = root / ".dataset-export.lock"
    try:
        descriptor = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise ValueError("Another export is active (or an interrupted export left .dataset-export.lock).")
    os.close(descriptor)
    staging = None
    try:
        progress("Validating existing dataset…")
        state = inspect_dataset(root, patient, progress=progress, preserve_numeric=preserve_numeric)
        if state["exists"] and not update:
            raise ValueError("Patient already exists. Choose Update existing patient and confirm replacement.")
        if update and not state["exists"]:
            raise ValueError("Patient does not exist. Choose Create new patient.")
        source_identity = source_patient_identity(volume)
        source_id = source_identity.get("sourcePatientId")
        for case, record in state["patient_records"].items():
            if source_id and record.get("sourcePatientId") == source_id and case != patient:
                raise ValueError("This DICOM PatientID was already exported as %s. Use that patient ID and Update existing patient." % case)
        existing_record = state["patient_records"].get(patient, {})
        if (update and source_id and existing_record.get("sourcePatientId")
                and source_id != existing_record["sourcePatientId"]):
            raise ValueError("Selected CT has a different DICOM PatientID from this existing entry. No files were changed.")
        # Initialize the exact folder structure before writing any patient files.
        for directory in (root / "Scenes", dataset / "cts", dataset / "labels"):
            directory.mkdir(parents=True, exist_ok=True)
        if volume is None or volume.GetImageData() is None or segmentation is None:
            raise ValueError("Select a CT and segmentation before exporting.")
        if volume.GetParentTransformNode() or segmentation.GetParentTransformNode():
            raise ValueError("Harden CT and segmentation transforms before exporting.")
        associated = segmentation.GetAttribute("SolidBody.InputVolumeID")
        if associated and associated != volume.GetID():
            raise ValueError("The segmentation belongs to a different CT. Select its reference CT.")
        labels = state["metadata"]["labels"]
        seg = segmentation.GetSegmentation()
        display = segmentation.GetDisplayNode()
        if display is None:
            raise ValueError("Segmentation has no display settings; cannot determine visible segments.")
        names = [seg.GetNthSegment(i).GetName() for i in range(seg.GetNumberOfSegments())]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate segment names; class mapping would be ambiguous.")
        # Support and optional RTSTRUCT GTV remain auxiliary scene segments,
        # not HAN3D training classes.
        if (set(names) & set(NECK_CLASSES)) - set(labels):
            raise ValueError("This dataset predates ThyroidCartilage and Hyoid. Select a new dataset folder to preserve the existing class IDs.")
        # A legacy scene still stores trachea voxels under Air. Never mix
        # both meanings of class 1 in one training dataset.
        if "Oesophagus" in names and "Trachea" not in names:
            raise ValueError("Run Air + Trachea before exporting Oesophagus to keep dataset class IDs 24 and 25 distinct.")
        carotids = set(names).intersection(INTERNAL_CAROTIDS)
        if carotids and len(carotids) != 2:
            raise ValueError("Both internal carotid classes are required. Check the left and right segment names.")
        if carotids and "Oesophagus" not in names:
            raise ValueError("Run Tissues to include Oesophagus before exporting the 27-class dataset.")
        if "Brainstem" in names and not carotids:
            raise ValueError("Run Tissues with both internal carotids before exporting Brainstem as class 28.")
        new_dataset = not (dataset / "dataset.json").exists()
        if new_dataset:
            for name in ("Brainstem", *INTERNAL_CAROTIDS, "Oesophagus", "Trachea"):
                if name not in names:
                    labels.pop(name, None)
        if ("Oesophagus" in names) != ("Oesophagus" in labels):
            raise ValueError("This scene and dataset use different Oesophagus mappings. Select a new dataset folder.")
        if ("Trachea" in names) != ("Trachea" in labels):
            raise ValueError("Combined Air and split Air/Trachea cannot share a dataset. Select a new dataset folder.")
        if carotids != set(labels).intersection(INTERNAL_CAROTIDS):
            raise ValueError("This scene and dataset use different internal carotid mappings. Select a new dataset folder.")
        # Manual datasets reserve ID 28 even on sites without the Brainstem license.
        if ("Brainstem" in names) != ("Brainstem" in labels) and not set(MANUAL_CLASSES).issubset(labels):
            raise ValueError("This scene and dataset use different Brainstem mappings. Select a new dataset folder.")
        unknown = set(names) - set(labels) - set(MANUAL_CLASSES) - {"Support", "GTV"}
        missing = set(LEGACY_DATASET_CLASSES) - set(names)
        if unknown or missing or "background" in names:
            raise ValueError("Segment mapping mismatch. Missing: %s; unknown: %s" % (sorted(missing), sorted(unknown)))
        staging = Path(tempfile.mkdtemp(prefix=".dataset-export-", dir=str(root)))
        staged = [staging / path.name for path in paths]
        progress("Exporting reference CT…")
        if not slicer.util.saveNode(volume, str(staged[0])):
            raise RuntimeError("CT export failed.")
        ct = nib.load(str(staged[0]))
        shape = tuple(reversed(ct.shape))
        result = np.zeros(shape, dtype=np.uint16)
        included = []
        # Read each mask only once. Empty placeholders keep the previous dataset schema.
        candidates = dict(labels)
        for value, name in enumerate(MANUAL_CLASSES, start=len(TRAINING_CLASS_ORDER) + 1):
            candidates.setdefault(name, value)
        for name, value in candidates.items():
            segment_id = seg.GetSegmentIdBySegmentName(name)
            if not value or not segment_id:
                continue
            if name in ("Support", "GTV") or not display.GetSegmentVisibility(segment_id):
                continue
            progress("Exporting class: " + name)
            mask = slicer.util.arrayFromSegmentBinaryLabelmap(segmentation, segment_id, volume).astype(bool)
            if mask.shape != shape:
                raise ValueError("Segment geometry mismatch: " + name)
            if name in MANUAL_CLASSES:
                if not np.any(mask):
                    continue
                if name not in labels:
                    if not new_dataset:
                        raise ValueError("This dataset predates manual labels. Select a new dataset folder.")
                    if not carotids:
                        raise ValueError("Run Tissues with both internal carotids before exporting manual labels.")
                    labels.setdefault("Brainstem", len(TRAINING_CLASS_ORDER))
                    labels.update({key: candidates[key] for key in MANUAL_CLASSES})
            if np.any(mask & (result != 0)):
                raise ValueError("Segments overlap at " + name + ". Run final voxel ownership validation first.")
            result[mask] = value
            included.append(name)
        label_image = nib.Nifti1Image(result.transpose(2, 1, 0), ct.affine)
        label_image.header.set_xyzt_units(*ct.header.get_xyzt_units())
        progress("Writing compressed training labels…")
        nib.save(label_image, str(staged[1]))
        del result
        progress("Saving original scene bundle…")
        if not slicer.util.saveScene(str(staged[2])):
            raise RuntimeError("Scene bundle export failed.")
        progress("Verifying scene archive…")
        with zipfile.ZipFile(staged[2]) as archive:
            if archive.testzip() is not None or not any(name.endswith(".mrml") for name in archive.namelist()):
                raise ValueError("Scene bundle verification failed.")
        progress("Verifying CT, labels and class IDs…")
        verify_pair(staged[0], staged[1], labels)
        metadata = state["metadata"]
        metadata["numTraining"] = len(state["patients"] | {patient})
        tracking = metadata.setdefault("gen3dmodel", {"schema_version": 1, "patients": {}})
        tracking["verifiedPairs"] = dict(state["verified_pairs"])
        tracking["verifiedPairs"][patient] = _pair_stamp(staged[0], staged[1], labels)
        timestamp = datetime.now(timezone.utc).isoformat()
        tracking["patients"][patient] = {
            **existing_record, **source_identity,
            "patientId": patient,
            "createdAt": existing_record.get("createdAt", timestamp),
            "updatedAt": timestamp,
            "files": {"ct": paths[0].relative_to(root).as_posix(),
                      "labels": paths[1].relative_to(root).as_posix(),
                      "scene": paths[2].relative_to(root).as_posix()},
            "includedSegments": included,
        }
        metadata_file = staging / "dataset.json"
        metadata_file.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        progress("Committing verified patient files…")
        commit_dataset_files(staged + [metadata_file], list(paths) + [dataset / "dataset.json"])
        progress("Export completed")
        elapsed = time.monotonic() - started
        print("Gen3DModel dataset export total: %.3f s" % elapsed, flush=True)
        return {"elapsed_seconds": elapsed, "timings_seconds": timings,
                "patient": patient, "files": [str(p) for p in paths], "numTraining": metadata["numTraining"],
                "action": "Updated" if update else "Created", "dataset_json": str(dataset / "dataset.json"),
                "included_segments": included, "excluded_segments": sorted(set(names) - set(included))}
    finally:
        if staging is not None:
            if list(staging.glob("backup_*")):
                # Recovery files must survive if rollback itself was interrupted.
                print("Dataset recovery backups retained at " + str(staging))
            else:
                shutil.rmtree(staging)
        lock.unlink()
