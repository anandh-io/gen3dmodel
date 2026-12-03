"""Small Slicer loader. The Scripts service owns the UI and processing code."""
import hashlib
import json
import queue
from pathlib import Path
import threading
import time
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
import qt
import ctk
import slicer
from slicer.ScriptedLoadableModule import ScriptedLoadableModule, ScriptedLoadableModuleWidget

BASE_URL = "https://scripts-iitmed.vercel.app"
NAME = "Gen3DModel"
VERSION = 2.0
DISPLAY_NAME = "%s v%.1f" % (NAME, VERSION)
AI_TITLE = NAME + " AI v%.1f" % VERSION
UI_STYLE = """
QWidget { font-size: 12px; }
QFrame#Gen3DHeader { background: palette(base); border: 1px solid palette(mid); border-radius: 6px; }
QLabel#Gen3DTitle { color: palette(text); font-size: 17px; font-weight: bold; }
QLabel#Gen3DSubtitle { color: palette(text); font-size: 11px; }
QLabel#SectionHint { color: palette(text); font-size: 11px; font-weight: normal; padding-bottom: 5px; }
QLabel#VolumeInfo, QLabel#ResultStatus { background: palette(alternate-base); color: palette(text);
    border-left: 2px solid #1976D2; border-radius: 3px; padding: 5px; font-weight: normal; }
QPushButton { min-height: 22px; padding: 2px 8px; border: 1px solid palette(mid);
    border-radius: 6px; background: palette(button); color: palette(button-text); }
QPushButton:hover { border-color: #1976D2; }
QPushButton:pressed { background: palette(midlight); }
QPushButton:disabled { color: palette(mid); }
QLineEdit, QComboBox { min-height: 22px; padding: 1px 6px; border: 1px solid palette(mid);
    border-radius: 6px; background: palette(base); color: palette(text); }
QLineEdit:focus, QComboBox:focus { border: 1px solid #1976D2; }
QSpinBox, QDoubleSpinBox { min-height: 26px; padding: 1px 23px 1px 6px;
    border: 1px solid palette(mid); border-radius: 5px; background: palette(base); color: palette(text); }
QSpinBox:hover, QDoubleSpinBox:hover { border-color: #6EA8E6; }
QSpinBox:focus, QDoubleSpinBox:focus { border: 1px solid #1976D2; }
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border; width: 20px; border-left: 1px solid palette(midlight); background: palette(alternate-base); }
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-position: top right; height: 13px; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-position: bottom right; height: 13px; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    width: 8px; height: 8px; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {
    background: #DCEBFA; }
ctkCollapsibleButton { background: transparent; border: none; border-top: 1px solid palette(mid);
    border-radius: 0px; padding: 4px 0px; font-weight: bold; }
QGroupBox { border: none; border-top: 2px solid palette(mid); border-radius: 0px; margin-top: 12px; padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 9px; padding: 0 5px; font-weight: bold; }
QTableView { border: 1px solid palette(mid); border-radius: 6px; gridline-color: palette(midlight); }
QCheckBox { spacing: 7px; min-height: 22px; font-weight: normal; }

QComboBox { padding-right: 26px; border-radius: 5px; }
QComboBox:hover { border-color: #1976D2; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right;
    width: 23px; border: none; border-left: 1px solid palette(midlight);
    background: palette(alternate-base); border-top-right-radius: 5px; border-bottom-right-radius: 5px; }
QComboBox::down-arrow { image: url("GEN3D_ARROW_PATH"); width: 12px; height: 8px; border: none; }
QComboBox QAbstractItemView { background: palette(base); color: palette(text);
    border: 1px solid palette(mid); padding: 0px; outline: none; font-size: 12px;
    selection-background-color: #1976D2; selection-color: white; }
QComboBox QAbstractItemView::item { min-height: 22px; padding: 1px 6px; font-size: 12px; }
QScrollBar:vertical { width: 6px; background: transparent; margin: 0; border: none; }
QScrollBar::handle:vertical { background: #1976D2; min-height: 28px; border-radius: 3px; }
QScrollBar::handle:vertical:hover { background: #1565C0; }
QScrollBar:horizontal { height: 6px; background: transparent; margin: 0; border: none; }
QScrollBar::handle:horizontal { background: #1976D2; min-width: 28px; border-radius: 3px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""

# Cache the chevron locally so Qt renders a real arrow on every platform.
import tempfile as _ui_tempfile
from pathlib import Path as _UIPath
_arrow_file = _UIPath(_ui_tempfile.gettempdir()) / "gen3dmodel-dropdown-chevron-v1.svg"
_arrow_file.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="12" height="8" viewBox="0 0 12 8"><path d="M2 2 L6 6 L10 2" fill="none" stroke="#1976D2" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>', encoding="utf-8")
UI_STYLE = UI_STYLE.replace("GEN3D_ARROW_PATH", _arrow_file.as_posix())
UI_STYLE += "\nQLabel#VolumeInfo { background: #F0F1F3; border: none; border-radius: 4px; color: #30343B; padding: 5px 7px; font-size: 11px; font-weight: normal; }\n"

ACKNOWLEDGEMENT_TEXT = """<p><b>%s</b> - Developed by Anandh S, IIT Madras.</p>
<p>Built for CT processing and 3D segmentation in 3D Slicer, using TotalSegmentator for anatomical segmentation. We acknowledge the developers and contributors of 3D Slicer and TotalSegmentator for their open-source tools.</p>"""
ACKNOWLEDGEMENT_TEXT = ACKNOWLEDGEMENT_TEXT % DISPLAY_NAME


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
    started = time.monotonic()
    compiled = compile(raw, "<SolidBody API>", "exec")
    print("Gen3DModel startup: compiled %d-byte artifact in %.3f s" % (len(raw), time.monotonic() - started), flush=True)
    exec(compiled, {"__name__": "__main__"})


class Gen3DModel(ScriptedLoadableModule):
    def __init__(self, parent):
        super().__init__(parent)
        parent.title = NAME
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
        action = qt.QAction(self.parent.icon, NAME, toolbar)
        action.setObjectName("Gen3DModelOpenAction")
        action.setToolTip("Open " + NAME)
        action.connect("triggered()", lambda: slicer.util.selectModule(NAME))
        # Place before the Modules label at the start of the selector toolbar.
        actions = list(toolbar.actions())
        toolbar.insertAction(actions[0] if actions else None, action)
        self.toolbar = toolbar
        self.toolbarAction = action


class Gen3DModelWidget(ScriptedLoadableModuleWidget):
    def setup(self):
        # Omit Slicer's developer-only Reload & Test section.
        self.parent.setStyleSheet(UI_STYLE)
        self.layout.setSpacing(6)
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
        brand = qt.QFrame()
        brand.setObjectName("Gen3DHeader")
        brand_layout = qt.QHBoxLayout(brand)
        brand_layout.setContentsMargins(8, 6, 8, 6)
        brand_layout.setSpacing(8)
        logo = qt.QLabel()
        icon = qt.QIcon(str(Path(__file__).resolve().parent / "Resources/Icons/Gen3DModel.png"))
        logo.setPixmap(icon.pixmap(36, 36))
        brand_layout.addWidget(logo)
        title = qt.QLabel(NAME)
        title.setObjectName("Gen3DTitle")
        font = title.font
        font.setBold(True)
        font.setPointSize(12)
        title.font = font
        heading = qt.QVBoxLayout()
        heading.setSpacing(1)
        title_row = qt.QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(4)
        title_row.addWidget(title)
        title_row.addStretch(1)
        version = qt.QLabel("v%.1f" % VERSION)
        version.setStyleSheet("font-size: 10px; color: palette(mid); font-weight: normal;")
        version.setAlignment(qt.Qt.AlignRight | qt.Qt.AlignBottom)
        title_row.addWidget(version)
        heading.addLayout(title_row)
        subtitle = qt.QLabel("CT Auto Segmentation Pipeline")
        subtitle.setObjectName("Gen3DSubtitle")
        subtitle.wordWrap = False
        heading.addWidget(subtitle)
        brand_layout.addLayout(heading)
        brand_layout.addStretch(1)
        self.layout.addWidget(brand)
        self.layout.addWidget(acknowledgement)
        self.acknowledgement = acknowledgement
        self.importButton = qt.QPushButton("Import CT")
        self.importButton.setMinimumHeight(36)
        self.importButton.connect("clicked()", lambda: slicer.util.selectModule("DICOM"))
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
        self.loading = qt.QLabel("◌  Loading " + NAME + "…")
        self.loading.setAlignment(qt.Qt.AlignCenter)
        self.loading.setContentsMargins(8, 8, 8, 8)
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
        # Separate from poll(): modal pipeline messages run inside poll's
        # callback, and Qt does not re-enter that same timer while it is busy.
        self.popupTimer = qt.QTimer(self.parent)
        self.popupTimer.setInterval(100)
        self.popupTimer.connect("timeout()", self.theme_popups)
        self.popupTimer.start()

    def enter(self):
        self.moduleActive = True
        # Slicer's module scrollbar belongs to an ancestor of this widget.
        ancestor = self.parent.parentWidget()
        while ancestor is not None:
            if ancestor.inherits("QAbstractScrollArea"):
                ancestor.verticalScrollBar().setStyleSheet(UI_STYLE)
                ancestor.horizontalScrollBar().setStyleSheet(UI_STYLE)
                break
            ancestor = ancestor.parentWidget()
        self.refresh_ct_availability()

    def exit(self):
        self.moduleActive = False

    def popup_icon(self):
        return qt.QIcon(str(Path(__file__).resolve().parent / "Resources/Icons/Gen3DModel.png"))

    def theme_popups(self):
        if not self.moduleActive:
            return
        # Include Slicer-generated progress/error/confirmation dialogs during
        # our workflows, without changing global Slicer application styles.
        for popup in slicer.app.topLevelWidgets():
            if not popup.inherits("QDialog") or popup.inherits("QFileDialog"):
                continue
            if not popup.isVisible():
                continue
            title = popup.windowTitle
            if not popup.inherits("QMessageBox") and not any(word in title for word in ("Gen3DModel", "Segmentation", "CT ", "Export", "Slicer error", "Confirm", "Run processing", "Body Complete", "Internal Segmentation")):
                continue
            if not popup.property("Gen3DModelThemed"):
                popup.setWindowIcon(self.popup_icon())
                popup.setWindowTitle(AI_TITLE)
                popup.setStyleSheet(self.parent.styleSheet)
                popup.setProperty("Gen3DModelThemed", True)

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
        self.loading.setText(frames[self.loadingFrame % len(frames)] + "  Loading " + NAME + "…")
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
        self.parent.setStyleSheet(namespace.get("UI_STYLE", UI_STYLE))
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
            panel.run = apply_button
        self.runButton = panel.run
        # Keep placement and default CT selection consistent with older servers.
        settings = getattr(panel, "groups", {}).get("Settings")
        if settings is not None and not hasattr(panel, "applyContainer"):
            settings.layout().removeWidget(panel.run)
            panel.run.setFixedSize(140, 30)
            panel.run.setStyleSheet("""
                QPushButton { background-color: #1976D2; color: white;
                    border: none; border-radius: 7px; font-weight: bold; }
                QPushButton:hover { background-color: #1565C0; }
                QPushButton:pressed { background-color: #0D47A1; }
                QPushButton:disabled { background-color: #A8B5C2; color: #EDF0F3; }
            """)
            panel.applyContainer = qt.QWidget()
            apply_layout = qt.QHBoxLayout(panel.applyContainer)
            apply_layout.setContentsMargins(0, 3, 0, 3)
            apply_layout.addStretch(1)
            apply_layout.addWidget(panel.run)
            apply_layout.addStretch(1)
            panel.layout().insertWidget(panel.layout().indexOf(settings), panel.applyContainer)
        input_section = getattr(panel, "groups", {}).get("Input and operation")
        if hasattr(panel, "applyContainer") and not hasattr(panel, "reload"):
            panel.reload = qt.QToolButton()
            panel.reload.setIcon(panel.style().standardIcon(qt.QStyle.SP_BrowserReload))
            panel.reload.setToolTip("Reload UI from the API")
            panel.reload.setAccessibleName("Reload UI")
            panel.reload.setFixedSize(30, 30)
            panel.reload.setAutoRaise(True)
            panel.reload.setStyleSheet("QToolButton { background: transparent; border: none; padding: 4px; }")
            panel.reload.connect("clicked()", lambda: self.load_ui() if self.pending is None else None)
            row = panel.applyContainer.layout()
            row.insertWidget(row.indexOf(panel.run), panel.reload)
            row.insertSpacing(row.indexOf(panel.run), 12)
        if input_section is not None and hasattr(panel, "applyContainer"):
            if panel.layout().indexOf(panel.applyContainer) >= 0:
                panel.layout().removeWidget(panel.applyContainer)
                input_section.layout().addRow(panel.applyContainer)
        if hasattr(panel, "input"):
            panel.input.noneEnabled = False
            if panel.input.currentNode() is None and panel.input.nodeCount > 0:
                panel.input.setCurrentNode(panel.input.nodeFromIndex(0))
            panel.input_changed()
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
            self.theme_popups()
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
                if hasattr(self.panel, "finish_processing"):
                    self.panel.finish_processing()
                self.panel.setEnabled(True)
                self.panel.status.text = str(error)
            slicer.util.errorDisplay(str(error))
        finally:
            if self.panel is not None and hasattr(self.panel, "finish_enhancement"):
                self.panel.finish_enhancement()
            if hasattr(self, "loading"):
                self.loading.hide()
                self.loadingTimer.stop()
                if self.panel is None:
                    self.status.text = "UI could not be loaded. Select another module, then return to " + NAME + " to retry."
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
        self.popupTimer.stop()
        self.loadingTimer.stop()
        self.timer.stop()
        self.pending = None
        self.token.text = ""
        self._api_token = ""
