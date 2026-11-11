"""Run inside Slicer to validate the server panel's real hierarchy widget."""
from pathlib import Path
import sys
import traceback
import slicer

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
try:
    from api.configuration import metadata
    namespace = {"METADATA": metadata()}
    exec(compile((root / "api/ui.py").read_text(encoding="utf-8"), "<UI>", "exec"), namespace)
    class Host:
        pending = None
    panel = namespace["create_panel"](Host())
    assert panel.applyContainer.parentWidget() == panel.groups["Input and operation"]
    assert panel.dataTree.visibilityColumnVisible
    assert panel.dataTree.transformColumnVisible
    assert not panel.dataTree.idColumnVisible
    assert panel.dataTree.contextMenuEnabled
    volume = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "ResultsSmoke")
    hierarchy = slicer.vtkMRMLSubjectHierarchyNode.GetSubjectHierarchyNode(slicer.mrmlScene)
    assert hierarchy.GetItemByDataNode(volume)
    assert panel.dataTree.displayedItemCount() > 0
    panel.opacityTimer.stop()
    panel.deleteLater()
    slicer.mrmlScene.RemoveNode(volume)
    print("RESULTS_HIERARCHY_SMOKE_PASSED", flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
