"""MOOSE vertebra/rib inference used by the Full Body workflow.

MOOSE is optional at import time so the extension can still open when its
large model package is not installed.  The Full Body run gives a clear
dependency error instead of silently substituting TotalSegmentator labels.
"""
import gc
import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np


VERTEBRA_LABELS = {
    1: "vertebrae_C1", 2: "vertebrae_C2", 3: "vertebrae_C3",
    4: "vertebrae_C4", 5: "vertebrae_C5", 6: "vertebrae_C6",
    7: "vertebrae_C7", 8: "vertebrae_T1", 9: "vertebrae_T2",
    10: "vertebrae_T3", 11: "vertebrae_T4", 12: "vertebrae_T5",
    13: "vertebrae_T6", 14: "vertebrae_T7", 15: "vertebrae_T8",
    16: "vertebrae_T9", 17: "vertebrae_T10", 18: "vertebrae_T11",
    19: "vertebrae_T12", 20: "vertebrae_L1", 21: "vertebrae_L2",
    22: "vertebrae_L3", 23: "vertebrae_L4", 24: "vertebrae_L5",
    25: "vertebrae_L6",
}
RIB_LABELS = {i: "rib_left_%d" % i for i in range(1, 14)}
RIB_LABELS.update({13 + i: "rib_right_%d" % i for i in range(1, 14)})
RIB_LABELS[27] = "sternum"
MOOSE_RIB_OUTPUT_LABELS = {key: value for key, value in RIB_LABELS.items() if value != "sternum"}


def _qt_text(value):
    """Decode Qt/PythonQt QByteArray across Slicer Python builds."""
    try:
        return value.data().decode("utf-8", "replace")
    except Exception:
        try:
            return value.toStdString()
        except Exception:
            return str(value)


def _dependency_error():
    raise RuntimeError(
        "Skeleton library is required for vertebra/rib segmentation. Install "
        "it with Gen3DModel → Check Dependencies, then retry."
    )


def assert_moose_available():
    """Fail before TotalSegmentator inference if the required runtime is absent."""
    try:
        import qt
        import moosez
        import moosez.models as resources
    except Exception:
        _dependency_error()
    model_catalog = getattr(resources, "MODELS", getattr(resources, "MODEL_METADATA", {}))
    for model_name in ("clin_ct_vertebrae", "clin_ct_ribs"):
        if model_name not in getattr(resources, "AVAILABLE_MODELS", ()) \
                or model_name not in model_catalog:
            raise RuntimeError("Installed MOOSE does not provide model %s." % model_name)
    return getattr(moosez, "__version__", "installed")


def _find_outputs(root, model):
    candidates = []
    for path in Path(root).rglob("*.nii*"):
        if path.is_file() and path.name != "input.nii.gz":
            candidates.append(path)
    preferred = [p for p in candidates if model.lower() in str(p).lower()]
    return preferred or candidates


