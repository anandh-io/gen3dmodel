"""Verify branding is applied while a native message box is modal."""
import importlib.util
from pathlib import Path
import traceback
import qt
import slicer

try:
    path = Path(__file__).resolve().parents[1] / "extension/Gen3DModel/Gen3DModel.py"
    spec = importlib.util.spec_from_file_location("Gen3DModel", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    parent = slicer.qMRMLWidget()
    parent.setLayout(qt.QVBoxLayout())
    widget = module.Gen3DModelWidget(parent)
    widget.setup()
    widget.moduleActive = True
    widget.timer.stop()
    popup = qt.QMessageBox(parent)
    popup.setWindowTitle("Body Complete — Resume Internal Extraction")
    popup.setText("Synthetic modal popup test")
    checked = []
    def check_and_close():
        checked.append(popup.windowTitle == "Gen3DModel" and not popup.windowIcon.isNull())
        popup.accept()
    qt.QTimer.singleShot(350, check_and_close)
    popup.exec_()
    assert checked == [True]
    widget.cleanup()
    print("POPUP_BRANDING_SMOKE_PASSED", flush=True)
    slicer.app.exit(0)
except BaseException:
    traceback.print_exc()
    slicer.app.exit(1)
