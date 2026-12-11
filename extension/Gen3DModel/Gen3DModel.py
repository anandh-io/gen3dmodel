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
import vtk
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
<p>Built for CT processing and 3D segmentation in 3D Slicer, using the Core library and Skeleton library for anatomical segmentation. We acknowledge the developers and contributors of 3D Slicer and the open-source libraries used by this extension.</p>"""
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
        self.panel = None
        self.pending = None
        self.results = queue.Queue()
        self.healthResults = queue.Queue()
        self.healthPending = False
        self.authResults = queue.Queue()
        self.authPending = False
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
        version = qt.QLabel("v2.0")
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
        # Transport-level indicator: visible immediately while the API UI is
        # still being fetched, before the remote panel exists.
        self.loading = qt.QLabel("◌  Loading " + NAME + "…")
        self.loading.setAlignment(qt.Qt.AlignLeft | qt.Qt.AlignVCenter)
        self.loading.setContentsMargins(8, 4, 8, 4)
        self.loading.setStyleSheet("QLabel { color: #1769AA; background: #EAF3FF; border: 1px solid #9FC8EF; border-radius: 5px; padding: 4px 8px; font-size: 11px; font-weight: 600; }")
        self.layout.addWidget(self.loading)
        self.apiScroll = qt.QScrollArea()
        self.apiScroll.setWidgetResizable(True)
        self.apiScroll.setFrameShape(qt.QFrame.NoFrame)
        self.apiContent = qt.QWidget()
        self.apiContentLayout = qt.QVBoxLayout(self.apiContent)
        self.apiContentLayout.setContentsMargins(0, 0, 0, 0)
        self.apiContentLayout.setSpacing(0)
        self.apiScroll.setWidget(self.apiContent)
        self.layout.addWidget(self.apiScroll, 1)
        self.pipelineContentLayout = self.apiContentLayout
        self.acknowledgement = None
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
        qt.QTimer.singleShot(0, self._ensure_loaded)

    def _workflow_tab_changed(self, index):
        """Keep embedded tools synchronized when switching workflow tabs."""
        try:
            if index == 1:
                self._build_editor_page(getattr(self, "panel", None))
        except Exception:
            # Tab navigation must never interrupt the segmentation workflow.
            pass

    def _ensure_loaded(self):
        """Recover from module reloads where Slicer does not call enter()."""
        self.moduleActive = True
        self.refresh_ct_availability()

    def _build_editor_page(self, panel):
        """Embed Segment Editor and a tidy result/data hierarchy in one tab."""
        if not getattr(self, "editorBuilt", False):
            self.editorBuilt = True
            self.editorSplitter = qt.QSplitter(qt.Qt.Vertical)
            self.editorSplitter.setChildrenCollapsible(False)
            self.editorLayout.addWidget(self.editorSplitter, 1)

            self.editorPane = qt.QWidget()
            self.editorPaneLayout = qt.QVBoxLayout(self.editorPane)
            self.editorPaneLayout.setContentsMargins(0, 0, 0, 0)
            self.editorPaneLayout.setSpacing(4)
            editorHeading = qt.QLabel("Segment Editor")
            editorHeading.setStyleSheet("font-weight: 600; color: #344054; padding: 2px 0;")
            self.editorPaneLayout.addWidget(editorHeading)
            self.editorSplitter.addWidget(self.editorPane)

            self.editorResults = ctk.ctkCollapsibleButton()
            self.editorResults.text = "Results / Data hierarchy"
            self.editorResults.collapsed = False
            resultsLayout = qt.QVBoxLayout(self.editorResults)
            resultsLayout.setContentsMargins(4, 4, 4, 4)
            resultsLayout.setSpacing(3)
            self.editorTreeHint = qt.QLabel("Current scene results — right-click nodes for rename, delete and export actions.")
            self.editorTreeHint.wordWrap = True
            self.editorTreeHint.setStyleSheet("color: palette(mid); font-size: 10px;")
            resultsLayout.addWidget(self.editorTreeHint)
            try:
                self.editorDataTree = slicer.qMRMLSubjectHierarchyTreeView()
                self.editorDataTree.setMRMLScene(slicer.mrmlScene)
                self.editorDataTree.setContextMenuEnabled(True)
                self.editorDataTree.setMultiSelection(True)
                self.editorDataTree.visibilityColumnVisible = True
                self.editorDataTree.transformColumnVisible = True
                self.editorDataTree.idColumnVisible = False
                self.editorDataTree.setMinimumHeight(170)
                resultsLayout.addWidget(self.editorDataTree)
            except Exception as error:
                self.editorDataTree = None
                fallback = qt.QLabel("Data hierarchy is unavailable in this Slicer build.\n%s" % error)
                fallback.wordWrap = True
                resultsLayout.addWidget(fallback)
            self.editorSplitter.addWidget(self.editorResults)
            self.editorSplitter.setStretchFactor(0, 3)
            self.editorSplitter.setStretchFactor(1, 2)

        if getattr(self, "embeddedEditor", None) is None:
            try:
                self.embeddedEditor = slicer.qMRMLSegmentEditorWidget()
                self.embeddedEditor.setMRMLScene(slicer.mrmlScene)
                self.embeddedEditor.setMinimumHeight(320)
                self.editorPaneLayout.addWidget(self.embeddedEditor, 1)
            except Exception as error:
                self.embeddedEditor = None
                message = qt.QLabel("Segment Editor is unavailable in this Slicer build.\n%s" % error)
                message.wordWrap = True
                self.editorLayout.addWidget(message)
        if self.embeddedEditor is not None:
            try:
                segmentation = panel.segmentation_for_3d() if panel is not None else None
                ct = panel.input.currentNode() if panel is not None and hasattr(panel, "input") else None
                if segmentation is None or ct is None:
                    return
                self.embeddedEditor.setSegmentationNode(segmentation)
                try:
                    selected = self.embeddedEditor.segmentationNode()
                except Exception:
                    selected = segmentation
                if selected is segmentation:
                    self.embeddedEditor.setSourceVolumeNode(ct)
            except Exception:
                pass

    def _selected_export_segments(self, panel):
        segmentation = panel.segmentation_for_3d() if panel is not None else None
        if segmentation is None:
            return []
        names = []
        ids = self._segment_ids(segmentation)
        for segment_id in ids:
            segment = segmentation.GetSegmentation().GetSegment(segment_id)
            if segment is not None:
                names.append((segment.GetName(), segment_id))
        return names

    @staticmethod
    def _segment_ids(segmentation):
        array = vtk.vtkStringArray()
        segmentation.GetSegmentation().GetSegmentIDs(array)
        return [array.GetValue(i) for i in range(array.GetNumberOfValues())]

    def _build_export_page(self, panel):
        """Create lightweight Scene/STL/Dataset export controls."""
        if getattr(self, "exportBuilt", False):
            self.exportPanel = panel
            self._refresh_export_segments(panel)
            return
        self.exportBuilt = True
        self.exportPanel = panel
        heading = qt.QLabel("Export")
        heading.setStyleSheet("font-size: 16px; font-weight: bold;")
        self.exportLayout.addWidget(heading)
        hint = qt.QLabel("Choose an export type and select the destination before applying.")
        hint.wordWrap = True
        self.exportLayout.addWidget(hint)
        type_row = qt.QHBoxLayout()
        type_row.addWidget(qt.QLabel("Type"))
        self.exportType = qt.QComboBox()
        self.exportType.addItems(["Scene", "STLs", "Dataset"])
        type_row.addWidget(self.exportType, 1)
        self.exportLayout.addLayout(type_row)
        path_row = qt.QHBoxLayout()
        path_row.addWidget(qt.QLabel("Path"))
        saved_export_root = str(slicer.app.settings().value("Gen3DModel/ExportRoot", "")).strip()
        default_export_root = str(Path.home() / "Downloads")
        self.exportPath = qt.QLineEdit(saved_export_root or default_export_root)
        self.exportPath.setPlaceholderText("Select an export folder")
        path_row.addWidget(self.exportPath, 1)
        browse = qt.QPushButton("Select…")
        browse.connect("clicked()", self._select_export_path)
        path_row.addWidget(browse)
        self.exportLayout.addLayout(path_row)
        self.stlContainer = qt.QWidget()
        self.stlRow = qt.QHBoxLayout(self.stlContainer)
        self.stlRow.setContentsMargins(0, 0, 0, 0)
        self.stlRow.addWidget(qt.QLabel("Segments"))
        self.stlSelector = qt.QToolButton()
        self.stlSelector.setText("All visible segments")
        self.stlSelector.setPopupMode(qt.QToolButton.InstantPopup)
        self.stlSelector.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Fixed)
        self.stlMenu = qt.QMenu(self.stlSelector)
        self.stlChecks = {}
        self.stlSelector.setMenu(self.stlMenu)
        self.stlRow.addWidget(self.stlSelector, 1)
        self.exportLayout.addWidget(self.stlContainer)
        self.exportApply = qt.QPushButton("Apply")
        self.exportApply.setMinimumHeight(30)
        self.exportApply.setStyleSheet("QPushButton { background:#1976D2; color:white; font-weight:bold; border:none; border-radius:6px; } QPushButton:hover { background:#1565C0; }")
        self.exportApply.connect("clicked()", lambda: self._apply_export(self.exportPanel))
        self.exportLayout.addWidget(self.exportApply)
        self.exportLayout.addStretch(1)
        self.exportType.connect("currentIndexChanged(int)", self._export_type_changed)
        self._export_type_changed()
        self._refresh_export_segments(panel)

    def _select_export_path(self):
        selected = qt.QFileDialog.getExistingDirectory(self, "Select export folder", self.exportPath.text)
        if selected:
            self.exportPath.text = selected
            slicer.app.settings().setValue("Gen3DModel/ExportRoot", selected)

    def _export_type_changed(self):
        if hasattr(self, "stlContainer"):
            self.stlContainer.setEnabled(self.exportType.currentText == "STLs")

    def _refresh_export_segments(self, panel):
        if not hasattr(self, "stlMenu"):
            return
        for action in list(self.stlMenu.actions()):
            self.stlMenu.removeAction(action)
        self.stlChecks = {}
        all_box = qt.QCheckBox("All visible segments", self.stlMenu)
        all_box.checked = True
        all_action = qt.QWidgetAction(self.stlMenu)
        all_action.setDefaultWidget(all_box)
        self.stlMenu.addAction(all_action)
        self.stlChecks["__all__"] = all_box
        for name, segment_id in self._selected_export_segments(panel):
            box = qt.QCheckBox(name, self.stlMenu)
            box.checked = False
            action = qt.QWidgetAction(self.stlMenu)
            action.setDefaultWidget(box)
            self.stlMenu.addAction(action)
            self.stlChecks[segment_id] = box
            box.connect("toggled(bool)", lambda checked, sid=segment_id: self._stl_segment_toggled(sid, checked))
        all_box.connect("toggled(bool)", self._stl_all_toggled)

    def _stl_all_toggled(self, checked):
        if checked:
            for sid, box in self.stlChecks.items():
                if sid != "__all__":
                    box.blockSignals(True); box.checked = False; box.blockSignals(False)
            self.stlSelector.text = "All visible segments"

    def _stl_segment_toggled(self, sid, checked):
        if checked:
            self.stlChecks["__all__"].blockSignals(True)
            self.stlChecks["__all__"].checked = False
            self.stlChecks["__all__"].blockSignals(False)
        selected = [box.text for key, box in self.stlChecks.items() if key != "__all__" and box.checked]
        self.stlSelector.text = ", ".join(selected) if selected else "All visible segments"

    def _apply_export(self, panel):
        folder = self.exportPath.text.strip()
        if not folder:
            slicer.util.errorDisplay("Select an export folder first.", windowTitle=DISPLAY_NAME)
            return
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
            export_type = self.exportType.currentText
            if export_type == "Dataset":
                panel.export_folder = folder
                panel.export_dataset_dialog()
                return
            if export_type == "Scene":
                scene_name = "Gen3DModel_scene.mrb"
                slicer.util.saveScene(str(Path(folder) / scene_name))
                slicer.util.infoDisplay("Scene exported to:\n%s" % (Path(folder) / scene_name), windowTitle=DISPLAY_NAME)
                return
            segmentation = panel.segmentation_for_3d()
            if segmentation is None:
                raise RuntimeError("No completed segmentation is available for STL export.")
            selected = [sid for sid, box in self.stlChecks.items() if sid != "__all__" and box.checked]
            if not selected:
                selected = self._segment_ids(segmentation)
            out_dir = Path(folder) / "STLs"
            out_dir.mkdir(parents=True, exist_ok=True)
            logic = slicer.modules.segmentations.logic()
            try:
                ok = logic.ExportSegmentsClosedSurfaceRepresentationToFiles(str(out_dir), segmentation, selected, True, "")
            except TypeError:
                ok = logic.ExportSegmentsClosedSurfaceRepresentationToFiles(str(out_dir), segmentation, selected)
            if ok is False:
                raise RuntimeError("Slicer could not export the selected STL segments.")
            slicer.util.infoDisplay("STLs exported to:\n%s" % out_dir, windowTitle=DISPLAY_NAME)
        except Exception as error:
            slicer.util.errorDisplay(str(error), windowTitle=DISPLAY_NAME)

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
        if self.acknowledgement is not None:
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
                response = fetch(path, token, payload)
                results.put((True, response))
            except Exception as error:
                results.put((False, error))
        threading.Thread(target=work, daemon=True).start()

    def check_api_status(self, done):
        """Check the lightweight server version endpoint without blocking UI."""
        if self.healthPending:
            return
        self.healthPending = True
        status_url = BASE_URL + "/version"
        token = self.token.text.strip() if hasattr(self, "token") else ""
        def work():
            try:
                headers = {"Accept": "application/json"}
                if token:
                    headers["Authorization"] = "Bearer " + token
                request = Request(status_url, headers=headers)
                with build_opener(NoRedirect()).open(request, timeout=3) as response:
                    payload = json.loads(response.read(128 * 1024).decode("utf-8"))
                    if payload.get("api") != NAME:
                        raise RuntimeError("Unexpected API identity")
                self.healthResults.put((done, True, payload))
            except HTTPError as error:
                self.healthResults.put((done, False, error))
            except Exception as error:
                self.healthResults.put((done, False, error))
        threading.Thread(target=work, daemon=True).start()

    def verify_access_key(self, access_key, done):
        """Validate a team access key through the API without blocking Slicer."""
        if self.authPending:
            return
        self.authPending = True
        auth_url = BASE_URL + "/auth/verify"
        payload = json.dumps({"access_key": access_key}, allow_nan=False).encode("utf-8")
        def work():
            try:
                request = Request(auth_url, data=payload, headers={"Content-Type": "application/json", "Accept": "application/json"})
                with build_opener(NoRedirect()).open(request, timeout=10) as response:
                    value = json.loads(response.read(128 * 1024).decode("utf-8"))
                    verified = bool(isinstance(value, dict) and value.get("verified"))
                self.authResults.put((done, verified, value))
            except Exception as error:
                self.authResults.put((done, False, error))
        threading.Thread(target=work, daemon=True).start()

    def set_api_status(self, success):
        if not hasattr(self, "apiStatus"):
            return
        if success:
            self._header_status_offline = False
            self.apiStatus.visible = True
            self.apiStatusBlink.start()
            self.apiStatus.setStyleSheet("QLabel#Gen3DHeaderStatus { background: #22C55E; border: 1px solid #86EFAC; border-radius: 4px; }")
            self.apiStatus.setToolTip("API online")
        else:
            self._header_status_offline = True
            self.apiStatus.visible = True
            self.apiStatusBlink.start()
            self.apiStatus.setStyleSheet("QLabel#Gen3DHeaderStatus { background: #EF4444; border: 1px solid #FCA5A5; border-radius: 4px; }")
            self.apiStatus.setToolTip("API offline or unavailable")

    def _blink_header_status(self):
        if hasattr(self, "apiStatus"):
            self.apiStatus.visible = not self.apiStatus.visible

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
        panel = namespace["create_panel"](self)
        if self.panel is not None:
            self.panel.hide()
            self.pipelineContentLayout.removeWidget(self.panel)
            self.panel.deleteLater()
        self.panel = panel
        self.runButton = panel.run
        if hasattr(panel, "input"):
            panel.input.noneEnabled = False
            if panel.input.currentNode() is None and panel.input.nodeCount > 0:
                panel.input.setCurrentNode(panel.input.nodeFromIndex(0))
            panel.input_changed()
        # The API panel owns the complete workflow UI, including its tabs.
        self.pipelineContentLayout.addWidget(panel)
        if hasattr(panel, "update_3d_controls"):
            panel.update_3d_controls()
        self.status.text = "Connected. UI and settings loaded."
        self.loadingTimer.stop()
        self.loading.hide()
        self.status.hide()
        self.runButton.enabled = True
        self.refresh_ct_availability()

    def poll(self):
        if getattr(self, "moduleActive", False):
            self.theme_popups()
            self.refresh_ct_availability()
        try:
            while True:
                callback, success, value = self.authResults.get_nowait()
                self.authPending = False
                callback(success, value)
        except queue.Empty:
            pass
        try:
            while True:
                callback, success, value = self.healthResults.get_nowait()
                self.healthPending = False
                callback(success, value)
        except queue.Empty:
            pass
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
            if self.panel is None:
                self.loading.hide()
                self.loadingTimer.stop()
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