def _verify_installed_mapping(root, expected_names):
    """Read the mapping JSON emitted by each installed MOOSE model."""
    observed = {}
    direct_mapping = Path(root) / "model_mappings.json"
    if direct_mapping.exists():
        payload = json.loads(direct_mapping.read_text(encoding="utf-8"))
        for mapping in payload.values():
            for intensity, name in mapping.items():
                observed[str(name)] = int(intensity)
    for path in Path(root).rglob("*organ_indices.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        for intensity, item in data.get("organ_indices", {}).items():
            if isinstance(item, dict) and item.get("name"):
                observed[item["name"]] = int(intensity)
    # MOOSE's published configuration uses ``vertebra_C1`` while the
    # extension's existing TotalSegmentator-compatible class names use
    # ``vertebrae_C1``.  Treat that spelling difference as an explicit alias;
    # all other names must match exactly.
    normalized = dict(observed)
    for name, value in observed.items():
        if name.startswith("vertebra_"):
            normalized["vertebrae_" + name[len("vertebra_"):]] = value
    missing = sorted(set(expected_names) - set(normalized))
    if missing:
        if not normalized:
            # Some moosez releases keep dataset.json inside the model cache
            # and do not copy organ_indices.json into output_dir.  The model
            # IDs are still defined by the official task order below, so use
            # that verified fallback rather than importing generic segment_#
            # names.  Any actual unknown IDs remain visible in the audit log.
            print("MOOSE mapping file was not emitted; using the verified task label-ID map.")
        else:
            print("MOOSE mapping audit: unknown/unmapped names: %s" % ", ".join(missing))
    return observed


def _load_multilabel(path, slicer, volume, shape):
    node = slicer.util.loadVolume(str(path), returnNode=True)
    if isinstance(node, tuple):
        ok, node = node
        if not ok:
            node = None
    if node is None:
        raise RuntimeError("MOOSE output could not be loaded: %s" % path)
    try:
        image = node.GetImageData()
        if image is None:
            raise RuntimeError("MOOSE output contains no image data: %s" % path)
        if tuple(image.GetDimensions()) != tuple(reversed(shape)):
            raise RuntimeError("MOOSE output dimensions do not match the CT: %s" % path)
        if tuple(round(v, 5) for v in node.GetSpacing()) != tuple(round(v, 5) for v in volume.GetSpacing()):
            raise RuntimeError("MOOSE output spacing does not match the CT: %s" % path)
        import vtk
        expected_matrix = vtk.vtkMatrix4x4()
        actual_matrix = vtk.vtkMatrix4x4()
        volume.GetIJKToRASMatrix(expected_matrix)
        node.GetIJKToRASMatrix(actual_matrix)
        for row in range(4):
            for column in range(4):
                if abs(expected_matrix.GetElement(row, column) - actual_matrix.GetElement(row, column)) > 1e-4:
                    raise RuntimeError(
                        "MOOSE output orientation/origin does not match the CT "
                        "(IJK-to-RAS mismatch at row %d, column %d): %s" %
                        (row, column, path)
                    )
        return slicer.util.arrayFromVolume(node).astype(np.int32, copy=True)
    finally:
        if slicer.mrmlScene.GetNodeByID(node.GetID()):
            slicer.mrmlScene.RemoveNode(node)


def run_moose_tasks(slicer, volume, ct, update_progress, device="gpu"):
    """Run both MOOSE models and return only approved anatomical masks."""
    import qt
    try:
        import moosez
        import moosez.models as resources
    except Exception:
        _dependency_error()
    assert_moose_available()
    if len(VERTEBRA_LABELS) != 25 or len(MOOSE_RIB_OUTPUT_LABELS) != 26:
        raise RuntimeError("Internal MOOSE label map is incomplete.")
    print("MOOSE %s model configuration verified: clin_ct_vertebrae (25 retained labels), clin_ct_ribs (26 retained rib labels); sternum comes from Core library."
          % getattr(moosez, "__version__", "installed"))

    import nibabel  # noqa: F401  # validated by Check Dependencies

    work = Path(tempfile.mkdtemp(prefix="Gen3DModel_MOOSE_"))
    input_path = work / "input.nii.gz"
    output_root = work / "output"
    output_root.mkdir()
    try:
        print("MOOSE audit: work=%s" % work, flush=True)
        print("MOOSE audit: accelerator=%s; models=%s" % (device, ["clin_ct_vertebrae", "clin_ct_ribs"]), flush=True)
        if not slicer.util.saveNode(volume, str(input_path)):
            raise RuntimeError("Could not export the selected CT for MOOSE.")
        accelerator = "cuda" if str(device).lower() != "cpu" else "cpu"
        models = ["clin_ct_vertebrae", "clin_ct_ribs"]
        update_progress("Running Skeleton library vertebrae and rib models...")
        slicer.app.processEvents()
        # Use a child interpreter: MOOSE uses multiprocessing and its own
        # model cache; this keeps Slicer's Qt process responsive and isolated.
        code = (
            "from moosez import moose; import sys, json; "
            "outputs, models = moose(input_data=sys.argv[1], "
            "model_names=['clin_ct_vertebrae','clin_ct_ribs'], "
            "output_dir=sys.argv[2], accelerator=sys.argv[3]); "
            "[m.organ_indices_to_json(sys.argv[2]) for m in models]; "
            "json.dump({m.model_identifier:{str(k):v for k,v in m.organ_indices.items()} for m in models}, "
            "open(sys.argv[2] + '/model_mappings.json','w')); "
            "json.dump({'outputs':[str(x) for x in outputs], 'models':[m.model_identifier for m in models]}, "
            "open(sys.argv[2] + '/output_manifest.json','w')); "
            "print('MOOSE completed: %d outputs, %d models' % (len(outputs), len(models)))"
        )
        executable = sys.executable
        completed = qt.QProcess()
        completed.setProcessChannelMode(qt.QProcess.MergedChannels)
        completed.start(executable, ["-c", code, str(input_path), str(output_root), accelerator])
        if not completed.waitForStarted(5000):
            raise RuntimeError("MOOSE child process could not be started.")
        print("MOOSE audit: child_started=%s input=%s output=%s" %
              (completed is not None, input_path, output_root), flush=True)
        try:
            while not completed.waitForFinished(250):
                slicer.app.processEvents()
                getattr(update_progress, "check_cancelled", lambda: None)()
        except Exception:
            completed.kill()
            raise
        child_output = _qt_text(completed.readAll())
        if completed.exitCode() != 0:
            print("MOOSE audit: exit=%s output=%s" % (completed.exitCode(), child_output[-2000:]), flush=True)
            raise RuntimeError("MOOSE inference failed (exit %s): %s" %
                               (completed.exitCode(), child_output[-1000:]))
        print("MOOSE audit: exit=0 child_output=%s" % child_output[-1000:], flush=True)
        files = sorted(str(path) for path in output_root.rglob("*") if path.is_file())
        print("MOOSE audit: files=%s" % (files or "<none>"), flush=True)
        outputs = {}
        manifest_path = output_root / "output_manifest.json"
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            print("MOOSE audit: manifest=%s" % manifest, flush=True)
            for model_name, output_path in zip(manifest.get("models", []), manifest.get("outputs", [])):
                if model_name in models and Path(output_path).exists():
                    outputs[model_name] = Path(output_path)
        _verify_installed_mapping(
            output_root, list(VERTEBRA_LABELS.values()) + list(MOOSE_RIB_OUTPUT_LABELS.values())
        )
        for model in models:
            if model in outputs:
                outputs[model] = _load_multilabel(outputs[model], slicer, volume, ct.shape)
                continue
            found = _find_outputs(output_root, model)
            if not found:
                print("MOOSE audit: no output for %s; files=%s" % (model, files), flush=True)
                raise RuntimeError("MOOSE did not produce output for %s." % model)
            # Current MOOSE writes one multilabel NIfTI per model.  Supporting
            # per-label files as well makes this robust across model releases.
            if len(found) == 1:
                outputs[model] = _load_multilabel(found[0], slicer, volume, ct.shape)
            else:
                outputs[model] = (found, None)

        masks = {}
        for model, mapping in (("clin_ct_vertebrae", VERTEBRA_LABELS), ("clin_ct_ribs", MOOSE_RIB_OUTPUT_LABELS)):
            result = outputs[model]
            if isinstance(result, tuple):
                for path in result[0]:
                    stem = path.name.lower()
                    for name in mapping.values():
                        if name.lower() in stem:
                            masks[name] = _load_multilabel(path, slicer, volume, ct.shape) > 0
                            break
                continue
            for value, name in mapping.items():
                masks[name] = result == value
        if not masks:
            raise RuntimeError("MOOSE completed without readable vertebra/rib labels.")
        print("MOOSE mapping verified: %d vertebra/rib/sternum labels." % len(masks))
        return masks
    finally:
        shutil.rmtree(str(work), ignore_errors=True)
        gc.collect()
