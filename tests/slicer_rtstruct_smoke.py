"""Check linked RTSTRUCT discovery, dynamic tasks and tumor priority in Slicer."""
from pathlib import Path
import sys
import traceback
import slicer
import numpy as np
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
try:
    from solidbody_pipeline.rtstruct import find_rtstruct_gtv, rtstruct_gtv_mask
    from solidbody_pipeline.partition import partition_voxels
    from api.configuration import metadata
    ct = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "RTSmokeCT")
    slicer.util.updateVolumeFromArray(ct, np.zeros((8,8,8), dtype=np.int16))
    other = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "OtherCT")
    slicer.util.updateVolumeFromArray(other, np.zeros((8,8,8), dtype=np.int16))
    source = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLSegmentationNode", "RTSTRUCT: synthetic")
    source.CreateDefaultDisplayNodes()
    source.SetAttribute("DICOM.Modality", "RTSTRUCT")
    source.SetReferenceImageGeometryParameterFromVolumeNode(ct)
    masks = {}
    for index, name in enumerate(("GTV", "GTV-N", "GTV-T")):
        ident = source.GetSegmentation().AddEmptySegment(name, name)
        mask = np.zeros((8,8,8), dtype=np.uint8)
        mask[3,3,index + 3] = 1
        masks[name] = mask
        slicer.util.updateSegmentBinaryLabelmapFromArray(mask, source, ident, ct)
    assert find_rtstruct_gtv(slicer, ct)[2] == "GTV-T"
    assert find_rtstruct_gtv(slicer, other) is None
    tumor, provenance = rtstruct_gtv_mask(slicer, ct)
    np.testing.assert_array_equal(tumor, masks["GTV-T"])
    ui = {"METADATA": metadata(), "FIND_RTSTRUCT_GTV": find_rtstruct_gtv}
    exec(compile((root / "api/ui.py").read_text(encoding="utf-8"), "<UI>", "exec"), ui)
    class Host:
        pending = None
    panel = ui["create_panel"](Host())
    panel.input.setCurrentNode(ct)
    panel.input_changed()
    selector = panel.fields["tasks"]
    assert selector.task_actions["gtv"].isVisible()
    assert selector.checks["gtv"].text == "GTV-T"
    assert "gtv" in panel.values()["tasks"]
    panel.input.setCurrentNode(other)
    panel.input_changed()
    assert not selector.task_actions["gtv"].isVisible()
    assert "gtv" not in panel.values()["tasks"]
    source.GetSegmentation().RemoveSegment("GTV-T")
    assert find_rtstruct_gtv(slicer, ct)[2] == "GTV"
    panel.input.setCurrentNode(ct)
    panel.input_changed()
    assert selector.checks["gtv"].text == "GTV"
    source.GetSegmentation().RemoveSegment("GTV")
    panel.refresh_rtstruct_task()
    assert not selector.task_actions["gtv"].isVisible()  # GTV-N must not substitute.
    panel.opacityTimer.stop()
    panel.deleteLater()
    interior = np.ones_like(tumor)
    skin = np.zeros_like(tumor)
    skin[0] = True
    interior[0] = False
    outputs = {"Body": skin.copy(), "GTV": tumor.copy(), "Bone": tumor.copy(),
               "Brain": tumor.copy(), "Other": np.zeros_like(tumor)}
    partition_voxels(lambda name: outputs[name], lambda name, mask: outputs.__setitem__(name, mask.copy()),
                     list(outputs), ["Body", "Bone", "Brain", "Other"], interior, skin)
    np.testing.assert_array_equal(outputs["GTV"], tumor)
    assert not outputs["Bone"].any() and not outputs["Brain"].any()
    print("RTSTRUCT_GTV_PRIORITY_AND_UI_SMOKE_PASSED", flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
