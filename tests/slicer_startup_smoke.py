"""Immediate progress, duplicate Apply guard, error cleanup, real preflight."""
from pathlib import Path
import sys
import traceback
from unittest.mock import patch
import slicer
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    slicer.util.mainWindow().hide()
    from api.configuration import metadata
    from solidbody_pipeline import pipeline as p
    values = np.full((24, 40, 40), -1000, dtype=np.int16)
    values[4:20, 6:34, 6:34] = 1000
    ct = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "StartupSmokeCT")
    slicer.util.updateVolumeFromArray(ct, values)
    ct.SetSpacing(1.1, 1.1, 2.5)
    ns = {"METADATA": metadata()}
    exec(compile((Path(__file__).resolve().parents[1] / "api/ui.py").read_text(encoding="utf-8"), "<ui>", "exec"), ns)
    def active_progress():
        return [w for w in slicer.app.topLevelWidgets() if w.objectName == "Gen3DModelProcessingProgress" and w.isVisible()]
    class Host:
        pending = None
        calls = 0
        def request(self, path, payload, done):
            assert active_progress(), "No progress before request"
            self.calls += 1
            self.done = done
        def run_artifact(self, response):
            assert active_progress(), "No progress before code execution"
            p.run_pipeline(2)
    host = Host()
    panel = ns["create_panel"](host)
    panel.input.setCurrentNode(ct)
    panel.fields["outer_body"].currentIndex = 1
    panel.fields["POSTERIOR_CUT_DEPTH_MM"].text = "0"
    panel.fields["tasks"].set_tasks(["body"])
    panel.run_selected()
    panel.run_selected()
    assert host.calls == 1
    original_validate = p.validate_original_ct
    def validate(*args):
        assert active_progress(), "Progress was not visible before voxel validation"
        return original_validate(*args)
    with patch.object(p, "confirm_continue_stop", return_value=True), patch.object(p, "get_pipeline_ct", return_value=ct), patch.object(p, "POSTERIOR_CUT_DEPTH_MM", 0), patch.object(p, "HU_MIN", -500), patch.object(p, "tasks", ["body"]), patch.object(p, "validate_original_ct", side_effect=validate), patch.object(slicer.util, "infoDisplay"):
        host.done({"effective_configuration": panel.requested})
    assert not panel._processing and panel.enabled
    assert not active_progress()
    assert not slicer.app.property("Gen3DModelProcessing")
    with patch.object(slicer.util, "errorDisplay"):
        panel.run_selected()
        panel.report_error(RuntimeError("Synthetic network failure"))
    assert not active_progress() and not panel._processing
    try:
        p.run_pipeline(outer_body=99)
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid mode accepted")
    assert not active_progress()
    assert not slicer.app.property("Gen3DModelProcessing")
    panel.opacityTimer.stop()
    panel.deleteLater()
    slicer.app.processEvents()
    print("STARTUP_PROGRESS_DUPLICATE_GUARD_AND_ERROR_CLEANUP_PASSED", flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
