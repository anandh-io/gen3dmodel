"""Integration check with actual Slicer CT, segmentation and MRB serialization."""
from pathlib import Path
import sys
import tempfile
import traceback
import slicer
import numpy as np
import nibabel as nib
import qt
import ast
import json

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
try:
    from api.dataset_export import DATASET_CLASSES, TRAINING_CLASS_ORDER, export_dataset, dataset_paths
    from api.configuration import metadata
    # Exercise the actual /ui response builder without needing FastAPI in Slicer.
    source = ast.parse((root / "api/index.py").read_text(encoding="utf-8"))
    ui_builder = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == "get_ui_code")
    ui_builder.decorator_list = []
    builder_namespace = {"__file__": str(root / "api/index.py"), "Path": Path, "metadata": metadata,
                         "json": json, "PlainTextResponse": lambda content, **kwargs: content}
    exec(compile(ast.Module(body=[ui_builder], type_ignores=[]), "<API builder>", "exec"), builder_namespace)
    ui_namespace = {}
    exec(compile(builder_namespace["get_ui_code"](), "<delivered UI>", "exec"), ui_namespace)
    assert callable(ui_namespace["DATASET_EXPORT"])
    class Host:
        pending = None
        def popup_icon(self):
            return qt.QIcon(str(root / "extension/Gen3DModel/Resources/Icons/Gen3DModel.png"))
    panel = ui_namespace["create_panel"](Host())
    assert panel.fields["tasks"].checks["all"].checked
    panel.fields["tasks"].set_tasks(["air"])
    assert panel.values()["tasks"] == ["air"]
    assert not panel.fields["tasks"].checks["all"].checked
    panel.fields["tasks"].checks["all"].setChecked(True)
    assert panel.values()["tasks"] == ["body", "bone", "tissues", "air", "fat"]
    assert panel.exportDataset.text == "Export Dataset"
    assert not panel.show3D.isHidden()
    assert not panel.show3D.enabled
    assert panel.reload.text == "Reload"
    assert not panel.reload.icon.isNull()
    assert panel.reload.parentWidget() == panel.run.parentWidget()
    checked_dialog = []
    def close_export_dialog():
        for widget in slicer.app.topLevelWidgets():
            if isinstance(widget, qt.QDialog) and widget.windowTitle == "Gen3DModel — Export Dataset":
                assert any(button.text == "Export" for button in widget.findChildren("QPushButton"))
                number = next(field for field in widget.findChildren("QLineEdit") if field.objectName == "DatasetPatientNumber")
                assert number.text.isdigit()
                assert number.validator() is None
                number.setText("PATIENT_A12")
                assert ui_namespace["DATASET_PATIENT_ID"](number.text) == "HN_PATIENT_A12"
                assert any(label.text == "HN_" for label in number.parentWidget().findChildren("QLabel"))
                checked_dialog.append(True)
                widget.reject()
    qt.QTimer.singleShot(100, close_export_dialog)
    panel.export_dataset_dialog()
    assert checked_dialog
    panel.opacityTimer.stop()
    panel.deleteLater()
    ct = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "DatasetSmokeCT")
    values = np.arange(64, dtype=np.int16).reshape(4, 4, 4)
    slicer.util.updateVolumeFromArray(ct, values)
    ct.SetSpacing(1.1, 1.2, 2.5)
    ct.SetOrigin(12, 23, 34)
    segmentation = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode")
    segmentation.CreateDefaultDisplayNodes()
    segmentation.SetReferenceImageGeometryParameterFromVolumeNode(ct)
    segmentation.SetAttribute("SolidBody.InputVolumeID", ct.GetID())
    for index, name in enumerate(DATASET_CLASSES):
        segment_id = segmentation.GetSegmentation().AddEmptySegment(name, name)
        mask = np.zeros_like(values, dtype=np.uint8)
        mask.flat[index] = 1
        slicer.util.updateSegmentBinaryLabelmapFromArray(mask, segmentation, segment_id, ct)
    toggle_panel = ui_namespace["create_panel"](Host())
    segmentation.CreateClosedSurfaceRepresentation()
    segmentation.GetDisplayNode().SetVisibility(True)
    segmentation.GetDisplayNode().SetVisibility3D(True)
    toggle_panel.update_3d_controls()
    assert toggle_panel.show3D.enabled and toggle_panel.show3D.checked
    visibility_2d = segmentation.GetDisplayNode().GetVisibility2D()
    toggle_panel.toggle_3d()
    assert not segmentation.GetDisplayNode().GetVisibility3D()
    assert not toggle_panel.show3D.checked
    assert segmentation.GetDisplayNode().GetVisibility2D() == visibility_2d
    toggle_panel.opacityTimer.stop()
    toggle_panel.deleteLater()
    with tempfile.TemporaryDirectory() as directory:
        destination = Path(directory) / "HeadNeck_Research"
        result = export_dataset(destination, "HN_001", ct, segmentation)
        assert result["numTraining"] == 1
        _, _, paths = dataset_paths(destination, "HN_001")
        np.testing.assert_array_equal(nib.load(str(paths[0])).get_fdata().transpose(2, 1, 0), values)
        labels = nib.load(str(paths[1])).get_fdata().transpose(2, 1, 0)
        for index, name in enumerate(DATASET_CLASSES):
            assert labels.flat[index] == TRAINING_CLASS_ORDER.index(name) + 1
        assert export_dataset(destination, "HN_001", ct, segmentation, update=True)["numTraining"] == 1
        assert not list(destination.glob(".dataset-export*"))
    print("DATASET_EXPORT_SLICER_SMOKE_PASSED", flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
