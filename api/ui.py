"""Server-owned Slicer panel. METADATA is supplied by GET /ui."""
import json
import time
import importlib.util
import sys
from pathlib import Path
import qt
import ctk
import slicer
import vtk
from urllib.parse import urlencode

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
    border: 1px solid palette(mid); border-radius: 6px; background: #FFFFFF; color: #243447; }
QSpinBox QLineEdit, QDoubleSpinBox QLineEdit { background: #FFFFFF; border: none; color: #243447; }
QSpinBox:hover, QDoubleSpinBox:hover { border-color: #6EA8E6; }
QSpinBox:focus, QDoubleSpinBox:focus { border: 1px solid #1976D2; }
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border; width: 24px; border: none; border-left: 1px solid #C5D4E8; background: #E7EEFA; }
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-position: top right; height: 13px;
    border-top-right-radius: 5px; border-bottom: 1px solid #E7EEFA; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-position: bottom right; height: 13px;
    border-bottom-right-radius: 5px; border-top: 1px solid #E7EEFA; }
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover { background: #D3E4FA; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    width: 8px; height: 8px; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url("GEN3D_UP_ARROW_PATH"); }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url("GEN3D_DOWN_ARROW_PATH"); }
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {
    background: #DCEBFA; }
ctkCollapsibleButton { background: transparent; border: none; border-top: 1px solid palette(mid);
    border-radius: 0px; padding: 7px 0px 4px 0px; margin-top: 4px; font-weight: bold; }
QGroupBox { border: none; border-top: 2px solid palette(mid); border-radius: 0px; margin-top: 12px; padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 9px; padding: 0 5px; font-weight: bold; }
QTableView { border: 1px solid palette(mid); border-radius: 6px; gridline-color: palette(midlight); }
QCheckBox { spacing: 7px; min-height: 22px; font-weight: normal; }
QLabel#PageHeading { color: #344054; font-size: 14px; font-weight: 600; padding: 2px 0 4px 0; }
QLabel#AcknowledgementText { color: #344054; font-size: 11px; padding: 7px 8px 9px 8px; }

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
_up_arrow_file = _UIPath(_ui_tempfile.gettempdir()) / "gen3dmodel-spin-up-v1.svg"
_up_arrow_file.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8" viewBox="0 0 8 8"><path d="M1 6 L4 2 L7 6 Z" fill="#1976D2"/></svg>', encoding="utf-8")
_down_arrow_file = _UIPath(_ui_tempfile.gettempdir()) / "gen3dmodel-spin-down-v1.svg"
_down_arrow_file.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8" viewBox="0 0 8 8"><path d="M1 2 L4 6 L7 2 Z" fill="#1976D2"/></svg>', encoding="utf-8")
UI_STYLE = UI_STYLE.replace("GEN3D_ARROW_PATH", _arrow_file.as_posix())
UI_STYLE = UI_STYLE.replace("GEN3D_UP_ARROW_PATH", _up_arrow_file.as_posix())
UI_STYLE = UI_STYLE.replace("GEN3D_DOWN_ARROW_PATH", _down_arrow_file.as_posix())
UI_STYLE += "\nQLabel#VolumeInfo { background: #F0F1F3; border: none; border-radius: 4px; color: #30343B; padding: 5px 7px; font-size: 11px; font-weight: normal; }\n"

ACKNOWLEDGEMENT_TEXT = """<p style='margin:2px 0 8px 0;'><b>%s</b> - Developed by Anandh S, IIT Madras.</p>
<p style='margin:0;'>Built for CT processing and 3D segmentation in 3D Slicer, using the Core library and Skeleton library for anatomical segmentation. We acknowledge the developers and contributors of 3D Slicer and the open-source libraries used by this extension.</p>"""
ACKNOWLEDGEMENT_TEXT = ACKNOWLEDGEMENT_TEXT % DISPLAY_NAME

NUMERIC_RANGES = {
    "HU_MIN": (-2000, 1000, 1),
    "POSTERIOR_CUT_DEPTH_MM": (0, 500, 1),
    "AUTO_V2_JOINT_SMOOTHING": (0, 1, 0.1),
    "AUTO_V2_DISPLAY_SMOOTHING": (0, 1, 0.1),
    "HOLLOW_THICKNESS_MM": (0.1, 30, 0.1),
    "OPENING_MM": (0, 30, 0.1),
    "CLOSING_MM": (0, 30, 0.1),
    "GAUSSIAN_SIGMA_MM": (0, 20, 0.1),
    "SKIN_LAYER_VOXELS": (1, 10, 1),
    "SKIN_OPENING_CLOSE_RADIUS_MM": (0, 30, 0.1),
    "BONE_SMOOTHING_KERNEL_MM": (0, 20, 0.1),
    "AIR_LATERAL_MARGIN_MM": (0, 50, 0.1),
    "AIR_MAX_LATERAL_DISTANCE_MM": (1, 500, 1),
    "AIR_PADDING_MM": (0, 50, 0.1),
    "AIR_LENGTH_FROM_TOP_MM": (0, 600, 1),
    "AIR_MAX_HU": (-2000, 500, 1),
    "AIR_OPENING_CLOSE_MM": (0, 50, 0.1),
    "AIR_MIN_ISLAND_VOXELS": (0, 1000000000, 1),
    "MIN_ISLAND_VOXELS": (0, 100000000, 100),
}


class TrimmedDoubleSpinBox(qt.QDoubleSpinBox):
    """Double spinbox that keeps precision but omits cosmetic trailing zeros."""
    def textFromValue(self, value):
        text = ("%.6f" % float(value)).rstrip("0").rstrip(".")
        return text if text not in ("", "-0") else "0"


class TaskSelector(qt.QToolButton):
    def __init__(self, values):
        super().__init__()
        self.order = ("body", "gtv", "bone", "tissues", "air")
        self.active_order = tuple(name for name in self.order if name != "gtv")
        self.gtv_source_key = None
        self.setPopupMode(qt.QToolButton.MenuButtonPopup)
        self.setToolButtonStyle(qt.Qt.ToolButtonTextOnly)
        self.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Fixed)
        self.setMinimumWidth(0)
        self.setStyleSheet("""
            QToolButton { min-height: 22px; padding: 1px 26px 1px 6px;
                border: 1px solid palette(mid); border-radius: 5px;
                background: palette(base); color: palette(text); text-align: left; }
            QToolButton:hover, QToolButton:focus { border-color: #1976D2; }
            QToolButton::menu-button { subcontrol-origin: padding; subcontrol-position: top right;
                width: 23px; border: none; border-left: 1px solid palette(midlight);
                background: palette(alternate-base); border-top-right-radius: 5px; border-bottom-right-radius: 5px; }
            QToolButton::menu-arrow { image: url("GEN3D_ARROW_PATH"); width: 12px; height: 8px; border: none; }
        """.replace("GEN3D_ARROW_PATH", _arrow_file.as_posix()))
        self.connect("clicked()", self.showMenu)
        self.taskMenu = qt.QMenu(self)
        self.taskMenu.setStyleSheet("""
            QMenu { background: palette(base); border: 1px solid palette(mid); padding: 2px; }
            QCheckBox { min-height: 22px; padding: 1px 6px; font-size: 12px; }
            QCheckBox:hover { background: #1976D2; color: white; }
        """)
        self.checks = {}
        self.task_actions = {}
        for name in ("all",) + self.order:
            check = qt.QCheckBox("All" if name == "all" else name.title(), self.taskMenu)
            action = qt.QWidgetAction(self.taskMenu)
            action.setDefaultWidget(check)
            self.taskMenu.addAction(action)
            self.task_actions[name] = action
            self.checks[name] = check
            check.connect("toggled(bool)", lambda checked, task=name: self.changed(task, checked))
        self.setMenu(self.taskMenu)
        self.task_actions["gtv"].setVisible(False)
        self.set_tasks(values)

    def selected_tasks(self):
        return [name for name in self.active_order if self.checks[name].checked]

    def set_gtv_source(self, source):
        key = (source[0].GetID(), source[1], source[2]) if source else None
        if key == self.gtv_source_key:
            return
        values = self.selected_tasks()
        was_all = self.checks["all"].checked
        self.gtv_source_key = key
        self.active_order = self.order if source else tuple(name for name in self.order if name != "gtv")
        self.task_actions["gtv"].setVisible(source is not None)
        if source:
            self.checks["gtv"].setText(source[2])
            if was_all:
                values.append("gtv")
        self.set_tasks(values)

    def set_tasks(self, values):
        for name in self.order:
            check = self.checks[name]
            blocked = check.blockSignals(True)
            check.checked = name in values
            check.blockSignals(blocked)
        self.changed("refresh", False)

    def changed(self, name, checked):
        if name == "all":
            self.set_tasks(list(self.active_order) if checked else [])
            return
        values = self.selected_tasks()
        blocked = self.checks["all"].blockSignals(True)
        self.checks["all"].checked = len(values) == len(self.active_order)
        self.checks["all"].blockSignals(blocked)
        self.setText("All tasks" if len(values) == len(self.active_order) else ", ".join(self.checks[item].text for item in values) or "Select tasks…")
        self.setToolTip("Order: Body → optional GTV → Bone and specialist structures → tissues → Air")


class Panel(qt.QWidget):
    def __init__(self, host):
        super().__init__()
        self.setStyleSheet(UI_STYLE)
        self.host = host
        self.fields = {}
        self.requested = None
        root_layout = qt.QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(6)
        self.loadingStatus = qt.QLabel("◐  Loading…")
        self.loadingStatus.setObjectName("LoadingStatus")
        self.loadingStatus.setAlignment(qt.Qt.AlignLeft | qt.Qt.AlignVCenter)
        self.loadingStatus.setStyleSheet("QLabel#LoadingStatus { color: #1769AA; background: #EAF3FF; border: 1px solid #9FC8EF; border-radius: 5px; padding: 4px 8px; font-weight: 600; }")
        status_row = qt.QWidget()
        status_layout = qt.QHBoxLayout(status_row)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(5)
        self.statusRow = status_row
        self.apiStatus = qt.QLabel()
        self.apiStatus.setObjectName("Gen3DApiStatus")
        self.apiStatus.setFixedSize(12, 12)
        self.apiStatus.setStyleSheet("QLabel#Gen3DApiStatus { background: #22C55E; border: 1px solid #86EFAC; border-radius: 6px; }")
        self.apiStatus.setAlignment(qt.Qt.AlignCenter)
        self.apiStatus.setToolTip("Checking API connection…")
        status_layout.addWidget(self.loadingStatus, 1)
        root_layout.addWidget(status_row)
        self.apiStatusBlink = qt.QTimer(self)
        self.apiStatusBlink.setInterval(500)
        self.apiStatusBlink.connect("timeout()", self._blink_api_status)
        self.apiStatusTimer = qt.QTimer(self)
        self.apiStatusTimer.setInterval(15000)
        self.apiStatusTimer.connect("timeout()", self._check_api_status)
        self.apiStatusTimer.start()
        self._api_status_offline = False
        self._api_last_success = False
        self._access_verified = False
        self._team_logged_in = False
        self._stored_access_key = str(slicer.app.settings().value("Gen3DModel/TeamAccessKey", "") or "")
        print("Gen3DModel API status monitor: started; interval=15 s; endpoint=/version", flush=True)
        qt.QTimer.singleShot(0, self._check_api_status)
        self.tabs = qt.QTabWidget()
        self.tabs.setObjectName("Gen3DWorkflowTabs")
        self.tabs.setDocumentMode(False)
        self.tabs.setTabPosition(qt.QTabWidget.North)
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Maximum)
        self.tabs.setStyleSheet("""
            QTabWidget#Gen3DWorkflowTabs { background: transparent; border: 0; }
            QTabWidget#Gen3DWorkflowTabs::pane { background: palette(base);
                border: 1px solid palette(midlight); border-top: 1px solid #cbd3dc;
                border-bottom-left-radius: 6px; border-bottom-right-radius: 6px; }
            QTabWidget#Gen3DWorkflowTabs QTabBar::tab { min-width: 76px; min-height: 27px;
                margin: 4px 3px 0 0; padding: 0 13px; color: #344054;
                background: #f4f6f8; border: 1px solid #d6dce3; border-bottom: 0;
                border-top-left-radius: 7px; border-top-right-radius: 7px; font-weight: 600; }
            QTabWidget#Gen3DWorkflowTabs QTabBar::tab:hover { color: #1769aa;
                background: #eaf3ff; border-color: #9fc8ef; }
            QTabWidget#Gen3DWorkflowTabs QTabBar::tab:selected { color: white;
                background: #1976d2; border-color: #1976d2; border-bottom-color: palette(base);
                margin-bottom: -1px; }
            QTabWidget#Gen3DWorkflowTabs QTabBar::tab:!selected { margin-top: 7px; }
        """)
        root_layout.addWidget(self.tabs, 0)
        self.pipelinePage = qt.QWidget()
        layout = qt.QVBoxLayout(self.pipelinePage)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.tabs.addTab(self.pipelinePage, "Pipeline")
        self.groups = {}

        acknowledgement = ctk.ctkCollapsibleButton()
        acknowledgement.text = "Acknowledgement"
        acknowledgement.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Maximum)
        acknowledgement.collapsed = False
        acknowledgement.setStyleSheet("ctkCollapsibleButton { border-top: none; margin-top: 0px; padding-top: 4px; }")
        acknowledgement_label = qt.QLabel(ACKNOWLEDGEMENT_TEXT)
        acknowledgement_label.wordWrap = True
        acknowledgement_label.setObjectName("AcknowledgementText")
        acknowledgement_label.setMargin(2)
        qt.QVBoxLayout(acknowledgement).addWidget(acknowledgement_label)
        acknowledgement.collapsed = True
        layout.addWidget(acknowledgement)
        layout.setAlignment(qt.Qt.AlignTop)

        def group(title):
            box = ctk.ctkCollapsibleButton()
            box.text = title
            box.collapsed = False
            box.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Maximum)
            box.setStyleSheet("ctkCollapsibleButton { border-top: 1px solid palette(mid); padding-top: 7px; margin-top: 4px; }")
            layout.addWidget(box)
            self.groups[title] = box
            form = qt.QFormLayout(box)
            form.setContentsMargins(8, 6, 8, 6)
            form.setVerticalSpacing(5)
            form.setHorizontalSpacing(8)
            form.setFieldGrowthPolicy(qt.QFormLayout.AllNonFixedFieldsGrow)
            form.setLabelAlignment(qt.Qt.AlignLeft)
            form.setRowWrapPolicy(qt.QFormLayout.WrapLongRows)
            return form

        input_section_form = group("Input and operation")
        input_columns = qt.QWidget()
        input_columns_layout = qt.QHBoxLayout(input_columns)
        input_columns_layout.setContentsMargins(0, 0, 0, 0)
        input_columns_layout.setSpacing(12)
        input_controls = qt.QWidget()
        input_form = qt.QFormLayout(input_controls)
        input_form.setContentsMargins(0, 0, 0, 0)
        input_form.setFieldGrowthPolicy(qt.QFormLayout.AllNonFixedFieldsGrow)
        input_form.setRowWrapPolicy(qt.QFormLayout.WrapLongRows)
        input_columns_layout.addWidget(input_controls, 1)
        input_section_form.addRow(input_columns)
        self.input = slicer.qMRMLNodeComboBox()
        self.input.nodeTypes = ["vtkMRMLScalarVolumeNode"]
        self.input.noneEnabled = False
        self.input.addEnabled = False
        self.input.removeEnabled = False
        self.input.setMRMLScene(slicer.mrmlScene)
        input_form.addRow("CT volume", self.input)
        self.inputInfo = qt.QLabel("Select the CT to process.")
        self.inputInfo.wordWrap = True
        self.inputInfo.setObjectName("VolumeInfo")
        self.input.connect("currentNodeChanged(vtkMRMLNode*)", self.input_changed)

        operation_form = input_form
        self.operation = qt.QComboBox()
        self.operation.addItems(["Segmentation / 3D model", "CT enhancement"])
        operation_form.addRow("Workflow", self.operation)

        self.run = qt.QPushButton("Apply")
        self.run.connect("clicked()", self.run_selected)
        self.run.setFixedSize(112, 30)
        self.run.setStyleSheet("""
            QPushButton { background-color: #1976D2; color: white;
                border: none; border-radius: 7px; font-weight: bold; }
            QPushButton:hover { background-color: #1565C0; }
            QPushButton:pressed { background-color: #0D47A1; }
            QPushButton:disabled { background-color: #A8B5C2; color: #EDF0F3; }
        """)
        self.applyContainer = qt.QWidget()
        apply_layout = qt.QVBoxLayout(self.applyContainer)
        apply_layout.setContentsMargins(0, 0, 0, 0)
        apply_layout.setSpacing(6)
        # Keep connectivity private until the user verifies an access key.
        # Login plus a successful API check are required before Online appears.
        self.apiStatusButton = qt.QPushButton("Offline")
        self.apiStatusButton.setEnabled(False)
        self.apiStatusButton.setFixedSize(112, 24)
        self.apiStatusButton.setStyleSheet("QPushButton#Gen3DApiStatusButton, QPushButton#Gen3DApiStatusButton:disabled { background: #EF4444; color: white; border: none; border-radius: 6px; font-weight: 600; }")
        self.apiStatusButton.setObjectName("Gen3DApiStatusButton")
        self.apiStatusButton.visible = False
        apply_layout.addWidget(self.apiStatusButton)
        self.reload = qt.QPushButton()
        self.reload.setIcon(self.style().standardIcon(qt.QStyle.SP_BrowserReload))
        self.reload.setToolTip("Reload UI from the API")
        self.reload.setAccessibleName("Reload UI")
        self.reload.setText("Reload")
        self.reload.setIconSize(qt.QSize(14, 14))
        self.reload.setFixedSize(112, 30)
        action_style = """
            QPushButton { background: palette(button); color: palette(button-text);
                border: 1px solid palette(mid); border-radius: 6px; padding: 3px; }
            QPushButton:hover { border-color: #1976D2; }
            QPushButton:checked { background: #1976D2; color: white; border-color: #1976D2; }
            QPushButton:disabled { color: palette(mid); background: palette(button); }
        """
        self.reload.setStyleSheet(action_style)
        self.reload.connect("clicked()", self.reload_ui)
        self.reloadFrame = 0
        self.reloadTimer = qt.QTimer(self)
        self.reloadTimer.setInterval(180)
        self.reloadTimer.connect("timeout()", self._animate_reload)
        self._set_reload_done()
        apply_layout.addWidget(self.reload)
        apply_layout.addWidget(self.run)
        self.show3D = qt.QPushButton()
        self.show3D.setIcon(slicer.modules.models.icon)
        self.show3D.setToolTip("Show segmentation in 3D")
        self.show3D.setAccessibleName("Show 3D")
        self.show3D.setText("Show 3D")
        self.show3D.setIconSize(qt.QSize(14, 14))
        self.show3D.setFixedSize(112, 30)
        self.show3D.setCheckable(True)
        self.show3D.setStyleSheet(action_style)
        self.show3D.connect("clicked()", self.toggle_3d)
        apply_layout.addWidget(self.show3D)
        input_columns_layout.addWidget(self.applyContainer, 0, qt.Qt.AlignTop)
        settings_section_form = group("Settings")
        settings_columns = qt.QWidget()
        settings_columns_layout = qt.QHBoxLayout(settings_columns)
        settings_columns_layout.setContentsMargins(0, 0, 0, 0)
        settings_columns_layout.setSpacing(12)
        buttons = qt.QWidget()
        settings_controls = qt.QWidget()
        settings_form = qt.QFormLayout(settings_controls)
        settings_form.setContentsMargins(0, 0, 0, 0)
        settings_form.setFieldGrowthPolicy(qt.QFormLayout.AllNonFixedFieldsGrow)
        settings_form.setRowWrapPolicy(qt.QFormLayout.WrapLongRows)
        settings_columns_layout.addWidget(settings_controls, 1)
        settings_columns_layout.addWidget(buttons, 0, qt.Qt.AlignTop)
        settings_section_form.addRow(settings_columns)
        self.basicRows = {}
        self.rangeSliders = {}
        advanced_form = group("Advanced settings")
        self.groups["Advanced settings"].collapsed = False
        labels = {"target": "Reference CT", "speed": "Processing quality",
                  "HU_MIN": "HU min", "POSTERIOR_CUT_DEPTH_MM": "Posterior cut (mm)",
                  "AUTO_V2_JOINT_SMOOTHING": "Joint smoothing",
                  "AUTO_V2_DISPLAY_SMOOTHING": "3D smoothing",
                  "HOLLOW_THICKNESS_MM": "Shell thickness (mm)",
                  "OPENING_MM": "Opening (mm)", "CLOSING_MM": "Closing (mm)",
                  "GAUSSIAN_SIGMA_MM": "Gaussian (mm)", "SKIN_LAYER_VOXELS": "Skin layers",
                  "SKIN_OPENING_CLOSE_RADIUS_MM": "Skin close (mm)",
                  "BONE_TOOL": "Bone tool",
                  "BONE_TOTALSEG_DEVICE": "Inference device",
                  "BONE_SMOOTHING_KERNEL_MM": "Bone smooth (mm)",
                  "BONE_POSTERIOR_CUT_RAS_Y_MM": "Bone cut (RAS Y)",
                  "AIR_LATERAL_MARGIN_MM": "Lateral margin (mm)",
                  "AIR_MAX_LATERAL_DISTANCE_MM": "Air corridor half-width (mm)",
                  "AIR_PADDING_MM": "Air padding (mm)",
                  "AIR_LENGTH_FROM_TOP_MM": "Air length (mm)",
                  "AIR_MAX_HU": "Air max HU", "AIR_OPENING_CLOSE_MM": "Air close (mm)",
                  "AIR_MIN_ISLAND_VOXELS": "Min air island", "MIN_ISLAND_VOXELS": "Common min island",
                  "TS_CPU_ONLY": "CPU only",
                  "outer_body": "Outer body", "higher_order_resampling": "Higher-order resampling"}
        choices = {"target": ["Original CT", "Original CT (2.5 alias)", "1 mm interpolated", "0.5 mm interpolated"],
                   "speed": ["Normal", "Fast", "Fastest"],
                   "outer_body": ["Auto-v1", "Auto-v2", "Model-v1"],
                   "BONE_TOOL": ["Skeleton library", "Core library"]}
        self.advancedRows = []
        self.configRows = {}
        section_forms = {}
        for name, field in METADATA["configuration_schema"]["properties"].items():
            value = field["default"]
            if name == "tasks":
                control = TaskSelector(value)
            elif "enum" in field:
                control = qt.QComboBox()
                for item in choices.get(name, [str(v) for v in field["enum"]]):
                    control.addItem(item)
                default_index = field["enum"].index(value)
                # Auto-v2 is the recommended default for new sessions. Users
                # can still switch to Auto-v1 or Model-v1 before applying.
                if name == "outer_body" and 2 in field["enum"]:
                    default_index = field["enum"].index(2)
                control.currentIndex = default_index
            elif field["type"] == "boolean":
                control = qt.QCheckBox()
                control.checked = value
            elif ("number" in (field["type"] if isinstance(field["type"], list) else [field["type"]])
                  or field["type"] == "integer") and not isinstance(field["type"], list):
                minimum, maximum, step = NUMERIC_RANGES.get(
                    name, (-1000000, 1000000, 1 if field["type"] == "integer" else 0.1)
                )
                if field["type"] == "integer":
                    control = qt.QSpinBox()
                    control.setRange(int(minimum), int(maximum))
                    control.setSingleStep(int(step))
                    control.setValue(int(value))
                else:
                    control = TrimmedDoubleSpinBox()
                    control.setRange(float(minimum), float(maximum))
                    control.setSingleStep(float(step))
                    control.setDecimals(6)
                    control.setValue(float(value))
                    self._trim_numeric_decimals(control, value)
                control.setButtonSymbols(qt.QAbstractSpinBox.UpDownArrows)
                editor = control.lineEdit()
                if editor is not None:
                    editor.setStyleSheet("QLineEdit { background: #FFFFFF; border: none; color: #243447; }")
                control.setToolTip("Range: %s to %s; step %s" % (minimum, maximum, step))
            else:
                control = qt.QLineEdit(value if field["type"] == "string" else json.dumps(value))
                if isinstance(field["type"], list) and "null" in field["type"]:
                    control.setPlaceholderText("null = disabled")
            control.toolTip = field.get("description", "")
            control.setMinimumWidth(0)
            control.enabled = not field.get("deprecated", False)
            self.fields[name] = control
            if field["x-ui"]["advanced"]:
                section = field["x-ui"]["section"]
                if section == "skin":
                    section = "body"
                if section not in section_forms:
                    box = qt.QGroupBox("Body settings" if section == "body" else section.replace("_", " ").title())
                    form = qt.QFormLayout(box)
                    form.setFieldGrowthPolicy(qt.QFormLayout.AllNonFixedFieldsGrow)
                    advanced_form.addRow(box)
                    section_forms[section] = form
                form = section_forms[section]
            else:
                form = input_form if name == "tasks" else settings_form
            label = qt.QLabel(labels.get(name, field["title"]))
            label.wordWrap = True
            if name == "higher_order_resampling":
                control.setText("Higher-order resampling")
                form.addRow(control)
                label.deleteLater()
            elif name == "tasks":
                task_field = qt.QWidget()
                task_field.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Fixed)
                task_layout = qt.QHBoxLayout(task_field)
                task_layout.setContentsMargins(0, 0, 0, 0)
                task_layout.addWidget(control, 1)
                form.addRow(label, task_field)
            elif not self._is_numeric_field(name):
                form.addRow(label, control)
            row_control = control
            if self._is_numeric_field(name):
                minimum, maximum, _step = NUMERIC_RANGES.get(
                    name, (-1000000, 1000000, 1 if field["type"] == "integer" else 0.1)
                )
                range_row = qt.QWidget()
                range_layout = qt.QHBoxLayout(range_row)
                range_layout.setContentsMargins(0, 0, 0, 0)
                range_layout.setSpacing(6)
                slider = qt.QSlider(qt.Qt.Horizontal)
                slider.setRange(0, 1000)
                slider.setValue(self._slider_position(self._get_field_value(name), minimum, maximum, step))
                slider.setToolTip("Drag to adjust; enter an exact value in the box.")
                range_layout.addWidget(slider, 1)
                control.setMinimumWidth(96)
                range_layout.addWidget(control)
                row_control = range_row
                self.rangeSliders[name] = (slider, minimum, maximum, step)
                slider.connect("valueChanged(int)", lambda position, key=name: self._slider_changed(key, position))
                signal = "valueChanged(int)" if field["type"] == "integer" else "valueChanged(double)"
                control.connect(signal, lambda value, key=name: self._control_changed(key, value))
                form.addRow(label, row_control)
            if field["x-ui"]["advanced"]:
                self.configRows[name] = (label, row_control)
            if not field["x-ui"]["advanced"]:
                self.basicRows[name] = ((control,) if name == "higher_order_resampling"
                                        else (label, task_field) if name == "tasks" else (label, row_control))
        input_form.addRow(self.inputInfo)
        button_layout = qt.QVBoxLayout(buttons)
        button_layout.setContentsMargins(0, 0, 0, 0)
        self.dependenciesButton = qt.QPushButton("Check deps")
        self.dependenciesButton.setFixedSize(130, 30)
        self.dependenciesButton.toolTip = "Check Core library, Skeleton library and runtime dependencies"
        self.dependenciesButton.connect("clicked()", self.check_dependencies)
        button_layout.addWidget(self.dependenciesButton)
        for title, callback in [("Reset defaults", self.reset), ("Save…", self.save_configuration),
                                ("Load…", self.load_configuration)]:
            button = qt.QPushButton(title)
            button.setFixedSize(100, 30)
            button.connect("clicked()", callback)
            button_layout.addWidget(button)
        usage_section = ctk.ctkCollapsibleButton()
        usage_section.text = "License & Team Usage"
        usage_section.collapsed = True
        usage_section.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Maximum)
        usage_section.setStyleSheet("ctkCollapsibleButton { border-top: 1px solid palette(mid); padding-top: 7px; margin-top: 4px; }")
        usage_form = qt.QFormLayout(usage_section)
        usage_form.setContentsMargins(8, 6, 8, 6)
        usage_form.setVerticalSpacing(5)
        self.usageSecret = qt.QLineEdit()
        self.usageSecret.setPlaceholderText("Enter access key")
        self.usageSecret.setEchoMode(qt.QLineEdit.Password)
        self.usageSecret.setText(self._stored_access_key)
        self.usageSecret.setStyleSheet("QLineEdit { min-height: 22px; padding: 1px 7px; border: 1px solid #AAB4C0; border-radius: 6px; background: #FFFFFF; color: #243447; } QLineEdit:focus { border: 1px solid #1976D2; }")
        usage_key_row = qt.QWidget()
        usage_key_layout = qt.QHBoxLayout(usage_key_row)
        usage_key_layout.setContentsMargins(0, 0, 0, 0)
        usage_key_layout.setSpacing(5)
        usage_key_layout.addWidget(self.usageSecret, 1)
        self.usageVerify = qt.QPushButton("Verify")
        self.usageVerify.setFixedWidth(78)
        self.usageVerify.setStyleSheet("QPushButton { min-height: 24px; border: 1px solid #AAB4C0; border-radius: 6px; background: palette(button); color: palette(button-text); padding: 2px 8px; } QPushButton:hover { border-color: #1976D2; }")
        self.usageVerify.connect("clicked()", self._verify_access_key)
        usage_key_layout.addWidget(self.usageVerify)
        self.usageVerified = qt.QLabel("✓")
        self.usageVerified.setToolTip("Access key verified")
        self.usageVerified.setAlignment(qt.Qt.AlignCenter)
        self.usageVerified.setFixedSize(24, 24)
        self.usageVerified.setStyleSheet("QLabel { color: #16A34A; font-size: 18px; font-weight: bold; }")
        self.usageVerified.visible = False
        usage_key_layout.addWidget(self.usageVerified)
        self.usageEdit = qt.QToolButton()
        self.usageEdit.setText("✎")
        self.usageEdit.setToolTip("Edit saved access key")
        self.usageEdit.setFixedSize(28, 26)
        self.usageEdit.visible = False
        self.usageEdit.connect("clicked()", self._edit_access_key)
        usage_key_layout.addWidget(self.usageEdit)
        usage_form.addRow("Access Key", usage_key_row)

        usage_action_row = qt.QWidget()
        usage_action_layout = qt.QHBoxLayout(usage_action_row)
        usage_action_layout.setContentsMargins(0, 0, 0, 0)
        usage_action_layout.setSpacing(5)
        self.usageLogin = qt.QPushButton("Login")
        self.usageLogin.setFixedWidth(78)
        self.usageLogin.enabled = False
        self.usageLogin.visible = False
        self.usageLogin.connect("clicked()", self._login_team)
        self.usageLogout = qt.QPushButton("Logout")
        self.usageLogout.setFixedWidth(78)
        self.usageLogout.enabled = False
        self.usageLogout.visible = False
        self.usageLogout.connect("clicked()", self._logout_team)
        usage_action_layout.addWidget(self.usageLogin)
        usage_action_layout.addWidget(self.usageLogout)
        usage_action_layout.addStretch(1)
        usage_form.addRow(usage_action_row)
        self.usageStatus = qt.QLabel("")
        self.usageStatus.setObjectName("SectionHint")
        self.usageStatus.wordWrap = True
        self.usageStatus.visible = False
        usage_form.addRow(self.usageStatus)
        self._access_verified = False
        self.usageEdit.enabled = False
        self.usageEdit.visible = False
        self.usageVerify.visible = True
        self.usageVerify.enabled = True
        self.usageVerified.visible = False
        self.apiStatusButton.visible = False
        self.usageLogin.visible = False
        self.usageLogout.visible = False
        layout.addWidget(usage_section)
        results_form = group("Results")
        self.status = qt.QLabel("Ready. Select an input CT and review the settings.")
        self.status.wordWrap = True
        self.status.setObjectName("ResultStatus")
        self.status.setTextFormat(qt.Qt.PlainText)
        results_form.addRow(self.status)
        self.showResults = qt.QPushButton("Show output")
        self.showResults.enabled = False
        self.showResults.connect("clicked()", self.show_output)
        results_form.addRow(self.showResults)
        self.opacity = ctk.ctkSliderWidget()
        self.opacity.minimum = 0.0
        self.opacity.maximum = 1.0
        self.opacity.singleStep = 0.01
        self.opacity.decimals = 2
        self.opacity.toolTip = "Adjust the segmentation's opacity in the 3D view."
        self.opacity.connect("valueChanged(double)", self.set_3d_opacity)
        self.opacityLabel = qt.QLabel("3D opacity")
        results_form.addRow(self.opacityLabel, self.opacity)
        self.restoreSurface = qt.QPushButton("Restore smooth 3D display")
        self.restoreSurface.toolTip = "Rebuild the 3D surface from the existing labelmaps using Slicer's default surface smoothing."
        self.restoreSurface.connect("clicked()", self.restore_surface)
        results_form.addRow(self.restoreSurface)
        self.dataTree = slicer.qMRMLSubjectHierarchyTreeView()
        self.dataTree.setMRMLScene(slicer.mrmlScene)
        self.dataTree.setContextMenuEnabled(True)
        self.dataTree.setMultiSelection(True)
        # PythonQt exposes these C++ setters through Qt properties.
        self.dataTree.visibilityColumnVisible = True
        self.dataTree.transformColumnVisible = True
        self.dataTree.idColumnVisible = False
        self.dataTree.setMinimumHeight(240)
        self.dataTree.setToolTip("Right-click an item for Data module actions, including rename, delete and available export options.")
        results_form.addRow(self.dataTree)
        self.saveData = qt.QPushButton("Save / export data…")
        self.saveData.connect("clicked()", lambda: slicer.util.openSaveDataDialog())
        results_form.addRow(self.saveData)
        self.exportDataset = qt.QPushButton("Export Dataset")
        self.exportDataset.setStyleSheet("""
            QPushButton { background-color: #1976D2; color: white;
                border: none; border-radius: 7px; font-weight: bold; }
            QPushButton:hover { background-color: #1565C0; }
            QPushButton:pressed { background-color: #0D47A1; }
            QPushButton:disabled { background-color: #A8B5C2; color: #EDF0F3; }
        """)
        self.exportDataset.connect("clicked()", self.export_dataset_dialog)
        results_form.addRow(self.exportDataset)
        # Results and hierarchy are presented in the dedicated Editor tab.
        self.groups["Results"].visible = False
        self.output = None
        self.update_3d_controls()
        self.opacityTimer = qt.QTimer(self)
        self.opacityTimer.connect("timeout()", self.refresh_3d_controls)
        self.opacityTimer.start(150)
        self.operation.connect("currentIndexChanged(int)", self.operation_changed)
        self.fields["outer_body"].connect("currentIndexChanged(int)", self.update_dependencies)
        self.operation_changed()
        self.update_dependencies()
        if self.input.currentNode() is None and self.input.nodeCount > 0:
            self.input.setCurrentNode(self.input.nodeFromIndex(0))
        self.input_changed()
        self._build_editor_tab()
        self._build_export_tab()
        self._sync_editor()
        if self._stored_access_key:
            qt.QTimer.singleShot(0, lambda: self._verify_access_key(auto=True))

    def _set_api_button_state(self, online):
        """Reflect the authenticated API state in the compact status button."""
        if not hasattr(self, "apiStatusButton"):
            return
        if online:
            self.apiStatusButton.text = "Online"
            self.apiStatusButton.setStyleSheet("QPushButton#Gen3DApiStatusButton, QPushButton#Gen3DApiStatusButton:disabled { background: #22C55E; color: white; border: none; border-radius: 6px; font-weight: 600; }")
            self.apiStatusButton.setToolTip("Logged in and API online")
        else:
            self.apiStatusButton.text = "Offline"
            self.apiStatusButton.setStyleSheet("QPushButton#Gen3DApiStatusButton, QPushButton#Gen3DApiStatusButton:disabled { background: #EF4444; color: white; border: none; border-radius: 6px; font-weight: 600; }")
            self.apiStatusButton.setToolTip("Login and API connectivity are required")

    def _verify_access_key(self, auto=False):
        """Validate the key through the API and show a clear loading state."""
        key = str(self.usageSecret.text or "").strip()
        if not key:
            self.usageStatus.setText("Enter an access key first.")
            return
        self.usageVerify.text = "Verifying…"
        self.usageVerify.enabled = False
        self.usageSecret.enabled = False
        self.usageStatus.setText("Verifying access key…")
        checker = getattr(self.host, "verify_access_key", None)
        if checker is None:
            self._access_key_result(False, None)
            return
        checker(key, self._access_key_result)

    def _access_key_result(self, success, value):
        verified = bool(success and isinstance(value, dict) and value.get("verified"))
        self.usageSecret.enabled = True
        self.usageVerify.text = "Verify"
        if verified:
            key = str(self.usageSecret.text or "").strip()
            slicer.app.settings().setValue("Gen3DModel/TeamAccessKey", key)
            self._stored_access_key = key
            self._access_verified = True
            self._team_logged_in = False
            self.usageSecret.setReadOnly(True)
            self.usageVerify.enabled = False
            self.usageVerify.visible = False
            self.usageVerified.visible = True
            self.usageEdit.enabled = True
            self.usageEdit.visible = True
            self.apiStatusButton.visible = True
            self.usageLogin.enabled = True
            self.usageLogout.enabled = False
            self.usageLogin.visible = True
            self.usageLogout.visible = True
            self.usageStatus.setText("Access key verified. Click Login to start work.")
        else:
            self._access_verified = False
            self._team_logged_in = False
            self.usageSecret.setReadOnly(False)
            self.usageLogin.enabled = False
            self.usageLogout.enabled = False
            self.usageLogin.visible = False
            self.usageLogout.visible = False
            self.usageEdit.enabled = False
            self.usageEdit.visible = False
            self.usageVerify.visible = True
            self.usageVerify.enabled = True
            self.usageVerified.visible = False
            self.apiStatusButton.visible = False
            self.usageStatus.setText("Access key is invalid or could not be verified.")
            self._set_api_button_state(False)

    def _edit_access_key(self):
        self._access_verified = False
        self._team_logged_in = False
        self.usageSecret.setReadOnly(False)
        self.usageSecret.enabled = True
        self.usageSecret.selectAll()
        self.usageVerify.enabled = True
        self.usageVerify.visible = True
        self.usageVerified.visible = False
        self.usageEdit.enabled = False
        self.usageEdit.visible = False
        self.apiStatusButton.visible = False
        self.usageLogin.enabled = False
        self.usageLogout.enabled = False
        self.usageLogin.visible = False
        self.usageLogout.visible = False
        self.usageStatus.setText("Enter a new access key, then click Verify.")
        self._set_api_button_state(False)

    def _login_team(self):
        if not self._access_verified:
            return
        self._team_logged_in = True
        self.usageLogin.enabled = False
        self.usageLogout.enabled = True
        self.usageStatus.setText("Logged in. Checking API connection…")
        self._set_api_button_state(False)
        self._check_api_status()

    def _logout_team(self):
        self._team_logged_in = False
        self.usageLogin.enabled = bool(self._access_verified)
        self.usageLogout.enabled = False
        self.usageStatus.setText("Logged out. Login is required for Online status.")
        self._set_api_button_state(False)

    def _check_api_status(self):
        checker = getattr(self.host, "check_api_status", None)
        if checker is not None:
            checker(self._api_status_result)

    def _api_status_result(self, success, value):
        self._api_last_success = bool(success)
        authenticated_online = bool(success) and self._access_verified and self._team_logged_in
        self._api_status_offline = not authenticated_online
        if hasattr(self, "apiStatusButton"):
            self.apiStatusButton.visible = bool(self._access_verified)
        self._set_api_button_state(authenticated_online)
        if hasattr(self, "usageStatus") and self._team_logged_in:
            self.usageStatus.setText("Logged in. API online." if authenticated_online else "Logged in, but API is offline or unavailable.")
        if success:
            self.apiStatus.visible = True
            self.apiStatus.setStyleSheet("QLabel#Gen3DApiStatus { background: #22C55E; border: 1px solid #86EFAC; border-radius: 6px; }")
            self.apiStatus.setToolTip("API reachable")
        else:
            self.apiStatus.setStyleSheet("QLabel#Gen3DApiStatus { background: #EF4444; border: 1px solid #FCA5A5; border-radius: 6px; }")
            self.apiStatus.setToolTip("API offline or unavailable")
            self.apiStatusBlink.stop()

    def _blink_api_status(self):
        # Kept for compatibility with older panel instances; status is now
        # deliberately static to avoid visual interference with Slicer views.
        self.apiStatus.visible = True

    def _build_editor_tab(self):
        self.editorPage = qt.QWidget()
        editorLayout = qt.QVBoxLayout(self.editorPage)
        editorLayout.setContentsMargins(8, 7, 8, 7)
        splitter = qt.QSplitter(qt.Qt.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(3)
        editorLayout.addWidget(splitter, 1)
        editorPane = qt.QWidget()
        editorPane.setMaximumHeight(380)
        editorPaneLayout = qt.QVBoxLayout(editorPane)
        editorPaneLayout.setContentsMargins(0, 0, 0, 0)
        editorPaneLayout.setSpacing(0)

        self.embeddedEditor = slicer.qMRMLSegmentEditorWidget()
        self.embeddedEditor.setMRMLScene(slicer.mrmlScene)
        # Use Slicer's native selectors and parameter-node wiring. This is the
        # same initialization path used by the standalone Segment Editor.
        self.editorParameterNode = slicer.mrmlScene.AddNewNodeByClass(
            "vtkMRMLSegmentEditorNode", "Gen3DModel Editor"
        )
        self.editorParameterNode.SetAttribute("Gen3DModel.Editor", "true")
        self.embeddedEditor.setMRMLSegmentEditorNode(self.editorParameterNode)
        self._configure_editor_selectors()
        self.embeddedEditor.setMinimumHeight(250)
        editorPaneLayout.addWidget(self.embeddedEditor, 1)
        splitter.addWidget(editorPane)
        results = ctk.ctkCollapsibleButton()
        results.text = "Results / Data hierarchy"
        results.collapsed = False
        results.setStyleSheet("ctkCollapsibleButton { margin-top: 0px; }")
        resultsLayout = qt.QVBoxLayout(results)
        resultsLayout.setContentsMargins(4, 4, 4, 4)
        self.editorDataTree = slicer.qMRMLSubjectHierarchyTreeView()
        self.editorDataTree.setMRMLScene(slicer.mrmlScene)
        self.editorDataTree.setContextMenuEnabled(True)
        self.editorDataTree.setMultiSelection(True)
        self.editorDataTree.visibilityColumnVisible = True
        self.editorDataTree.transformColumnVisible = True
        self.editorDataTree.idColumnVisible = False
        self.editorDataTree.setMinimumHeight(170)
        resultsLayout.addWidget(self.editorDataTree)
        splitter.addWidget(results)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([340, 230])
        self.tabs.addTab(self.editorPage, "Editor")

    def _configure_editor_selectors(self):
        """Enable the Segment Editor's CT and segmentation node selectors."""
        try:
            selectors = self.embeddedEditor.findChildren(slicer.qMRMLNodeComboBox)
        except Exception:
            selectors = []
        for selector in selectors:
            try:
                types = tuple(selector.nodeTypes or ())
            except Exception:
                types = ()
            if "vtkMRMLSegmentationNode" in types:
                selector.setMRMLScene(slicer.mrmlScene)
                selector.addEnabled = True
                selector.removeEnabled = False
                selector.noneEnabled = True
                selector.showHidden = True
            elif "vtkMRMLScalarVolumeNode" in types:
                selector.setMRMLScene(slicer.mrmlScene)
                selector.addEnabled = False
                selector.removeEnabled = False
                selector.noneEnabled = False
                selector.showHidden = True

    def _sync_editor(self):
        try:
            segmentation = self.segmentation_for_3d()
            self.embeddedEditor.setMRMLScene(slicer.mrmlScene)
            if hasattr(self.embeddedEditor, "setMRMLSegmentEditorNode"):
                self.embeddedEditor.setMRMLSegmentEditorNode(self.editorParameterNode)
            self.embeddedEditor.setSourceVolumeNode(self.input.currentNode())
            self.embeddedEditor.setSegmentationNode(segmentation)
        except Exception:
            pass

    def _build_export_tab(self):
        self.exportPage = qt.QWidget()
        exportLayout = qt.QVBoxLayout(self.exportPage)
        exportLayout.setContentsMargins(8, 7, 8, 7)
        exportLayout.setSpacing(6)
        heading = qt.QLabel("Export")
        heading.setObjectName("PageHeading")
        exportLayout.addWidget(heading)
        hint = qt.QLabel("Choose a type and destination. Dataset export keeps the existing format.")
        hint.wordWrap = True
        exportLayout.addWidget(hint)
        typeRow = qt.QHBoxLayout()
        typeRow.addWidget(qt.QLabel("Type"))
        self.exportType = qt.QComboBox()
        self.exportType.addItems(["Scene", "STLs", "Dataset"])
        typeRow.addWidget(self.exportType, 1)
        exportLayout.addLayout(typeRow)
        pathRow = qt.QHBoxLayout()
        pathRow.addWidget(qt.QLabel("Path"))
        self.exportPath = qt.QLineEdit(str(slicer.app.settings().value("Gen3DModel/ExportRoot", "") or (Path.home() / "Downloads")))
        self.exportPath.setFixedHeight(26)
        pathRow.addWidget(self.exportPath, 1)
        browse = qt.QPushButton("Select…")
        browse.setFixedSize(82, 26)
        browse.connect("clicked()", self._select_export_path)
        pathRow.addWidget(browse)
        exportLayout.addLayout(pathRow)
        self.exportApply = qt.QPushButton("Apply")
        self.exportApply.setFixedHeight(28)
        self.exportApply.setStyleSheet("QPushButton { background:#1976D2; color:white; font-weight:bold; border:none; border-radius:6px; } QPushButton:hover { background:#1565C0; }")
        self.exportApply.connect("clicked()", self._apply_export)
        exportLayout.addWidget(self.exportApply)
        exportLayout.addStretch(1)
        self.tabs.addTab(self.exportPage, "Export")

    def _select_export_path(self):
        selected = qt.QFileDialog.getExistingDirectory(self, "Select export folder", self.exportPath.text)
        if selected:
            self.exportPath.text = selected
            slicer.app.settings().setValue("Gen3DModel/ExportRoot", selected)

    def _apply_export(self):
        folder = self.exportPath.text.strip()
        if not folder:
            slicer.util.errorDisplay("Select an export folder first.", windowTitle=DISPLAY_NAME)
            return
        Path(folder).mkdir(parents=True, exist_ok=True)
        if self.exportType.currentText == "Dataset":
            self.export_folder = folder
            self.export_dataset_dialog()
        elif self.exportType.currentText == "Scene":
            target = Path(folder) / "Gen3DModel_scene.mrb"
            if slicer.util.saveScene(str(target)):
                slicer.util.infoDisplay("Scene exported to:\n%s" % target, windowTitle=DISPLAY_NAME)
        else:
            segmentation = self.segmentation_for_3d()
            if segmentation is None:
                raise RuntimeError("No completed segmentation is available for STL export.")
            ids = vtk.vtkStringArray()
            segmentation.GetSegmentation().GetSegmentIDs(ids)
            selected = [ids.GetValue(i) for i in range(ids.GetNumberOfValues())]
            out_dir = Path(folder) / "STLs"
            out_dir.mkdir(parents=True, exist_ok=True)
            logic = slicer.modules.segmentations.logic()
            try:
                ok = logic.ExportSegmentsClosedSurfaceRepresentationToFiles(str(out_dir), segmentation, selected, True, "")
            except TypeError:
                ok = logic.ExportSegmentsClosedSurfaceRepresentationToFiles(str(out_dir), segmentation, selected)
            if ok is False:
                raise RuntimeError("Slicer could not export the segmentation STLs.")
            slicer.util.infoDisplay("STLs exported to:\n%s" % out_dir, windowTitle=DISPLAY_NAME)


    def reload_ui(self):
        if getattr(self.host, "pending", None) is None:
            self._set_reload_loading()
            self.host.load_ui()

    def _set_reload_ready(self):
        self.reloadTimer.stop()
        self.loadingStatus.hide()
        self.statusRow.hide()
        self.reload.enabled = True
        self.reload.setText("Reload")
        self.reload.setIcon(self.style().standardIcon(qt.QStyle.SP_BrowserReload))
        self.reload.setStyleSheet("""
            QPushButton { background: palette(button); color: palette(button-text);
                border: 1px solid palette(mid); border-radius: 6px; padding: 3px; }
            QPushButton:hover { border-color: #1976D2; }
            QPushButton:disabled { color: palette(mid); background: palette(button); }
        """)

    def _set_reload_loading(self):
        self.reloadFrame = 0
        self.statusRow.show()
        self.loadingStatus.show()
        self.loadingStatus.setText("◐  Loading…")
        self.reload.enabled = False
        self.reload.setIcon(qt.QIcon())
        self.reload.setText("◐  Loading…")
        self.reload.setStyleSheet("""
            QPushButton { background: #EAF3FF; color: #1769AA;
                border: 1px solid #9FC8EF; border-radius: 6px; padding: 3px;
                font-weight: 600; }
        """)
        self.reloadTimer.start()

    def _animate_reload(self):
        frames = ("◐", "◓", "◑", "◒")
        self.reload.setText(frames[self.reloadFrame % len(frames)] + "  Loading…")
        self.reloadFrame += 1

    def _set_reload_done(self):
        self.reloadTimer.stop()
        self.loadingStatus.hide()
        self.statusRow.hide()
        self.reload.enabled = True
        self.reload.setIcon(qt.QIcon())
        self.reload.setText("✓  Done")
        self.reload.setStyleSheet("""
            QPushButton { background: #EAF8EF; color: #176B3A;
                border: 1px solid #9AD5B3; border-radius: 6px; padding: 3px;
                font-weight: 600; }
            QPushButton:hover { background: #D9F2E3; }
        """)
        qt.QTimer.singleShot(1800, self._set_reload_ready)

    def check_dependencies(self):
        """Check model runtimes and install only missing dependencies."""
        # Runtime imports used by the bundled pipeline and both inference
        # engines.  Slicer/Qt/VTK are provided by Slicer itself and are not
        # pip-installed here.
        required = [
            ("Core library", "totalsegmentator", "2.0.0"),
            ("Skeleton library", "moosez", "3.2.0"),
            ("nnU-Net v2", "nnunetv2", "2.0.0"),
            ("PyTorch", "torch", "2.0.0"),
            ("TorchVision", "torchvision", None),
            ("NumPy", "numpy", "1.23.0"),
            ("SciPy", "scipy", "1.8.0"),
            ("nibabel", "nibabel", "3.0.0"),
            ("SimpleITK", "SimpleITK", "2.0.0"),
            ("pydicom", "pydicom", "2.0.0"),
        ]
        missing = []
        install_specs = []
        weights_missing = False
        try:
            from importlib import metadata as package_metadata
        except Exception:
            package_metadata = None
        for title, module, minimum in required:
            try:
                if importlib.util.find_spec(module) is None:
                    raise ImportError("not found")
                version = package_metadata.version(module) if package_metadata else "installed"
                if minimum and tuple(int(p) for p in version.split(".")[:2]) < tuple(int(p) for p in minimum.split(".")[:2]):
                    missing.append("%s (installed %s; requires >=%s)" % (title, version, minimum))
                    install_specs.append("moosez==3.2.2" if module == "moosez" else module)
            except Exception:
                missing.append(title)
                install_specs.append("moosez==3.2.2" if module == "moosez" else module)
        try:
            import moosez.models as moose_models
            import moosez.system as moose_system
            cache_root = _UIPath(moose_system.MODELS_DIRECTORY_PATH)
            weights_missing = any(
                not (cache_root / moose_models.MODEL_METADATA[name]["folder_name"]).exists()
                for name in ("clin_ct_vertebrae", "clin_ct_ribs")
            )
            if weights_missing:
                missing.append("Skeleton model weights")
        except Exception:
            # If the package is unavailable, the package itself is already in
            # the missing list and will be installed first.
            weights_missing = True
        if not missing:
            dialog = qt.QDialog(self)
            dialog.setWindowTitle(DISPLAY_NAME + " — Dependencies")
            dialog.setMinimumWidth(430)
            dialog.setStyleSheet(UI_STYLE)
            layout = qt.QVBoxLayout(dialog)
            layout.setContentsMargins(16, 14, 16, 14)
            title = qt.QLabel("Dependencies verified")
            title.setStyleSheet("font-size: 16px; font-weight: bold;")
            layout.addWidget(title)
            summary = qt.QLabel("All required Gen3DModel pipeline dependencies are installed and compatible.")
            summary.wordWrap = True
            layout.addWidget(summary)
            verified = qt.QLabel("No installation is required.")
            verified.setStyleSheet("color: #2E7D32; padding: 6px 2px;")
            layout.addWidget(verified)
            close_button = qt.QPushButton("Close")
            close_button.setFixedHeight(28)
            close_button.connect("clicked()", dialog.close)
            layout.addWidget(close_button, 0, qt.Qt.AlignRight)
            dialog.exec_()
            self.status.text = "Dependencies verified."
            return
        popup = qt.QDialog(self)
        popup.setWindowTitle(DISPLAY_NAME + " — Dependencies")
        popup.setMinimumWidth(460)
        popup.setStyleSheet(UI_STYLE)
        popup_layout = qt.QVBoxLayout(popup)
        popup_layout.setContentsMargins(16, 14, 16, 14)
        popup_title = qt.QLabel("Dependency check")
        popup_title.setStyleSheet("font-size: 16px; font-weight: bold;")
        popup_layout.addWidget(popup_title)
        popup_layout.addWidget(qt.QLabel("The following packages need to be installed or updated:"))
        details = ["• " + item for item in missing]
        dependency_list = qt.QLabel("\n".join(details))
        dependency_list.setStyleSheet("background: palette(alternate-base); border-left: 3px solid #1976D2; padding: 8px;")
        dependency_list.wordWrap = True
        popup_layout.addWidget(dependency_list)
        action_row = qt.QHBoxLayout()
        action_row.addStretch(1)
        install_button = qt.QPushButton("Install")
        install_button.setFixedSize(110, 30)
        install_button.setStyleSheet("QPushButton { background: #1976D2; color: white; font-weight: bold; border: none; border-radius: 6px; } QPushButton:hover { background: #1565C0; }")
        cancel_button = qt.QPushButton("Cancel")
        cancel_button.setFixedSize(110, 30)
        action_row.addWidget(install_button)
        action_row.addWidget(cancel_button)
        popup_layout.addLayout(action_row)
        install_button.connect("clicked()", popup.accept)
        cancel_button.connect("clicked()", popup.reject)
        if popup.exec_() != qt.QDialog.Accepted:
            return
        self.dependenciesButton.enabled = False
        progress = qt.QDialog(self)
        progress.setWindowTitle(DISPLAY_NAME + " — Installing dependencies")
        progress.setMinimumWidth(430)
        progress.setWindowModality(qt.Qt.ApplicationModal)
        progress.setStyleSheet(UI_STYLE)
        if hasattr(self.host, "popup_icon"):
            progress.setWindowIcon(self.host.popup_icon())
        progress_layout = qt.QVBoxLayout(progress)
        progress_layout.setContentsMargins(16, 14, 16, 14)
        progress_title = qt.QLabel("Installing dependencies")
        progress_title.setStyleSheet("font-size: 16px; font-weight: bold;")
        progress_layout.addWidget(progress_title)
        progress_label = qt.QLabel("Preparing dependency installation…")
        progress_label.wordWrap = True
        progress_layout.addWidget(progress_label)
        progress_bar = qt.QProgressBar()
        progress_bar.setRange(0, 0)
        progress_layout.addWidget(progress_bar)
        progress.show()
        try:
            self.status.text = "Installing missing dependencies…"
            slicer.app.processEvents()
            code = 0
            if install_specs:
                process = qt.QProcess(self)
                process.setProcessChannelMode(qt.QProcess.MergedChannels)
                arguments = ["-m", "pip", "install"] + sorted(set(install_specs)) + [
                    "--disable-pip-version-check", "--no-input"]
                process.start(sys.executable, arguments)
                if not process.waitForStarted(5000):
                    raise RuntimeError("Could not start Slicer's Python installer.")
                last_output = ""
                while not process.waitForFinished(250):
                    slicer.app.processEvents()
                    try:
                        output = bytes(process.readAll()).decode("utf-8", "replace").strip()
                        if output:
                            last_output = output.splitlines()[-1][-180:]
                            progress_label.text = "Installing missing dependencies…\n" + last_output
                    except Exception:
                        pass
                try:
                    output = bytes(process.readAll()).decode("utf-8", "replace").strip()
                    if output:
                        progress_label.text = "Installation output:\n" + output.splitlines()[-1][-180:]
                except Exception:
                    pass
                slicer.app.processEvents()
                code = process.exitCode()
            if code != 0:
                raise RuntimeError("pip exited with code %s" % code)
            if weights_missing:
                progress_label.text = "Downloading Skeleton model weights…"
                slicer.app.processEvents()
                weight_process = qt.QProcess(self)
                weight_process.setProcessChannelMode(qt.QProcess.MergedChannels)
                weight_code = (
                    "from moosez.models import Model; from moosez.system import OutputManager; "
                    "o=OutputManager(False,False); "
                    "[Model(n,o) for n in ['clin_ct_vertebrae','clin_ct_ribs']]"
                )
                weight_process.start(sys.executable, ["-c", weight_code])
                if not weight_process.waitForStarted(5000):
                    raise RuntimeError("Could not start the model-weight downloader.")
                while not weight_process.waitForFinished(250):
                    slicer.app.processEvents()
                    try:
                        output = bytes(weight_process.readAll()).decode("utf-8", "replace").strip()
                        if output:
                            progress_label.text = "Downloading Skeleton model weights…\n" + output.splitlines()[-1][-180:]
                    except Exception:
                        pass
                if weight_process.exitCode() != 0:
                    raise RuntimeError("Model-weight download exited with code %s" % weight_process.exitCode())
            progress_label.text = "Installation completed. Verifying dependencies…"
            slicer.app.processEvents()
            qt.QMessageBox.information(self, DISPLAY_NAME, "Missing dependencies were installed successfully. Restart Slicer before Full Body segmentation.")
            self.status.text = "Dependencies installed; restart Slicer."
        except Exception as error:
            qt.QMessageBox.critical(self, DISPLAY_NAME, "Dependency installation failed:\n%s" % error)
            self.status.text = "Dependency installation failed."
        finally:
            progress.close()
            progress.deleteLater()
            self.dependenciesButton.enabled = True

    def export_dataset_dialog(self):
        dialog = qt.QDialog(self)
        dialog.setWindowTitle(DISPLAY_NAME + " — Export Dataset")
        dialog.setMinimumWidth(460)
        dialog.setStyleSheet(UI_STYLE)
        form = qt.QFormLayout(dialog)
        form.setContentsMargins(16, 14, 16, 14)
        form.setVerticalSpacing(9)
        form.setHorizontalSpacing(12)
        form.setFieldGrowthPolicy(qt.QFormLayout.AllNonFixedFieldsGrow)
        header = qt.QWidget()
        header_layout = qt.QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 6)
        logo = qt.QLabel()
        if hasattr(self.host, "popup_icon"):
            icon = self.host.popup_icon()
            dialog.setWindowIcon(icon)
            logo.setPixmap(icon.pixmap(32, 32))
        header_layout.addWidget(logo)
        heading = qt.QLabel(NAME)
        heading.setStyleSheet("font-size: 17px; font-weight: bold;")
        header_layout.addWidget(heading)
        header_layout.addStretch(1)
        version = qt.QLabel("v%.1f" % VERSION)
        version.setStyleSheet("font-size: 10px; color: palette(mid); font-weight: normal;")
        version.setAlignment(qt.Qt.AlignRight | qt.Qt.AlignBottom)
        header_layout.addWidget(version)
        form.addRow(header)
        form.addRow(qt.QLabel("Export Dataset"))
        folder_row = qt.QWidget()
        folder_layout = qt.QHBoxLayout(folder_row)
        folder_layout.setContentsMargins(0, 0, 0, 0)
        folder = qt.QLineEdit(str(getattr(self, "export_folder", "") or
                                  slicer.app.settings().value("Gen3DModel/DatasetRoot", "")))
        folder.setPlaceholderText("Main dataset folder — created if missing")
        browse = qt.QPushButton("Browse…")
        folder_layout.addWidget(folder)
        folder_layout.addWidget(browse)
        if getattr(self, "export_folder", ""):
            # Export-tab workflow selects the destination before opening the
            # dataset dialog; keep that path fixed here to avoid a second
            # folder-selection step.
            folder.setReadOnly(True)
            browse.hide()
        def select_folder():
            selected = qt.QFileDialog.getExistingDirectory(dialog, "Select HeadNeck_Research", folder.text)
            if selected:
                folder.text = selected
        browse.connect("clicked()", select_folder)
        form.addRow("Dataset folder", folder_row)
        patient = qt.QLineEdit()
        patient.setObjectName("DatasetPatientId")
        patient.setPlaceholderText("Original patient ID, e.g. 2603826 or A16E693")
        patient.setMaxLength(100)
        patient_box = qt.QFrame()
        patient_box.setObjectName("PatientIdBox")
        patient_box.setStyleSheet("QFrame#PatientIdBox { border: 1px solid palette(mid); border-radius: 5px; background: palette(base); }")
        patient_layout = qt.QHBoxLayout(patient_box)
        patient_layout.setContentsMargins(7, 0, 4, 0)
        patient_layout.setSpacing(0)
        patient.setStyleSheet("QLineEdit { border: none; background: transparent; padding: 1px 0px; }")
        patient_layout.addWidget(patient)
        form.addRow("Patient ID", patient_box)
        mode = qt.QComboBox()
        mode.addItems(["Create new patient", "Update existing patient"])
        form.addRow("Action", mode)
        ct = slicer.qMRMLNodeComboBox()
        ct.nodeTypes = ["vtkMRMLScalarVolumeNode"]
        ct.addEnabled = ct.removeEnabled = False
        ct.setMRMLScene(slicer.mrmlScene)
        ct.setCurrentNode(self.input.currentNode())
        form.addRow("Reference CT", ct)
        segmentation = slicer.qMRMLNodeComboBox()
        segmentation.nodeTypes = ["vtkMRMLSegmentationNode"]
        segmentation.addEnabled = segmentation.removeEnabled = False
        segmentation.setMRMLScene(slicer.mrmlScene)
        segmentation.setCurrentNode(self.segmentation_for_3d())
        form.addRow("Segmentation", segmentation)
        def select_reference_ct(*args):
            selected = segmentation.currentNode()
            if selected is not None:
                reference_id = selected.GetAttribute("SolidBody.InputVolumeID")
                reference = slicer.mrmlScene.GetNodeByID(reference_id) if reference_id else None
                if reference is not None:
                    ct.setCurrentNode(reference)
        segmentation.connect("currentNodeChanged(vtkMRMLNode*)", select_reference_ct)
        select_reference_ct()
        def suggest_source_patient_id(*args):
            if patient.isModified() or patient.text.strip():
                return
            try:
                detected = DATASET_SUGGEST_ID(ct.currentNode(), segmentation.currentNode())
                if detected:
                    patient.setText(detected)
                    patient.setModified(False)
            except Exception:
                pass
        ct.connect("currentNodeChanged(vtkMRMLNode*)", suggest_source_patient_id)
        segmentation.connect("currentNodeChanged(vtkMRMLNode*)", suggest_source_patient_id)
        suggest_source_patient_id()
        report = qt.QLabel("Exports CT, labels for visible segments only, and the complete current scene.\nHidden segments become background. Class IDs stay unchanged; removed bed is excluded.")
        report.wordWrap = True
        report.setTextFormat(qt.Qt.PlainText)
        report.setObjectName("ResultStatus")
        form.addRow(report)
        export = qt.QPushButton("Export")
        export.setStyleSheet(self.exportDataset.styleSheet)
        export.setMinimumHeight(32)
        form.addRow(export)
        def show_export_report(success, summary, details):
            dialog.setEnabled(True)
            message = qt.QMessageBox(dialog)
            message.setWindowTitle(DISPLAY_NAME)
            message.setStyleSheet(UI_STYLE)
            if hasattr(self.host, "popup_icon"):
                message.setWindowIcon(self.host.popup_icon())
            message.setIcon(qt.QMessageBox.Information if success else qt.QMessageBox.Critical)
            message.setTextFormat(qt.Qt.PlainText)
            message.setText(summary)
            message.setInformativeText(details)
            message.setStandardButtons(qt.QMessageBox.Ok)
            message.exec_()
        def perform_export():
            if not folder.text.strip():
                report.text = "Select or enter the main dataset folder first."
                show_export_report(False, "Dataset export was not started.", report.text)
                return
            try:
                dialog.setEnabled(False)
                report.text = "Validating existing dataset…"
                slicer.app.processEvents()
                patient_id = DATASET_PATIENT_ID(patient.text, True)
                state = DATASET_INSPECT(folder.text.strip(), patient_id, verify_existing=False, preserve_numeric=True)
                updating = mode.currentIndex == 1
                if state["exists"] and not updating:
                    raise ValueError("Patient already exists. Select Update existing patient.")
                if updating and not state["exists"]:
                    raise ValueError("Patient does not exist. Select Create new patient.")
                if updating and not slicer.util.confirmYesNoDisplay(
                    "Replace only %s CT, labelmap and scene files in:\n%s?\nOther patients will remain unchanged." % (patient_id, state["root"]),
                    windowTitle="Confirm patient update"):
                    return
                export.enabled = False
                def progress(message):
                    report.text = message
                    slicer.app.processEvents()
                result = DATASET_EXPORT(folder.text.strip(), patient_id, ct.currentNode(),
                                        segmentation.currentNode(), update=updating, progress=progress,
                                        preserve_numeric=True)
                settings_warning = ""
                try:
                    slicer.app.settings().setValue("Gen3DModel/DatasetRoot", str(state["root"]))
                    slicer.app.settings().sync()
                except Exception as settings_error:
                    settings_warning = "\nFolder preference could not be remembered: " + str(settings_error)
                report.text = "%s %s successfully.\nVerified training pairs: %d\n\n%s" % (
                    result["action"], result["patient"], result["numTraining"], "\n".join(result["files"]))
                self.status.text = "%s dataset entry %s. Training pairs: %d." % (result["action"], result["patient"], result["numTraining"])
                summary = "%s exported successfully. No further export is needed." % result["patient"]
                details = (
                    "Action: %s\nCT: %s\nSegmentation: %s\nVerified training pairs: %d\n\n"
                    "Saved files:\n%s\n%s\n\nIncluded segments: %s\nExcluded segments: %s\n\n"
                    "CT/label geometry, class values and scene archive verified.\nOther patients were preserved.%s"
                    % (result["action"], ct.currentNode().GetName(), segmentation.currentNode().GetName(),
                       result["numTraining"], "\n".join(result["files"]), result["dataset_json"],
                       ", ".join(result["included_segments"]), ", ".join(result["excluded_segments"]) or "None", settings_warning))
                details += "\n\nExport time: %.1f seconds\n%s" % (
                    result.get("elapsed_seconds", 0),
                    "\n".join("%s: %.1f s" % (name, seconds) for name, seconds in result.get("timings_seconds", {}).items()))
                show_export_report(True, summary, details)
                dialog.accept()
            except Exception as error:
                report.text = "Export failed:\n" + str(error)
                show_export_report(False, "Dataset export failed.",
                    "Patient: %s\nDataset folder: %s\n\n%s\n\nCorrect this issue before retrying."
                    % (patient.text.strip(), folder.text.strip(), str(error)))
            finally:
                dialog.setEnabled(True)
                export.enabled = True
        export.connect("clicked()", perform_export)
        dialog.exec_()

    def input_changed(self, *args):
        self.refresh_rtstruct_task()
        node = self.input.currentNode()
        if node is not None and node.GetImageData() is not None:
            self.inputInfo.text = "Dimensions: %s  ·  Spacing: %s mm" % (
                " × ".join(str(v) for v in node.GetImageData().GetDimensions()),
                " × ".join("%.3g" % v for v in node.GetSpacing()))
        else:
            self.inputInfo.text = "Select the CT to process."
        self._sync_editor()

    def refresh_rtstruct_task(self):
        selector = self.fields.get("tasks")
        finder = globals().get("FIND_RTSTRUCT_GTV")
        if selector is None or finder is None:
            return
        try:
            selector.set_gtv_source(finder(slicer, self.input.currentNode()))
        except ValueError as error:
            selector.set_gtv_source(None)
            selector.setToolTip(str(error))

    def _is_numeric_field(self, name):
        field = METADATA["configuration_schema"]["properties"][name]
        if "enum" in field:
            return False
        field_type = field["type"]
        return not isinstance(field_type, list) and field_type in ("integer", "number")

    @staticmethod
    def _format_number(value):
        text = ("%.6f" % float(value)).rstrip("0").rstrip(".")
        return text if text not in ("", "-0") else "0"

    @staticmethod
    def _trim_numeric_decimals(control, value):
        """Show only the precision needed by the current value."""
        text = ("%.6f" % float(value)).rstrip("0").rstrip(".")
        line_edit = control.lineEdit()
        if line_edit is not None:
            line_edit.setText(text or "0")

    def _get_field_value(self, name):
        control = self.fields[name]
        return control.value if self._is_numeric_field(name) else control.text

    def _set_field_value(self, name, value):
        control = self.fields[name]
        if self._is_numeric_field(name):
            control.value = value
            if isinstance(control, qt.QDoubleSpinBox):
                self._trim_numeric_decimals(control, value)
        else:
            control.text = value if isinstance(value, str) else json.dumps(value)

    @staticmethod
    def _snap_numeric(value, minimum, maximum, step):
        value = max(float(minimum), min(float(maximum), float(value)))
        if step and step > 0:
            value = float(minimum) + round((value - float(minimum)) / float(step)) * float(step)
        value = max(float(minimum), min(float(maximum), value))
        return int(round(value)) if float(step).is_integer() else round(value, 10)

    @classmethod
    def _slider_position(cls, value, minimum, maximum, step=0.1):
        if maximum <= minimum:
            return 0
        value = cls._snap_numeric(value, minimum, maximum, step)
        return max(0, min(1000, int(round((float(value) - minimum) * 1000.0 / (maximum - minimum)))))

    def _slider_changed(self, name, position):
        slider, minimum, maximum, step = self.rangeSliders[name]
        value = minimum + (maximum - minimum) * float(position) / 1000.0
        field_type = METADATA["configuration_schema"]["properties"][name]["type"]
        value = self._snap_numeric(value, minimum, maximum, step)
        if field_type == "integer":
            value = int(value)
        control = self.fields[name]
        if control.value != value:
            control.value = value
            if isinstance(control, qt.QDoubleSpinBox):
                self._trim_numeric_decimals(control, value)

    def _control_changed(self, name, value=None):
        slider, minimum, maximum, step = self.rangeSliders[name]
        position = self._slider_position(self._get_field_value(name) if value is None else value, minimum, maximum, step)
        if slider.value != position:
            blocked = slider.blockSignals(True)
            slider.value = position
            slider.blockSignals(blocked)

    def operation_changed(self, *args):
        enhancement = self.operation.currentIndex == 1
        for name, row in self.basicRows.items():
            for widget in row:
                widget.visible = not enhancement or name == "target"
        self.groups["Advanced settings"].visible = not enhancement
        if self.run is not None:
            self.run.toolTip = "Create interpolated CT" if enhancement else "Run segmentation"

    def update_dependencies(self, *args):
        mode = METADATA["configuration_schema"]["properties"]["outer_body"]["enum"][self.fields["outer_body"].currentIndex]
        if getattr(self, "_loading_body_values", False):
            return
        keys = tuple(METADATA.get("outer_body_defaults", {}).get("2", {
            "HU_MIN": -500, "POSTERIOR_CUT_DEPTH_MM": 145.0, "OPENING_MM": 3.0,
            "AUTO_V2_JOINT_SMOOTHING": 0.5, "HOLLOW_THICKNESS_MM": 3.0,
            "AUTO_V2_DISPLAY_SMOOTHING": 0.6,
        }))
        if not hasattr(self, "_body_profiles"):
            defaults = {k: METADATA["configuration_schema"]["properties"][k]["default"] for k in keys}
            self._body_profiles = {0: dict(defaults), 1: dict(defaults), 2: {
                **defaults, **METADATA.get("outer_body_defaults", {}).get("2", {"HU_MIN": -500})
            }}
        previous = getattr(self, "_body_mode", None)
        if previous is not None and previous != mode:
            self._body_profiles[previous] = {k: self._get_field_value(k) for k in keys}
            for key, value in self._body_profiles[mode].items():
                self._set_field_value(key, value)
        elif previous is None:
            # Apply the selected profile on first load/reset. Without this,
            # Auto-v2 was selected in the dropdown but the visible fields
            # still showed the legacy Auto-v1 values.
            for key, value in self._body_profiles[mode].items():
                self._set_field_value(key, value)
        self._body_mode = mode
        applicable = {
            "HU_MIN": mode in (0, 2),
            "POSTERIOR_CUT_DEPTH_MM": mode in (0, 2),
            "AUTO_V2_JOINT_SMOOTHING": mode == 2,
            "AUTO_V2_DISPLAY_SMOOTHING": mode == 2,
            "HOLLOW_THICKNESS_MM": mode == 2,
            "CLOSING_MM": mode != 2,
            "GAUSSIAN_SIGMA_MM": mode != 2,
            "SKIN_LAYER_VOXELS": mode != 2,
            "SKIN_OPENING_CLOSE_RADIUS_MM": mode != 2,
        }
        for name, active in applicable.items():
            self.fields[name].enabled = active
            for widget in self.configRows.get(name, ()):
                widget.setVisible(active)

    def set_values(self, values):
        self._loading_body_values = True
        for name, field in METADATA["configuration_schema"]["properties"].items():
            value = values[name]
            control = self.fields[name]
            if name == "tasks":
                control.set_tasks(value)
            elif "enum" in field:
                control.currentIndex = field["enum"].index(value)
            elif field["type"] == "boolean":
                control.checked = value
            elif self._is_numeric_field(name):
                self._set_field_value(name, value)
            else:
                control.text = value if field["type"] == "string" else json.dumps(value)
        self._loading_body_values = False
        self._body_mode = None
        self.update_dependencies()

    def reset(self):
        if hasattr(self, "_body_profiles"):
            del self._body_profiles
        self.set_values({k: v["default"] for k, v in METADATA["configuration_schema"]["properties"].items()})
        self.status.text = "Backend defaults restored."

    def save_configuration(self):
        try:
            path = qt.QFileDialog.getSaveFileName(self, "Save settings", "", "JSON (*.json)")
            if path:
                with open(path, "w", encoding="utf-8") as stream:
                    json.dump({"schema_version": METADATA["schema_version"], "configuration": self.values()}, stream, indent=2)
                self.status.text = "Settings saved."
        except Exception as error:
            self.report_error(error)

    def load_configuration(self):
        try:
            path = qt.QFileDialog.getOpenFileName(self, "Load settings", "", "JSON (*.json)")
            if not path:
                return
            with open(path, encoding="utf-8") as stream:
                document = json.load(stream)
            fields = METADATA["configuration_schema"]["properties"]
            if document.get("schema_version") != METADATA["schema_version"]:
                raise ValueError("Settings use a different schema version")
            values = document["configuration"]
            if not isinstance(values, dict) or set(values) != set(fields):
                raise ValueError("Settings fields do not match the current backend")
            for name, value in values.items():
                field = fields[name]
                kinds = field["type"] if isinstance(field["type"], list) else [field["type"]]
                kind = {bool: "boolean", int: "integer", float: "number", str: "string", list: "array", type(None): "null"}.get(type(value))
                if kind not in kinds and not (kind == "integer" and "number" in kinds):
                    raise ValueError("Invalid value for " + field["title"])
                if "enum" in field and value not in field["enum"]:
                    raise ValueError("Invalid option for " + field["title"])
            self.set_values(values)
            self.status.text = "Settings loaded."
        except Exception as error:
            self.report_error(error)

    def run_selected(self):
        if getattr(self, "_processing", False):
            return
        self.showResults.enabled = False
        self.output = None
        self.update_3d_controls()
        if self.operation.currentIndex == 1:
            self.enhance()
        else:
            self.submit()

    def report_error(self, error):
        self.finish_processing()
        self.status.text = str(error)
        self.setEnabled(True)
        slicer.util.errorDisplay(str(error))

    def segmentation_for_3d(self):
        if (self.output is not None and self.output.GetScene() == slicer.mrmlScene
                and self.output.IsA("vtkMRMLSegmentationNode")):
            return self.output
        segmentations = slicer.util.getNodesByClass("vtkMRMLSegmentationNode")
        return segmentations[-1] if segmentations else None

    def segmentation_display(self):
        segmentation = self.segmentation_for_3d()
        return segmentation.GetDisplayNode() if segmentation is not None else None

    def refresh_3d_controls(self):
        if self.isVisible() and self.enabled and getattr(self.host, "pending", None) is None:
            self.refresh_rtstruct_task()
            self.update_3d_controls()

    def update_3d_controls(self):
        segmentation = self.segmentation_for_3d()
        self.restoreSurface.visible = (
            segmentation is not None
            and bool(segmentation.GetAttribute("SolidBody.PipelineVersion"))
            and segmentation.GetSegmentation().GetConversionParameter("Smoothing factor") in ("0", "0.0")
        )
        display = segmentation.GetDisplayNode() if segmentation is not None else None
        available = display is not None and segmentation.GetSegmentation().GetNumberOfSegments() > 0
        self.show3D.visible = True
        self.show3D.enabled = available
        active = bool(available and display.GetVisibility() and display.GetVisibility3D()
                      and segmentation.GetSegmentation().ContainsRepresentation("Closed surface"))
        self.show3D.setChecked(active)
        self.show3D.setText("Hide 3D" if active else "Show 3D")
        self.show3D.setToolTip("Hide segmentation in 3D" if active else "Show segmentation in 3D")
        self.opacity.visible = available
        self.opacityLabel.visible = available
        self.opacity.enabled = available
        if hasattr(self.host, "show3DButton"):
            self.host.show3DButton.enabled = available
        if available:
            blocked = self.opacity.blockSignals(True)
            self.opacity.value = display.GetOpacity3D()
            self.opacity.blockSignals(blocked)

    def restore_surface(self):
        segmentation = self.segmentation_for_3d()
        if segmentation is None:
            return
        segmentation.GetSegmentation().SetConversionParameter("Smoothing factor", "0.5")
        segmentation.RemoveClosedSurfaceRepresentation()
        if segmentation.CreateClosedSurfaceRepresentation():
            self.status.text = "Rebuilt the 3D surfaces from the existing labelmaps."
        else:
            self.status.text = "Slicer could not rebuild the 3D surfaces."
        self.update_3d_controls()

    def set_3d_opacity(self, value):
        display = self.segmentation_display()
        if display is not None:
            display.SetOpacity3D(value)

    def toggle_3d(self):
        segmentation = self.segmentation_for_3d()
        display = segmentation.GetDisplayNode() if segmentation is not None else None
        if display is None:
            self.update_3d_controls()
            return
        active = (display.GetVisibility() and display.GetVisibility3D()
                  and segmentation.GetSegmentation().ContainsRepresentation("Closed surface"))
        if active:
            display.SetVisibility3D(False)
        else:
            self.show_3d()
        self.update_3d_controls()

    def show_3d(self):
        segmentation = self.segmentation_for_3d()
        display = segmentation.GetDisplayNode() if segmentation is not None else None
        if display is None:
            self.update_3d_controls()
            return
        segmentation.CreateClosedSurfaceRepresentation()
        display.SetVisibility(True)
        display.SetVisibility3D(True)
        manager = slicer.app.layoutManager()
        if manager is not None:
            widget = manager.threeDWidget(0)
            if widget is None or not widget.isVisible():
                manager.setLayout(slicer.vtkMRMLLayoutNode.SlicerLayoutFourUpView)

    def show_output(self):
        if self.output is None or self.output.GetScene() != slicer.mrmlScene:
            self.report_error(ValueError("The output is no longer in the scene"))
        elif self.output.IsA("vtkMRMLScalarVolumeNode"):
            slicer.util.setSliceViewerLayers(background=self.output)
        else:
            self.show_3d()

    def values(self):
        values = {}
        for name, field in METADATA["configuration_schema"]["properties"].items():
            control = self.fields[name]
            if name == "tasks" and hasattr(control, "selected_tasks"):
                value = control.selected_tasks()
                if not value:
                    raise ValueError("Select at least one task.")
            elif "enum" in field:
                value = field["enum"][control.currentIndex]
            elif field["type"] == "boolean":
                value = bool(control.checked)
            elif self._is_numeric_field(name):
                value = self._get_field_value(name)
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

    def finish_processing(self):
        progress = getattr(self, "processingProgress", None)
        self.processingProgress = None
        self._processing = False
        if progress is not None:
            progress.close()
            progress.deleteLater()

    def submit(self):
        if getattr(self, "_processing", False):
            return
        try:
            values = self.values()
            self.selected = self.select_input(values["target"])
            self.requested = values
            self._processing = True
            self._processing_started = time.monotonic()
            self.setEnabled(False)
            self.processingProgress = qt.QProgressDialog(
                "Requesting segmentation code...", "", 0, 0, slicer.util.mainWindow()
            )
            self.processingProgress.setObjectName("Gen3DModelProcessingProgress")
            self.processingProgress.setWindowTitle(AI_TITLE)
            self.processingProgress.setCancelButton(None)
            self.processingProgress.setMinimumDuration(0)
            self.processingProgress.setAutoClose(False)
            self.processingProgress.setAutoReset(False)
            self.processingProgress.setWindowModality(qt.Qt.ApplicationModal)
            self.processingProgress.show()
            self.status.text = "Requesting processing script…"
            slicer.app.processEvents()
            self.host.request("/pipeline", {"schema_version": METADATA["schema_version"],
                                           "configuration": values}, self.complete)
        except Exception as error:
            self.report_error(error)

    def complete(self, response):
        try:
            print("Gen3DModel startup: API request took %.3f s" % (time.monotonic() - getattr(self, "_processing_started", time.monotonic())), flush=True)
            progress = getattr(self, "processingProgress", None)
            if progress is not None:
                progress.setLabelText("Verifying and loading segmentation code...")
                slicer.app.processEvents()
            if response["effective_configuration"] != self.requested:
                raise ValueError("The backend changed the submitted settings. Reload settings and retry.")
            if self.selected.GetScene() != slicer.mrmlScene:
                raise ValueError("Selected CT was removed during the request")
            slicer.util.setSliceViewerLayers(background=self.selected)
            self.status.text = "Running processing script…"
            before = set(node.GetID() for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode"))
            self.host.run_artifact(response)
            candidates = [node for node in slicer.util.getNodesByClass("vtkMRMLSegmentationNode")
                          if node.GetAttribute("SolidBody.InputVolumeID") == self.selected.GetID()]
            fresh = [node for node in candidates if node.GetID() not in before]
            self.output = fresh[0] if len(fresh) == 1 else candidates[0] if len(candidates) == 1 else None
            self.showResults.enabled = self.output is not None
            self.update_3d_controls()
            self.status.text = "Processing completed. Review the segmentation in Slicer."
        finally:
            self.finish_processing()
            self.setEnabled(True)

    def enhance(self):
        try:
            target = self.values()["target"]
            if target not in ("1", "0.5"):
                raise ValueError("Choose target 1 or 0.5 for interpolation")
            self.selected = self.select_input("original")
            self.enhancementProgress = qt.QProgressDialog("Preparing CT enhancement…", "", 0, 0, self)
            self.enhancementProgress.setWindowTitle(AI_TITLE + " — CT Enhancement")
            self.enhancementProgress.setCancelButton(None)
            self.enhancementProgress.setMinimumDuration(0)
            self.enhancementProgress.setAutoClose(False)
            self.enhancementProgress.setWindowModality(qt.Qt.ApplicationModal)
            self.enhancementProgress.setMinimumWidth(400)
            self.enhancementProgress.setStyleSheet(UI_STYLE)
            if hasattr(self.host, "popup_icon"):
                self.enhancementProgress.setWindowIcon(self.host.popup_icon())
            self.enhancementProgress.show()
            slicer.app.processEvents()
            self.host.request("/ct-enhancement?" + urlencode({"target": target}), None, self.complete_enhancement)
            self.setEnabled(False)
            self.status.text = "Requesting interpolation script…"
        except Exception as error:
            self.finish_enhancement()
            self.report_error(error)

    def finish_enhancement(self):
        popup = getattr(self, "enhancementProgress", None)
        if popup is not None:
            popup.close()
            popup.deleteLater()
            self.enhancementProgress = None

    def complete_enhancement(self, script):
        try:
            if getattr(self, "enhancementProgress", None) is not None:
                self.enhancementProgress.setLabelText(NAME + "\n\nCreating the enhanced CT. Please wait…")
                slicer.app.processEvents()
            if self.selected.GetScene() != slicer.mrmlScene:
                raise ValueError("Selected CT was removed during the request")
            slicer.util.setSliceViewerLayers(background=self.selected)
            exec(compile(script, "<CT enhancement API>", "exec"), {"__name__": "__main__"})
            target = self.values()["target"]
            name = "CT_Interpolated_1mm" if target == "1" else "CT_Interpolated_0_5mm"
            matches = [node for node in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode") if node.GetName() == name]
            self.output = matches[0] if len(matches) == 1 else None
            self.showResults.enabled = self.output is not None
            self.update_3d_controls()
            if self.output is not None:
                self.input.setCurrentNode(self.output)
            self.status.text = "Interpolation completed. Switch to segmentation to continue."
        finally:
            self.finish_enhancement()
            self.setEnabled(True)


def create_panel(host):
    return Panel(host)
