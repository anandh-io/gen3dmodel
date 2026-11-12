"""Run with Slicer --no-main-window --python-script tests/slicer_ui_smoke.py."""
import json
from pathlib import Path
import sys
import traceback
import slicer
import qt

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
try:
    from api.configuration import metadata, backend_defaults
    namespace = {"METADATA": metadata()}
    exec(compile((root / "api/ui.py").read_text(encoding="utf-8"), "<server UI>", "exec"), namespace)
    class Host:
        def request(self, path, payload, done):
            self.last_request = (path, payload, done)
    host = Host()
    panel = namespace["create_panel"](host)
    assert panel.values() == backend_defaults()
    panel.fields["HU_MIN"].text = "0"
    panel.fields["AIR_MIN_ISLAND_VOXELS"].text = "0"
    assert panel.values()["HU_MIN"] == 0
    assert panel.values()["AIR_MIN_ISLAND_VOXELS"] == 0
    assert panel.values()["BONE_POSTERIOR_CUT_RAS_Y_MM"] is None
    panel.reset()
    assert panel.values() == backend_defaults()
    panel.operation.currentIndex = 1
    assert panel.groups["Advanced settings"].isHidden()
    assert panel.fields["speed"].isHidden()
    panel.operation.currentIndex = 0
    assert not panel.fields["speed"].isHidden()
    panel.fields["outer_body"].currentIndex = 2
    assert not panel.fields["HU_MIN"].enabled
    panel.fields["outer_body"].currentIndex = 1
    assert panel.values()["outer_body"] == 2
    assert panel.fields["HU_MIN"].enabled
    assert panel.fields["HOLLOW_THICKNESS_MM"].enabled
    assert not panel.fields["CLOSING_MM"].enabled
    panel.reset()
    assert panel.fields["HU_MIN"].enabled
    import importlib.util
    module_file = root / "extension/Gen3DModel/Gen3DModel.py"
    spec = importlib.util.spec_from_file_location("Gen3DModel", module_file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    parent = slicer.qMRMLWidget()
    parent.setLayout(qt.QVBoxLayout())
    widget = module.Gen3DModelWidget(parent)
    widget.setup()
    code = "import json\nMETADATA = json.loads(" + repr(json.dumps(metadata())) + ")\n" + (root / "api/ui.py").read_text(encoding="utf-8")
    widget.install_ui(code)
    assert widget.panel.values() == backend_defaults()
    assert not hasattr(widget, "connection")
    assert not hasattr(widget, "reloadCollapsibleButton")
    assert widget.loadButton.isHidden() and widget.show3DButton.isHidden()
    assert widget.runButton.text == "Apply"
    assert widget.runButton == widget.panel.run
    assert widget.runButton.enabled
    assert not hasattr(widget.panel, "authKey")
    assert "Input and operation" in widget.panel.groups
    assert "Operation" not in widget.panel.groups
    assert not widget.show3DButton.enabled
    result = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode")
    result.CreateDefaultDisplayNodes()
    result.GetSegmentation().AddEmptySegment("Bone", "Bone")
    widget.panel.update_3d_controls()
    assert widget.show3DButton.enabled and widget.panel.opacity.enabled
    hierarchy = slicer.vtkMRMLSubjectHierarchyNode.GetSubjectHierarchyNode(slicer.mrmlScene)
    assert hierarchy.GetItemByDataNode(result)
    assert widget.panel.dataTree.contextMenuEnabled
    assert not widget.panel.dataTree.isHidden()
    assert widget.panel.saveData.text == "Save / export data…"
    widget.panel.opacity.value = 0.42
    assert abs(result.GetDisplayNode().GetOpacity3D() - 0.42) < 1e-6
    result.GetDisplayNode().SetOpacity3D(0.30)
    widget.panel.refresh_3d_controls()
    assert abs(widget.panel.opacity.value - 0.30) < 1e-6
    result.SetAttribute("SolidBody.PipelineVersion", "smoke-test")
    result.GetSegmentation().SetConversionParameter("Smoothing factor", "0.0")
    widget.panel.update_3d_controls()
    assert not widget.panel.restoreSurface.isHidden()
    widget.panel.restore_surface()
    assert float(result.GetSegmentation().GetConversionParameter("Smoothing factor")) == 0.5
    assert widget.panel.restoreSurface.isHidden()
    slicer.mrmlScene.RemoveNode(result)
    widget.panel.update_3d_controls()
    assert not widget.show3DButton.enabled
    assert widget.panel.opacity.isHidden() and widget.panel.opacityLabel.isHidden()
    assert not widget.panel.dataTree.isHidden()
    # Exercise the actual pipeline popup close path before the first stage.
    from solidbody_pipeline import pipeline
    from solidbody_pipeline.progress import PipelineCancelled
    from unittest.mock import patch
    import numpy as np
    volume = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "CancellationSmokeCT")
    closed = []
    def close_pipeline_popup():
        for window in slicer.app.topLevelWidgets():
            if isinstance(window, qt.QProgressDialog) and window.windowTitle == "Gen3DModel":
                window.close()
                closed.append(window)
    qt.QTimer.singleShot(0, close_pipeline_popup)
    with patch.object(pipeline, "get_pipeline_ct", return_value=volume), patch.object(
            pipeline, "validate_original_ct", return_value=np.zeros((2, 2, 2))), patch.object(
            slicer.util, "infoDisplay", side_effect=AssertionError("Completion popup after cancellation")):
        try:
            pipeline.run_pipeline()
            raise AssertionError("Closing the progress popup did not stop the pipeline")
        except PipelineCancelled:
            pass
    assert closed and not closed[0].visible
    widget.pending = lambda value: (_ for _ in ()).throw(PipelineCancelled("cancelled"))
    widget.results.put((True, None))
    widget.poll()
    assert widget.status.text == "Processing cancelled."
    assert widget.panel.enabled and widget.runButton.enabled
    slicer.mrmlScene.RemoveNode(volume)
    parent.resize(440, 850)
    parent.show()
    slicer.app.processEvents()
    parent.grab().save(str(root / "slicer-ui-preview.png"))
    widget.cleanup()
    parent.hide()
    panel.deleteLater()
    print("SLICER_UI_SMOKE_PASSED", flush=True)
    qt.QTimer.singleShot(0, lambda: slicer.app.exit(0))
except Exception:
    traceback.print_exc()
    slicer.app.exit(1)
