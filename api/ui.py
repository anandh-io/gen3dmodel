"""Server-owned Slicer panel. METADATA is supplied by GET /ui."""
import json
import qt
import ctk
import slicer
from urllib.parse import urlencode


class Panel(qt.QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.fields = {}
        self.requested = None
        layout = qt.QVBoxLayout(self)
        self.input = slicer.qMRMLNodeComboBox()
        self.input.nodeTypes = ["vtkMRMLScalarVolumeNode"]
        self.input.noneEnabled = True
        self.input.addEnabled = False
        self.input.removeEnabled = False
        self.input.setMRMLScene(slicer.mrmlScene)
        layout.addWidget(qt.QLabel("Input CT"))
        layout.addWidget(self.input)
        basic = qt.QFormLayout()
        layout.addLayout(basic)
        advanced = ctk.ctkCollapsibleButton()
        advanced.text = "Advanced settings"
        advanced.collapsed = True
        layout.addWidget(advanced)
        advanced_form = qt.QFormLayout(advanced)
        for name, field in METADATA["configuration_schema"]["properties"].items():
            value = field["default"]
            if "enum" in field:
                control = qt.QComboBox()
                for item in field["enum"]:
                    control.addItem(str(item))
                control.currentIndex = field["enum"].index(value)
            elif field["type"] == "boolean":
                control = qt.QCheckBox()
                control.checked = value
            else:
                control = qt.QLineEdit(value if field["type"] == "string" else json.dumps(value))
            control.toolTip = field.get("description", "")
            self.fields[name] = control
            form = advanced_form if field["x-ui"]["advanced"] else basic
            form.addRow(field["title"], control)
        self.interpolate = qt.QPushButton("Create interpolated CT for selected target")
        self.interpolate.toolTip = "Choose target 1 or 0.5, then interpolate the selected original CT."
        self.interpolate.connect("clicked()", self.enhance)
        layout.addWidget(self.interpolate)
        self.run = qt.QPushButton("Run segmentation")
        self.run.connect("clicked()", self.submit)
        layout.addWidget(self.run)
        self.status = qt.QLabel("Defaults match the standalone pipeline. Advanced values use JSON; null disables optional cuts.")
        self.status.wordWrap = True
        layout.addWidget(self.status)

    def values(self):
        values = {}
        for name, field in METADATA["configuration_schema"]["properties"].items():
            control = self.fields[name]
            if "enum" in field:
                value = field["enum"][control.currentIndex]
            elif field["type"] == "boolean":
                value = bool(control.checked)
            else:
                value = control.text if field["type"] == "string" else json.loads(control.text)
            values[name] = value
        return values

    def select_input(self, target):
        node = self.input.currentNode()
        if node is None or node.GetImageData() is None:
            raise ValueError("Select a CT volume with image data")
        if target in ("1", "0.5"):
            expected = "CT_Interpolated_1mm" if target == "1" else "CT_Interpolated_0_5mm"
            if node.GetName() != expected:
                raise ValueError("Select " + expected + " for this target, or create it first")
        elif node.GetName() in ("CT_Interpolated_1mm", "CT_Interpolated_0_5mm") or node.GetAttribute("CTInterpolation.Pipeline"):
            raise ValueError("Select an original CT for the original target")
        return node

    def submit(self):
        try:
            values = self.values()
            self.selected = self.select_input(values["target"])
            self.requested = values
            self.host.request("/pipeline", {"schema_version": METADATA["schema_version"],
                                           "configuration": values}, self.complete)
            self.setEnabled(False)
            self.status.text = "Requesting processing script…"
        except Exception as error:
            slicer.util.errorDisplay(str(error))

    def complete(self, response):
        try:
            if response["effective_configuration"] != self.requested:
                raise ValueError("The backend changed the submitted settings. Reload settings and retry.")
            if self.selected.GetScene() != slicer.mrmlScene:
                raise ValueError("Selected CT was removed during the request")
            slicer.util.setSliceViewerLayers(background=self.selected)
            self.status.text = "Running processing script…"
            self.host.run_artifact(response)
            self.status.text = "Processing completed. Review the segmentation in Slicer."
        finally:
            self.setEnabled(True)

    def enhance(self):
        try:
            target = self.values()["target"]
            if target not in ("1", "0.5"):
                raise ValueError("Choose target 1 or 0.5 for interpolation")
            self.selected = self.select_input("original")
            self.host.request("/ct-enhancement?" + urlencode({"target": target}), None, self.complete_enhancement)
            self.setEnabled(False)
            self.status.text = "Requesting interpolation script…"
        except Exception as error:
            slicer.util.errorDisplay(str(error))

    def complete_enhancement(self, script):
        try:
            if self.selected.GetScene() != slicer.mrmlScene:
                raise ValueError("Selected CT was removed during the request")
            slicer.util.setSliceViewerLayers(background=self.selected)
            exec(compile(script, "<CT enhancement API>", "exec"), {"__name__": "__main__"})
            self.status.text = "Interpolation completed. Select the interpolated CT before segmentation."
        finally:
            self.setEnabled(True)


def create_panel(host):
    return Panel(host)
