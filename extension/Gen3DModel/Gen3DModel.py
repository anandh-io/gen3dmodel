"""Small Slicer loader. The Scripts service owns the UI and processing code."""
import hashlib
import json
import queue
from pathlib import Path
import threading
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
import qt
import slicer
from slicer.ScriptedLoadableModule import ScriptedLoadableModule, ScriptedLoadableModuleWidget

BASE_URL = "https://scripts-iitmed.vercel.app"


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
    headers = {} if path == "/ui" else {"Authorization": "Bearer " + token}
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
            raise AuthenticationError("Auth key rejected. Enter a valid API key.") from None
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
        parent.helpText = "Load the UI and run processing code from the configured Scripts service."


class Gen3DModelWidget(ScriptedLoadableModuleWidget):
    def setup(self):
        # Omit Slicer's developer-only Reload & Test section.
        self.layout.setAlignment(qt.Qt.AlignTop)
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
        self.status = qt.QLabel("Click Reload to load the UI.")
        self.status.wordWrap = True
        toolbar = qt.QWidget()
        buttons = qt.QHBoxLayout(toolbar)
        buttons.setContentsMargins(0, 0, 0, 0)
        for button in (self.loadButton, self.runButton, self.show3DButton):
            buttons.addWidget(button)
        self.layout.addWidget(toolbar)
        self.layout.addWidget(self.status)
        self.loadButton.connect("clicked()", self.load_ui)
        self.runButton.connect("clicked()", self.run_selected)
        self.show3DButton.connect("clicked()", self.show_3d)
        self.timer = qt.QTimer()
        self.timer.connect("timeout()", self.poll)
        self.timer.start(100)

    def request(self, path, payload, done):
        if self.pending is not None:
            raise RuntimeError("A request is already running")
        token = "" if path == "/ui" else self.token.text.strip()
        if path != "/ui":
            if not token:
                token = qt.QInputDialog.getText(self.parent, "Run processing", "API auth key", qt.QLineEdit.Password).strip()
            if not token or "\n" in token or "\r" in token:
                raise ValueError("Processing requires a valid API auth key")
            self.token.text = token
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
            key = getattr(self, "_api_token", "")
            try:
                key = self.token.text
            except (RuntimeError, ValueError, AttributeError):
                pass
            self.token = SessionToken(key)
            self.request("/ui", None, self.install_ui)
            self.status.text = "Loading UI and backend defaults…"
        except Exception as error:
            slicer.util.errorDisplay(str(error))

    def install_ui(self, code):
        namespace = {"__name__": "gen3dmodel_remote_ui"}
        exec(compile(code, "<Gen3DModel API UI>", "exec"), namespace)
        panel = namespace["create_panel"](self)
        if self.panel is not None:
            self.panel.hide()
            self.layout.removeWidget(self.panel)
            self.panel.deleteLater()
        self.panel = panel
        self.layout.addWidget(panel)
        if hasattr(panel, "update_3d_controls"):
            panel.update_3d_controls()
        self.status.text = "Connected. UI and settings loaded."
        self.runButton.enabled = True

    def poll(self):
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
            if isinstance(error, AuthenticationError):
                self.token.text = ""
                if self.panel is not None:
                    self.panel.setEnabled(True)
                token = qt.QInputDialog.getText(self.parent, "Authentication required",
                    "Auth key was rejected. Enter your API auth key:", qt.QLineEdit.Password).strip()
                self.token.text = token
                if self.panel is not None and hasattr(self.panel, "authKey"):
                    self.panel.authKey.text = token
                self.status.text = "Auth key updated. Click Run to retry." if token else "Enter your API auth key before running."
                if self.panel is not None:
                    self.panel.status.text = self.status.text
                return
            self.status.text = "Operation failed"
            if self.panel is not None:
                self.panel.setEnabled(True)
                self.panel.status.text = str(error)
            slicer.util.errorDisplay(str(error))
        finally:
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
        self.timer.stop()
        self.pending = None
        self.token.text = ""
        self._api_token = ""
