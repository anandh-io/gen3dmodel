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
    import importlib.util
    module_file = root.parent / "3D_Slicer_Extentions/seg3dmodel/gen3dmodel/Gen3DModel.py"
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
    widget.cleanup()
    panel.deleteLater()
    print("SLICER_UI_SMOKE_PASSED", flush=True)
    slicer.app.exit(0)
except Exception:
    traceback.print_exc()
    slicer.app.exit(1)
