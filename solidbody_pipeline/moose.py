"""MOOSE vertebra/rib inference used by the Full Body workflow.

MOOSE is optional at import time so the extension can still open when its
large model package is not installed.  The Full Body run gives a clear
dependency error instead of silently substituting TotalSegmentator labels.
"""
import gc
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


def _dependency_error():
    raise RuntimeError(
        "MOOSE is required for vertebra/rib segmentation. Install the "
        "'moosez' package with Gen3DModel → Check Dependencies, then retry."
    )


def assert_moose_available():
    """Fail before TotalSegmentator inference if the required runtime is absent."""
    try:
        import moosez
        from moosez import resources
    except Exception:
        _dependency_error()
    for model_name in ("clin_ct_vertebrae", "clin_ct_ribs"):
        if model_name not in getattr(resources, "AVAILABLE_MODELS", ()) \
                or model_name not in getattr(resources, "MODELS", {}):
            raise RuntimeError("Installed MOOSE does not provide model %s." % model_name)
    return getattr(moosez, "__version__", "installed")


def _find_outputs(root, model):
    candidates = []
    for path in Path(root).rglob("*.nii*"):
        if path.is_file() and path.name != "input.nii.gz":
            candidates.append(path)
    preferred = [p for p in candidates if model.lower() in str(p).lower()]
    return preferred or candidates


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
        return slicer.util.arrayFromVolume(node).astype(np.int32, copy=True)
    finally:
        if slicer.mrmlScene.GetNodeByID(node.GetID()):
            slicer.mrmlScene.RemoveNode(node)


def run_moose_tasks(slicer, volume, ct, update_progress, device="gpu"):
    """Run both MOOSE models and return only approved anatomical masks."""
    try:
        import moosez
        from moosez import resources
    except Exception:
        _dependency_error()
    assert_moose_available()
    if len(VERTEBRA_LABELS) != 25 or len(RIB_LABELS) != 27:
        raise RuntimeError("Internal MOOSE label map is incomplete.")
    print("MOOSE %s model configuration verified: clin_ct_vertebrae (25 retained labels), clin_ct_ribs (27 labels)."
          % getattr(moosez, "__version__", "installed"))

    import nibabel  # noqa: F401  # validated by Check Dependencies

    work = Path(tempfile.mkdtemp(prefix="Gen3DModel_MOOSE_"))
    input_path = work / "input.nii.gz"
    output_root = work / "output"
    output_root.mkdir()
    try:
        if not slicer.util.saveNode(volume, str(input_path)):
            raise RuntimeError("Could not export the selected CT for MOOSE.")
        accelerator = "cuda" if str(device).lower() != "cpu" else "cpu"
        models = ["clin_ct_vertebrae", "clin_ct_ribs"]
        update_progress("Running MOOSE vertebrae and rib models...")
        slicer.app.processEvents()
        # Use a child interpreter: MOOSE uses multiprocessing and its own
        # model cache; this keeps Slicer's Qt process responsive and isolated.
        code = (
            "from moosez import moose; import sys; "
            "moose(sys.argv[1], ['clin_ct_vertebrae','clin_ct_ribs'], sys.argv[2], sys.argv[3])"
        )
        executable = sys.executable
        completed = slicer.util.launchConsoleProcess(
            [executable, "-c", code, str(input_path), str(output_root), accelerator]
        )
        if completed is not None and hasattr(completed, "waitForFinished"):
            try:
                while not completed.waitForFinished(250):
                    slicer.app.processEvents()
                    getattr(update_progress, "check_cancelled", lambda: None)()
            except Exception:
                if hasattr(completed, "kill"):
                    completed.kill()
                raise
            if hasattr(completed, "exitCode") and completed.exitCode() != 0:
                error_text = bytes(completed.readAllStandardError()).decode("utf-8", "replace")
                raise RuntimeError("MOOSE inference failed: %s" % error_text[-1000:])
        outputs = {}
        for model in models:
            found = _find_outputs(output_root, model)
            if not found:
                raise RuntimeError("MOOSE did not produce output for %s." % model)
            # Current MOOSE writes one multilabel NIfTI per model.  Supporting
            # per-label files as well makes this robust across model releases.
            if len(found) == 1:
                outputs[model] = _load_multilabel(found[0], slicer, volume, ct.shape)
            else:
                outputs[model] = (found, None)

        masks = {}
        for model, mapping in (("clin_ct_vertebrae", VERTEBRA_LABELS), ("clin_ct_ribs", RIB_LABELS)):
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
