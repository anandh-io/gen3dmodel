"""Small Slicer loader. The Scripts service owns the UI and processing code."""
import hashlib
import json
import queue
from pathlib import Path
import threading
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
import qt
import ctk
import slicer
from slicer.ScriptedLoadableModule import ScriptedLoadableModule, ScriptedLoadableModuleWidget

BASE_URL = "https://scripts-iitmed.vercel.app"
ACKNOWLEDGEMENT_TEXT = """
<p>Gen3DModel is a 3D Slicer extension designed to support CT image processing, automated anatomical segmentation, and 3D model generation.</p>
<p>Developed by <b>Anandh S, Indian Institute of Technology Madras</b>.</p>
<p>We gratefully acknowledge the developers and contributors of <b>3D Slicer</b> and <b>TotalSegmentator</b>, whose open-source software supports the functionality of this extension.</p>
"""


class SessionToken:
    """Plain session data, compatible with earlier server UI setText bindings."""
    def __init__(self, text=""):
        self.text = text

    def setText(self, text):
        self.text = text


class AuthenticationError(RuntimeError):
    """The backend rejected the current processing key."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(path, token, payload=None):
    headers = {}
    data = None
    if payload is not None:
        data = json.dumps(payload, allow_nan=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(BASE_URL + path, data=data, headers=headers)
    try:
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            raw = response.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise ValueError("API response exceeds 4 MiB")
            expected = "application/json" if payload is not None else "text/plain"
            if response.headers.get_content_type() != expected:
                raise ValueError("Unexpected API response type")
            return json.loads(raw) if payload is not None else raw.decode("utf-8")
    except HTTPError as error:
        if error.code == 401:
            raise AuthenticationError("The server rejected the request. Update the backend deployment.") from None
        raise RuntimeError("API request failed (HTTP %s). Check the deployment and auth key." % error.code) from None


def execute_artifact(response):
    artifact = response["artifact"]
    raw = artifact["script"].encode("utf-8")
    if (artifact["media_type"] != "text/x-python" or artifact["encoding"] != "utf-8"
            or len(raw) != artifact["byte_length"]
            or hashlib.sha256(raw).hexdigest() != artifact["sha256"]):
        raise ValueError("Invalid processing artifact")
    exec(compile(raw, "<SolidBody API>", "exec"), {"__name__": "__main__"})


class Gen3DModel(ScriptedLoadableModule):
    def __init__(self, parent):
        super().__init__(parent)
        parent.title = "Gen3DModel"
        parent.icon = qt.QIcon(str(Path(__file__).resolve().parent / "Resources/Icons/Gen3DModel.png"))
        parent.categories = ["Segmentation"]
        parent.contributors = ["Anandh S (IIT Madras)"]
        parent.helpText = ""
        parent.acknowledgementText = ACKNOWLEDGEMENT_TEXT
        # Register at startup, without requiring the module panel to be opened.
        slicer.app.connect("startupCompleted()", self.add_toolbar)
        # Also support loading/reloading the module after Slicer has started.
        qt.QTimer.singleShot(0, self.add_toolbar)

    def add_toolbar(self):
        main_window = slicer.util.mainWindow()
        if main_window is None:
            return  # No toolbar in headless Slicer sessions.
        # PythonQt uses class-name strings for QObject child lookup.
        toolbars = main_window.findChildren("QToolBar")
        # Remove the separate toolbar created by earlier module versions.
        for bar in toolbars:
            if bar.objectName == "Gen3DModelToolBar":
                main_window.removeToolBar(bar)
                bar.hide()
                bar.deleteLater()
        toolbar = main_window.moduleSelector()
        if toolbar is None:
            return  # Startup callback will retry once core toolbars exist.
        if any(action.objectName == "Gen3DModelOpenAction"
               for action in toolbar.actions()):
            return
        action = qt.QAction(self.parent.icon, "Gen3DModel", toolbar)
        action.setObjectName("Gen3DModelOpenAction")
        action.setToolTip("Open Gen3DModel")
        action.connect("triggered()", lambda: slicer.util.selectModule("Gen3DModel"))
        # Place before the Modules label at the start of the selector toolbar.
        actions = list(toolbar.actions())
        toolbar.insertAction(actions[0] if actions else None, action)
        self.toolbar = toolbar
        self.toolbarAction = action


class Gen3DModelWidget(ScriptedLoadableModuleWidget):
    def setup(self):
        # Omit Slicer's developer-only Reload & Test section.
        self.layout.setAlignment(qt.Qt.AlignTop)
        for box in self.parent.findChildren("ctkCollapsibleButton"):
            if "Help" in box.text and "Acknowledg" in box.text:
                box.hide()
        acknowledgement = ctk.ctkCollapsibleButton()
        acknowledgement.text = "Acknowledgement"
        acknowledgement.collapsed = True
        acknowledgement_label = qt.QLabel(ACKNOWLEDGEMENT_TEXT)
        acknowledgement_label.wordWrap = True
        acknowledgement_label.setOpenExternalLinks(True)
        self.acknowledgementLabel = acknowledgement_label
        qt.QVBoxLayout(acknowledgement).addWidget(acknowledgement_label)
        self.panel = None
        self.pending = None
        self.results = queue.Queue()
        self.token = SessionToken()
        self._api_token = ""
        self.loadButton = qt.QPushButton("Reload")
        self.runButton = qt.QPushButton("Run")
        self.runButton.enabled = False
        self.show3DButton = qt.QPushButton("Show 3D")
        self.show3DButton.enabled = False
        self.show3DButton.toolTip = "Show the generated segmentation in the 3D view."
        brand = qt.QWidget()
        brand_layout = qt.QHBoxLayout(brand)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        logo = qt.QLabel()
        icon = qt.QIcon(str(Path(__file__).resolve().parent / "Resources/Icons/Gen3DModel.png"))
        logo.setPixmap(icon.pixmap(30, 30))
        brand_layout.addWidget(logo)
        title = qt.QLabel("Gen3DModel")
        font = title.font
        font.setBold(True)
        title.font = font
        brand_layout.addWidget(title)
        brand_layout.addStretch(1)
        self.layout.addWidget(brand)
        self.layout.addWidget(acknowledgement)
        self.acknowledgement = acknowledgement
        self.importButton = qt.QPushButton("Import CT")
        self.importButton.connect("clicked()", lambda: slicer.util.selectModule("Data"))
        self.layout.addWidget(self.importButton)
        self.importButton.hide()
        self.moduleActive = False
        self.status = qt.QLabel("")
        self.status.wordWrap = True
        # Retain hidden compatibility controls for older server panels.
        for button in (self.loadButton, self.runButton, self.show3DButton):
            button.setParent(self.parent)
            button.hide()
        self.layout.addWidget(self.status)
        self.loading = qt.QLabel("◌  Loading Gen3DModel…")
        self.loading.setAlignment(qt.Qt.AlignCenter)
        self.loading.setContentsMargins(12, 18, 12, 18)
        self.loading.setStyleSheet("QLabel { color: palette(mid); font-size: 12px; }")
        self.layout.addWidget(self.loading)
        self.loadingFrame = 0
        self.loadingTimer = qt.QTimer(self.parent)
        self.loadingTimer.setInterval(180)
        self.loadingTimer.connect("timeout()", self.animate_loading)
        self.loadButton.connect("clicked()", self.load_ui)
        self.runButton.connect("clicked()", self.run_selected)
        self.show3DButton.connect("clicked()", self.show_3d)
        self.timer = qt.QTimer()
        self.timer.connect("timeout()", self.poll)
        self.timer.start(100)

    def enter(self):
        self.moduleActive = True
        self.refresh_ct_availability()

    def exit(self):
        self.moduleActive = False

    def refresh_ct_availability(self):
        available = any(node.GetImageData() is not None
                        and node.GetImageData().GetNumberOfPoints() > 0
                        for node in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode"))
        self.importButton.visible = not available
        self.acknowledgement.visible = available
        if self.panel is not None:
            self.panel.visible = available
        if not available:
            self.loading.hide()
            self.loadingTimer.stop()
            self.status.hide()
        elif self.panel is None and self.pending is None and self.moduleActive:
            self.load_ui()

    def animate_loading(self):
        frames = ("◐", "◓", "◑", "◒")
        self.loading.setText(frames[self.loadingFrame % len(frames)] + "  Loading Gen3DModel…")
        self.loadingFrame += 1

    def request(self, path, payload, done):
        if self.pending is not None:
            raise RuntimeError("A request is already running")
        token = "" if path == "/ui" else self.token.text.strip()
        self.pending = done
        self.loadButton.enabled = False
        self.runButton.enabled = False
        self.show3DButton.enabled = False
        results = self.results
        def work():
            try:
                results.put((True, fetch(path, token, payload)))
            except Exception as error:
                results.put((False, error))
        threading.Thread(target=work, daemon=True).start()

    def load_ui(self):
        try:
            self.loading.show()
            self.loadingTimer.start()
            self.status.hide()
            key = getattr(self, "_api_token", "")
            try:
                key = self.token.text
            except (RuntimeError, ValueError, AttributeError):
                pass
            self.token = SessionToken(key)
            self.request("/ui", None, self.install_ui)
            self.status.text = ""
        except Exception as error:
            self.loadingTimer.stop()
            self.loading.hide()
            self.status.text = str(error)
            self.status.show()
            slicer.util.errorDisplay(str(error))

    def install_ui(self, code):
        namespace = {"__name__": "gen3dmodel_remote_ui"}
        exec(compile(code, "<Gen3DModel API UI>", "exec"), namespace)
        self.acknowledgementLabel.setText(namespace.get("ACKNOWLEDGEMENT_TEXT", ACKNOWLEDGEMENT_TEXT))
        panel = namespace["create_panel"](self)
        if self.panel is not None:
            self.panel.hide()
            self.layout.removeWidget(self.panel)
            self.panel.deleteLater()
        self.panel = panel
        # Older hosted panels have no Apply button; supply it locally too.
        if getattr(panel, "run", None) is None or panel.run == self.runButton:
            apply_button = qt.QPushButton("Apply")
            apply_button.connect("clicked()", self.run_selected)
            settings = getattr(panel, "groups", {}).get("Settings")
            if settings is not None:
                settings.layout().addRow(apply_button)
            else:
                panel.layout().addWidget(apply_button)
            panel.run = apply_button
        self.runButton = panel.run
        self.layout.addWidget(panel)
        if hasattr(panel, "update_3d_controls"):
            panel.update_3d_controls()
        self.status.text = "Connected. UI and settings loaded."
        self.loading.hide()
        self.loadingTimer.stop()
        self.status.hide()
        self.runButton.enabled = True
        self.refresh_ct_availability()

    def poll(self):
        if getattr(self, "moduleActive", False):
            self.refresh_ct_availability()
        try:
            success, value = self.results.get_nowait()
        except queue.Empty:
            return
        done, self.pending = self.pending, None
        try:
            if not success:
                raise value
            done(value)
        except BaseException as error:
            if getattr(error, "pipeline_cancelled", False):
                self.status.text = "Processing cancelled."
                if self.panel is not None:
                    self.panel.setEnabled(True)
                    self.panel.status.text = "Processing cancelled. Partial results remain in the scene."
                return
            if not isinstance(error, Exception):
                raise
            self.status.text = "Operation failed"
            if self.panel is not None:
                self.panel.setEnabled(True)
                self.panel.status.text = str(error)
            slicer.util.errorDisplay(str(error))
        finally:
            if hasattr(self, "loading"):
                self.loading.hide()
                self.loadingTimer.stop()
                if self.panel is None:
                    self.status.text = "UI could not be loaded. Select another module, then return to Gen3DModel to retry."
                    self.status.show()
            self.loadButton.enabled = True
            self.runButton.enabled = self.panel is not None
            if self.panel is not None and hasattr(self.panel, "update_3d_controls"):
                self.panel.update_3d_controls()

    def run_selected(self):
        if self.panel is not None and self.pending is None:
            self.panel.run_selected()

    def show_3d(self):
        if self.panel is not None:
            self.panel.show_3d()

    def run_artifact(self, response):
        execute_artifact(response)

    def cleanup(self):
        self.loadingTimer.stop()
        self.timer.stop()
        self.pending = None
        self.token.text = ""
        self._api_token = ""
