from pathlib import Path
import sys
import traceback
import slicer
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    if slicer.util.mainWindow() is not None:
        slicer.util.mainWindow().hide()
    from api.configuration import metadata
    ns = {"METADATA": metadata()}
    exec(compile((Path(__file__).resolve().parents[1] / "api/ui.py").read_text(encoding="utf-8"), "<ui>", "exec"), ns)
    class Host:
        pass
    panel = ns["create_panel"](Host())
    combo = panel.fields["outer_body"]
    assert [combo.itemText(i) for i in range(combo.count)] == ["Auto-v1", "Auto-v2", "Model-v1"]
    for index, mode in enumerate((0, 2, 1)):
        combo.currentIndex = index
        assert panel.values()["outer_body"] == mode
        assert panel.fields["HU_MIN"].enabled == (mode != 1)
        assert panel.fields["HOLLOW_THICKNESS_MM"].isHidden() == (mode != 2)
        assert panel.fields["CLOSING_MM"].isHidden() == (mode == 2)
        assert panel.fields["POSTERIOR_CUT_DEPTH_MM"].isHidden() == (mode == 1)
    combo.currentIndex = 0
    panel.fields["HU_MIN"].text = "-260"
    combo.currentIndex = 1
    assert panel.values()["HU_MIN"] == -500
    panel.fields["HU_MIN"].text = "-480"
    combo.currentIndex = 0
    assert panel.values()["HU_MIN"] == -260
    combo.currentIndex = 2
    assert panel.values()["HU_MIN"] == -240
    combo.currentIndex = 1
    assert panel.values()["HU_MIN"] == -480
    panel.fields["HOLLOW_THICKNESS_MM"].text = "4.5"
    panel.fields["AUTO_V2_JOINT_SMOOTHING"].text = "0.35"
    combo.currentIndex = 2
    combo.currentIndex = 1
    assert panel.values()["HOLLOW_THICKNESS_MM"] == 4.5
    assert panel.values()["AUTO_V2_JOINT_SMOOTHING"] == 0.35
    print("AUTO_V2_UI_CHOICES_RELATED_FIELDS_AND_VALUES_PASSED", flush=True)
    panel.deleteLater()
    slicer.app.processEvents()
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
