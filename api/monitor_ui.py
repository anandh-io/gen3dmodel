"""Server-owned UI for the separate Gen3D clinical monitoring module.

This intentionally contains only access verification, Login/Logout, and the
online status/dashboard shell. Monitoring metrics can be added later without
changing the Slicer transport module.
"""
import html
import json
import math
import qt
import ctk
import slicer
from datetime import datetime

MONITOR_STYLE = """
QWidget { font-size: 12px; }
QFrame#MonitorHeader { background: #FFFFFF; border: 1px solid #B8C9D9; border-radius: 6px; }
QLabel#MonitorTitle { color: #16324F; font-size: 22px; font-weight: bold; }
QLabel#MonitorSubtitle { color: #29445F; font-size: 14px; }
QLineEdit { min-height: 24px; padding: 1px 7px; border: 1px solid palette(mid); border-radius: 6px; }
QPushButton { min-height: 24px; padding: 2px 10px; border: 1px solid #8ED8BA; border-radius: 6px; }
QPushButton:hover { border-color: #0F766E; }
QGroupBox { border: none; border-top: 2px solid #8ED8BA; margin-top: 10px; padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 5px; color: #115E59; font-weight: 600; }
QLabel[monitorHint="true"] { color: palette(mid); font-size: 11px; }
"""


CT_DISPLAY_DEFAULT_KEY = "Gen3DMonitor/CTDisplayDefault"
CT_DISPLAY_PRESETS = (
    ("CT_BONE", "CT Bone", "CT-bone"),
    ("CT_AIR", "CT Air", "CT-air"),
    ("CT_BRAIN", "CT Brain", "Brain"),
    ("CT_ABDOMEN", "CT Soft Tissue", "Abdomen"),
    ("CT_LUNG", "CT Lung", "Lung"),
    ("PET", "PET", "PET"),
    ("DTI", "DTI", "DTI"),
)


class MonitorPanel(qt.QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self._token = ""
        self._operator_name = ""
        self._monitor_session_id = ""
        self._last_sync_at = None
        self._verified = False
        self._logged_in = False
        self._api_online = True
        self._last_status_failure = ""
        self._auto_verify_pending = False
        self.setStyleSheet(MONITOR_STYLE)
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(7)
        layout.setAlignment(qt.Qt.AlignTop)

        def custom_icon(name, fallback):
            provider = getattr(self.host, "custom_icon", None)
            if provider is not None:
                icon = provider(name)
                if icon is not None and not icon.isNull():
                    return icon
            return self.style().standardIcon(fallback)
        self._custom_icon = custom_icon

        header = qt.QFrame()
        header.setObjectName("MonitorHeader")
        header.setMinimumHeight(88)
        header.setMaximumHeight(88)
        header.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Fixed)
        header_layout = qt.QHBoxLayout(header)
        header_layout.setContentsMargins(10, 7, 10, 7)
        header_layout.setAlignment(qt.Qt.AlignVCenter)
        try:
            logo = qt.QLabel()
            icon = getattr(self.host, "monitor_icon", None)
            if icon is None:
                icon = self.host.parent.icon
            logo.setPixmap(icon.pixmap(48, 48))
            logo.setAlignment(qt.Qt.AlignCenter)
            header_layout.addWidget(logo)
        except Exception:
            pass
        heading = qt.QVBoxLayout()
        heading.setSpacing(1)
        title_row = qt.QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title = qt.QLabel("Gen3DMonitor")
        title.setObjectName("MonitorTitle")
        title_row.addWidget(title)
        title_row.addStretch(1)
        version = qt.QLabel("v1.0")
        version.setStyleSheet("color: #64748B; font-size: 12px;")
        title_row.addWidget(version)
        heading.addLayout(title_row)
        subtitle = qt.QLabel("Clinical Team Usage Monitor")
        subtitle.setObjectName("MonitorSubtitle")
        heading.addWidget(subtitle)
        heading.setAlignment(qt.Qt.AlignVCenter)
        header_layout.addLayout(heading)
        header_layout.addStretch(1)
        header_status = qt.QVBoxLayout()
        header_status.setSpacing(1)
        self.headerStatusText = qt.QLabel("● Offline")
        self.headerStatusText.setAlignment(qt.Qt.AlignCenter)
        self.headerStatusText.setFixedSize(120, 32)
        self.headerStatusText.setStyleSheet("QLabel { color: #B91C1C; background: #FEE2E2; border: 1px solid #FCA5A5; border-radius: 18px; padding: 6px 14px; font-size: 14px; font-weight: 600; }")
        self.headerUpdatedText = qt.QLabel("Last Updated: —")
        self.headerUpdatedText.setAlignment(qt.Qt.AlignRight)
        self.headerUpdatedText.setStyleSheet("color: #344054; font-size: 13px;")
        header_status.addWidget(self.headerStatusText)
        header_status.addWidget(self.headerUpdatedText)
        header_status.setAlignment(qt.Qt.AlignVCenter | qt.Qt.AlignRight)
        # Header status is intentionally shown in Scene and Controls only;
        # keep these widgets for internal state but do not add them to the
        # header layout.
        self.headerStatusText.visible = False
        self.headerUpdatedText.visible = False
        # The host/Slicer module already provides the extension identity; keep
        # the remote UI focused on workflow content without a duplicate header.
        header.visible = False

        acknowledgement = ctk.ctkCollapsibleButton()
        acknowledgement.text = "Acknowledgement"
        acknowledgement.collapsed = True
        acknowledgement.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Maximum)
        acknowledgement.setFixedHeight(30)
        acknowledgement.setStyleSheet("ctkCollapsibleButton { border-top: 1px solid #8ED8BA; padding-top: 6px; margin-top: 3px; }")
        acknowledgement_text = qt.QLabel("<b>Gen3DMonitor v1.0</b> - Clinical workflow monitoring shell.<br><br>Built for medical teams to review authenticated workflow usage. Monitoring metrics and slice-level audit views will be added through the API in a later phase.")
        acknowledgement_text.wordWrap = True
        acknowledgement_text.setStyleSheet("color: #344054; font-size: 11px; padding: 6px 8px 8px 8px;")
        qt.QVBoxLayout(acknowledgement).addWidget(acknowledgement_text)
        layout.addWidget(acknowledgement)
        self.acknowledgementSection = acknowledgement

        auth = ctk.ctkCollapsibleButton()
        auth.text = "Access"
        auth.collapsed = False
        auth.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Preferred)
        auth.setStyleSheet("ctkCollapsibleButton { border-top: 1px solid #8ED8BA; padding-top: 6px; margin-top: 3px; }")
        auth_form = qt.QFormLayout(auth)
        auth_form.setContentsMargins(8, 8, 8, 8)
        key_row = qt.QWidget()
        key_layout = qt.QHBoxLayout(key_row)
        key_layout.setContentsMargins(0, 0, 0, 0)
        key_layout.setSpacing(5)
        self.tokenEdit = qt.QLineEdit()
        self.tokenEdit.setEchoMode(qt.QLineEdit.Password)
        self.tokenEdit.setPlaceholderText("Access token")
        self.tokenEdit.setText(str(slicer.app.settings().value("Gen3DMonitor/AccessToken", "") or ""))
        self.verifyButton = qt.QPushButton("Verify")
        self.verifyButton.setFixedWidth(78)
        self.verifyButton.connect("clicked()", self.verify_token)
        self.verifiedMark = qt.QLabel("✓")
        self.verifiedMark.setAlignment(qt.Qt.AlignCenter)
        self.verifiedMark.setFixedSize(24, 24)
        self.verifiedMark.setStyleSheet("QLabel { color: #16A34A; font-size: 18px; font-weight: bold; }")
        self.verifiedMark.visible = False
        self.editToken = qt.QToolButton()
        self.editToken.setText("✎")
        self.editToken.setToolTip("Edit access token")
        self.editToken.setFixedSize(28, 26)
        self.editToken.visible = False
        self.editToken.connect("clicked()", self.edit_token)
        key_layout.addWidget(self.tokenEdit, 1)
        key_layout.addWidget(self.verifyButton)
        key_layout.addWidget(self.verifiedMark)
        key_layout.addWidget(self.editToken)
        auth_form.addRow("Access token", key_row)
        self.authHint = qt.QLabel("")
        self.authHint.setProperty("monitorHint", True)
        self.authHint.visible = False
        auth_form.addRow(self.authHint)
        layout.addWidget(auth)
        self.accessSection = auth

        self.sessionRow = qt.QWidget()
        session_layout = qt.QHBoxLayout(self.sessionRow)
        session_layout.setContentsMargins(0, 0, 0, 0)
        session_layout.setSpacing(5)
        session_layout.setAlignment(qt.Qt.AlignCenter)
        self.loginButton = qt.QPushButton("Login")
        self.logoutButton = qt.QPushButton("Logout")
        self.loginButton.setIcon(self._custom_icon("play", qt.QStyle.SP_DialogApplyButton))
        self.logoutButton.setIcon(self._custom_icon("logout", qt.QStyle.SP_DialogCancelButton))
        for button in (self.loginButton, self.logoutButton):
            button.setMinimumWidth(112)
            button.setMinimumHeight(34)
            button.setIconSize(qt.QSize(20, 20))
        self.loginButton.setStyleSheet(
            "QPushButton { background: #DCFCE7; color: #166534; border: 1px solid #86EFAC; "
            "border-radius: 6px; font-weight: 600; } "
            "QPushButton:hover { background: #BBF7D0; border: 2px solid #22C55E; } "
            "QPushButton:disabled { background: #F1F5F9; color: #94A3B8; border: 1px solid #CBD5E1; }"
        )
        self.logoutButton.visible = False
        self.loginButton.enabled = False
        self.logoutButton.enabled = False
        self.loginButton.connect("clicked()", self.login)
        self.logoutButton.connect("clicked()", self.logout)
        session_layout.addWidget(self.loginButton)
        self.sessionRow.visible = False
        layout.addWidget(self.sessionRow)

        self.actionsSection = qt.QWidget()
        self.actionsSection.setObjectName("ActionsSection")
        self.actionsSection.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Maximum)
        self.actionsSection.setStyleSheet("QWidget#ActionsSection { border-top: 1px solid #8ED8BA; }")
        actions_layout = qt.QVBoxLayout(self.actionsSection)
        actions_layout.setContentsMargins(8, 6, 8, 6)
        actions_layout.setSpacing(3)
        content_row = qt.QWidget()
        content_layout = qt.QVBoxLayout(content_row)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(10)
        info_column = qt.QWidget()
        info_column.setStyleSheet("QWidget { border: none; background: transparent; }")
        info_layout = qt.QVBoxLayout(info_column)
        info_layout.setContentsMargins(0, 0, 0, 0)
        info_layout.setSpacing(5)
        status_row = qt.QWidget()
        status_row.setStyleSheet("QWidget { border: none; background: transparent; }")
        status_layout = qt.QHBoxLayout(status_row)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(5)
        self.statusDot = qt.QLabel()
        self.statusDot.setFixedSize(10, 10)
        self.statusText = qt.QLabel("Offline")
        self.statusText.setStyleSheet("color: #DC2626; font-weight: 600;")
        status_layout.addWidget(self.statusDot)
        status_layout.addWidget(self.statusText)
        self.syncText = qt.QLabel("Not synced")
        self.syncText.setStyleSheet("color: palette(mid); font-size: 11px;")
        status_layout.addWidget(self.syncText)
        status_layout.addStretch(1)
        info_layout.addWidget(status_row)
        status_row.visible = False
        self.sceneInfo = qt.QLabel("No Uploads")
        self.sceneInfo.setProperty("monitorHint", True)
        self.sceneInfo.wordWrap = True
        self.sceneInfo.setTextFormat(qt.Qt.RichText)
        self.sceneInfo.visible = True
        self.sceneInfo.setAlignment(qt.Qt.AlignCenter)
        self.sceneInfo.setStyleSheet("QLabel { color: #1F2937; font-size: 13px; background: #FFFFFF; border: 1px solid #B8C9D9; border-radius: 8px; padding: 8px; }")
        self.sceneInfo.setMinimumHeight(118)
        info_layout.addWidget(self.sceneInfo)
        action_row = qt.QWidget()
        action_row_layout = qt.QHBoxLayout(action_row)
        action_row_layout.setContentsMargins(0, 0, 0, 0)
        action_row_layout.setSpacing(5)
        self.actionLogout = qt.QToolButton()
        self.actionReload = qt.QToolButton()
        self.actionSave = qt.QToolButton()
        self.actionImport = qt.QToolButton()
        self.actionClose = qt.QToolButton()
        for button in (self.actionLogout, self.actionReload, self.actionSave,
                       self.actionImport, self.actionClose):
            button.setToolButtonStyle(qt.Qt.ToolButtonTextUnderIcon)
        self.actionLogout.text = "Logout"
        self.actionReload.text = "Reload\n(Ctrl + R)"
        self.actionSave.text = "Save"
        self.actionImport.text = "Import Scene"
        self.actionClose.text = "Close Scene"
        self.actionLogout.setIcon(self._custom_icon("logout", qt.QStyle.SP_DialogCancelButton))
        self.actionSave.setIcon(self._custom_icon("save", qt.QStyle.SP_DialogSaveButton))
        self.actionImport.setIcon(self._custom_icon("play", qt.QStyle.SP_DialogOpenButton))
        self.actionClose.setIcon(self._custom_icon("remove", qt.QStyle.SP_TrashIcon))
        # Keep the action row visibly touch-friendly.  The panel-wide style has
        # a compact QPushButton rule, so set the height in each button's own
        # stylesheet as well as its size policy; otherwise Qt can render the
        # row at the compact 24 px height on some Slicer themes.
        action_button_style = (
            "QToolButton { min-height: 60px; max-height: 60px; "
            "padding: 3px 10px; border: 1px solid #8ED8BA; "
            "border-radius: 6px; background: palette(button); color: palette(button-text); "
            "text-align: center; } QToolButton:hover { border: 2px solid #0F766E; } "
            "QToolButton:pressed { padding-top: 5px; }"
        )
        self.actionLogout.setStyleSheet(action_button_style + " QToolButton { background: #DC2626; color: white; border: 1px solid #B91C1C; }")
        self.actionReload.setStyleSheet(action_button_style)
        self._save_button_style = action_button_style + " QToolButton { background: #16A34A; color: white; border: 1px solid #15803D; }"
        self.actionSave.setStyleSheet(self._save_button_style)
        self.actionImport.setStyleSheet(action_button_style)
        self.actionClose.setStyleSheet(action_button_style + " QToolButton { background: #F59E0B; color: #111827; border: 1px solid #D97706; }")
        for button in (self.actionLogout, self.actionReload, self.actionSave,
                       self.actionImport, self.actionClose):
            button.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Fixed)
            button.setMinimumHeight(60)
            button.setMaximumHeight(60)
            button.setLayoutDirection(qt.Qt.LeftToRight)
        for button in (self.actionLogout, self.actionReload, self.actionSave, self.actionImport, self.actionClose):
            button.setIconSize(qt.QSize(24, 24))
        reload_font = self.actionReload.font
        reload_font.setPixelSize(12)
        self.actionReload.font = reload_font
        self.actionLogout.connect("clicked()", self.logout)
        self.actionReload.setIcon(self._custom_icon("reload", qt.QStyle.SP_BrowserReload))
        self.actionReload.setToolTip("Reload the installed extension and latest API UI (Ctrl+R)")
        self.actionReload.connect("clicked()", self.reload_ui)
        self.reloadShortcut = qt.QShortcut(qt.QKeySequence("Ctrl+R"), self.actionReload)
        self.reloadShortcut.setAutoRepeat(False)
        self.reloadShortcut.connect("activated()", self._reload_shortcut)
        self.reloadShortcut.connect("activatedAmbiguously()", self._reload_shortcut)
        self.actionSave.connect("clicked()", self.save_scene)
        self.actionImport.connect("clicked()", self.import_scene)
        self.actionClose.connect("clicked()", self.close_scene)
        action_row_layout.addWidget(self.actionLogout)
        action_row_layout.addWidget(self.actionReload)
        action_row_layout.addWidget(self.actionSave)
        action_row_layout.addWidget(self.actionImport)
        action_row_layout.addWidget(self.actionClose)
        content_layout.addWidget(info_column)
        content_layout.addWidget(action_row)
        actions_layout.addWidget(content_row)
        self.actionsSection.visible = False
        layout.addWidget(self.actionsSection)

        self.editorSection = qt.QWidget()
        self.editorSection.setObjectName("EditorSection")
        self.editorSection.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Maximum)
        self.editorSection.setStyleSheet("QWidget#EditorSection { border-top: 1px solid #8ED8BA; }")
        editor_layout = qt.QVBoxLayout(self.editorSection)
        editor_layout.setContentsMargins(8, 6, 8, 6)
        editor_layout.setSpacing(5)
        self.editorStartButton = qt.QPushButton("Get Started")
        self.editorStartButton.setMinimumHeight(40)
        self.editorStartButton.setStyleSheet("QPushButton { min-height: 40px; background: #1976D2; color: white; border: 1px solid #125AA0; border-radius: 6px; } QPushButton:hover { background: #1565C0; border: 2px solid #0F4C81; }")
        self.editorStartButton.connect("clicked()", self.start_patient_session)
        editor_layout.addWidget(self.editorStartButton)
        navigation = qt.QHBoxLayout()
        navigation.setSpacing(8)
        # Use text arrows rather than theme icons: Slicer's dark icon palette
        # can make standard arrow icons disappear on the blue navigation bar.
        self.previousSlice = qt.QPushButton("◀  Prev")
        self.nextSlice = qt.QPushButton("Next  ▶")
        self.previousSlice.setToolTip("Previous slice: comma (,) or <")
        self.nextSlice.setToolTip("Next slice: period (.) or >")
        # Qt may report the symbol or the underlying shifted punctuation key.
        self.navigationShortcuts = []
        for button, keys in ((self.previousSlice, (qt.Qt.Key_Comma, "<", "Shift+<", "Shift+,")),
                             (self.nextSlice, (qt.Qt.Key_Period, ">", "Shift+>", "Shift+."))):
            for key in keys:
                navigation_key = qt.QShortcut(qt.QKeySequence(key), button)
                navigation_key.setAutoRepeat(False)
                navigate = lambda target=button: self._slice_shortcut(target)
                navigation_key.connect("activated()", navigate)
                navigation_key.connect("activatedAmbiguously()", navigate)
                self.navigationShortcuts.append(navigation_key)
        self.sliceInput = qt.QSpinBox()
        self.sliceInput.setRange(1, 999999)
        self.sliceInput.setAlignment(qt.Qt.AlignCenter)
        self.sliceInput.setMinimumHeight(32)
        self.sliceInput.setMinimumWidth(100)
        self.sliceInput.setToolTip("Enter a 1-based axial slice number")
        self.previousSlice.setMinimumHeight(32)
        self.nextSlice.setMinimumHeight(32)
        self.previousSlice.setMinimumWidth(96)
        self.nextSlice.setMinimumWidth(96)
        nav_style = "QPushButton { background: #1976D2; color: white; border: 1px solid #125AA0; border-radius: 6px; padding: 5px 12px; font-weight: 600; } QPushButton:hover { background: #1565C0; border: 2px solid #0F4C81; } QPushButton:disabled { background: #E5E7EB; color: #6B7280; border: 1px solid #D1D5DB; }"
        self.previousSlice.setStyleSheet(nav_style)
        self.nextSlice.setStyleSheet(nav_style)
        self.previousSlice.setIcon(qt.QIcon())
        self.nextSlice.setIcon(qt.QIcon())
        navigation.addWidget(self.previousSlice)
        navigation.addWidget(self.sliceInput, 1)
        navigation.addWidget(self.nextSlice)
        editor_layout.addLayout(navigation)
        range_row = qt.QHBoxLayout()
        range_row.setSpacing(8)
        self.startSliceLabel = qt.QLabel("Start slice: —")
        self.endSliceLabel = qt.QLabel("End slice: —")
        self.startSliceLabel.visible = False
        self.endSliceLabel.visible = False
        self.startCorrection = qt.QPushButton("Start Slice")
        self.endCorrection = qt.QPushButton("Stop Slice")
        self.sliceActionButton = qt.QPushButton("Start Slice")
        self.sliceActionButton.setMinimumHeight(36)
        self.sliceActionButton.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Fixed)
        self.sliceActionButton.connect("clicked()", self.toggle_slice)
        self.sliceShortcut = qt.QShortcut(qt.QKeySequence("Space"), self.sliceActionButton)
        self.sliceShortcut.setAutoRepeat(False)
        self.sliceShortcut.connect("activated()", lambda: self._slice_shortcut(self.sliceActionButton))
        range_row.addWidget(self.sliceActionButton)
        self.sliceIntersections = None
        main_window = slicer.util.mainWindow()
        if main_window is not None:
            action = next((item for item in main_window.findChildren(qt.QAction)
                           if item.checkable and str(item.toolTip).startswith(
                               "Toggle slice intersection visibility")), None)
            if action is not None:
                self.sliceIntersections = qt.QToolButton()
                self.sliceIntersections.setText("Coordinates")
                self.sliceIntersections.setIcon(action.icon)
                self.sliceIntersections.setToolTip(action.toolTip)
                self.sliceIntersections.setCheckable(True)
                self.sliceIntersections.setChecked(action.checked)
                self.sliceIntersections.setToolButtonStyle(qt.Qt.ToolButtonTextBesideIcon)
                self.sliceIntersections.connect("clicked()", action.trigger)
                action.connect("toggled(bool)", self.sliceIntersections.setChecked)
                self.sliceIntersections.setMinimumHeight(36)
                self.sliceIntersections.setFocusPolicy(qt.Qt.NoFocus)
                range_row.addWidget(self.sliceIntersections)
        editor_layout.addLayout(range_row)
        editor_controls = qt.QHBoxLayout()
        editor_controls.setSpacing(10)
        label_column = qt.QVBoxLayout()
        label_column.setSpacing(0)
        self._slice_labels = None
        self._label_plane = None
        self.sliceLabelCount = qt.QLabel("Slice labels: —")
        self.sliceLabelCount.setStyleSheet("font-weight: 600; color: #1E3A5F;")
        label_column.addWidget(self.sliceLabelCount)
        self.labelSearch = qt.QLineEdit()
        self.labelSearch.setPlaceholderText("Search labels…")
        self.labelSearch.setMinimumHeight(28)
        self.labelSearch.setStyleSheet("QLineEdit { border: 1px solid #9CA3AF; border-bottom: 1px solid #CBD5E1; border-radius: 6px 6px 0px 0px; padding: 4px 7px; background: #FFFFFF; }")
        self.labelSearch.connect("textChanged(QString)", self._filter_labels)
        label_column.addWidget(self.labelSearch)
        self.labelList = qt.QListWidget()
        self.labelList.setMinimumHeight(170)
        self.labelList.setMinimumWidth(220)
        self._style_label_selection(None)
        self.labelList.connect("currentRowChanged(int)", self.select_editor_label)
        self.host._monitor_segment_selection_callback = self._select_label_segment
        label_column.addWidget(self.labelList)
        self._label_eyes = {}
        self._label_names = {}
        self._eye_icons = {visible: self._label_eye_icon(visible) for visible in (True, False)}
        display_controls = qt.QHBoxLayout()
        self.labelVisibility = qt.QPushButton("Show all")
        self.labelVisibility.setToolTip("Show or hide all listed labels, including Body and labels outside the search results.")
        self.labelVisibility.connect("clicked()", self._toggle_all_label_visibility)
        display_controls.addWidget(self.labelVisibility)
        label_column.addLayout(display_controls)
        editor_controls.addLayout(label_column, 3)
        tool_grid = qt.QGridLayout()
        tool_grid.setContentsMargins(0, 0, 0, 0)
        tool_grid.setHorizontalSpacing(6)
        tool_grid.setVerticalSpacing(6)
        tool_grid.setColumnStretch(0, 1)
        tool_grid.setColumnStretch(1, 1)
        self.mouseTool = qt.QPushButton("Mouse\n(Q)")
        self.mouseTool.setToolTip("Hover over a label in Red and press D to select it before or during correction.")
        self.paintTool = qt.QPushButton("Paint\n(A)")
        self.eraseTool = qt.QPushButton("Erase\n(S)")
        self.undoTool = qt.QPushButton("Undo\n(Ctrl+Z)")
        self.redoTool = qt.QPushButton("Redo\n(Ctrl+Y)")
        self.mouseTool.setIcon(self._custom_icon("mouse", qt.QStyle.SP_TitleBarMenuButton))
        self.paintTool.setIcon(self._custom_icon("paint", qt.QStyle.SP_DialogApplyButton))
        self.eraseTool.setIcon(self._custom_icon("erase", qt.QStyle.SP_TrashIcon))
        self.undoTool.setIcon(self._custom_icon("undo", qt.QStyle.SP_ArrowBack))
        self.redoTool.setIcon(self._custom_icon("redo", qt.QStyle.SP_ArrowForward))
        self._active_tool_name = None
        for button in (self.mouseTool, self.paintTool, self.eraseTool, self.undoTool, self.redoTool):
            button.setFixedSize(84, 84)
            button.setLayoutDirection(qt.Qt.LeftToRight)
        self._apply_tool_styles()
        tool_grid.addWidget(self.mouseTool, 0, 0)
        tool_grid.addWidget(self.paintTool, 0, 1)
        tool_grid.addWidget(self.eraseTool, 1, 0)
        tool_grid.addWidget(self.undoTool, 2, 0)
        tool_grid.addWidget(self.redoTool, 2, 1)
        self.mouseTool.connect("clicked()", lambda: self.activate_editor_effect(None))
        self.paintTool.connect("clicked()", lambda: self.activate_editor_effect("Paint"))
        self.eraseTool.connect("clicked()", lambda: self.activate_editor_effect("Erase"))
        self.undoTool.connect("clicked()", self.undo_editor)
        self.redoTool.connect("clicked()", self.redo_editor)
        self.historyShortcuts = []
        for button, key in ((self.undoTool, "Ctrl+Z"), (self.redoTool, "Ctrl+Y")):
            shortcut = qt.QShortcut(qt.QKeySequence(key), button)
            shortcut.setAutoRepeat(False)
            trigger = lambda target=button: self._slice_shortcut(target, history=True)
            shortcut.connect("activated()", trigger)
            shortcut.connect("activatedAmbiguously()", trigger)
            self.historyShortcuts.append(shortcut)
        # Application scope lets the tools work while the Red slice view has
        # focus.  The callbacks still verify that correction is active, so
        # these keys do not affect normal typing before a slice is started.
        try:
            self.mouseShortcut = qt.QShortcut(qt.QKeySequence("Q"), self)
            self.paintShortcut = qt.QShortcut(qt.QKeySequence("A"), self)
            self.eraseShortcut = qt.QShortcut(qt.QKeySequence("S"), self)
            for shortcut in (self.mouseShortcut, self.paintShortcut, self.eraseShortcut):
                shortcut.setContext(qt.Qt.ApplicationShortcut)
            self.mouseShortcut.connect("activated()", lambda: self.activate_editor_effect(None))
            self.paintShortcut.connect("activated()", lambda: self.activate_editor_effect("Paint"))
            self.eraseShortcut.connect("activated()", lambda: self.activate_editor_effect("Erase"))
        except Exception:
            self.mouseShortcut = self.paintShortcut = self.eraseShortcut = None
        editor_controls.addLayout(tool_grid, 2)
        editor_layout.addLayout(editor_controls)
        self.brushSizeRow = qt.QWidget()
        brush_layout = qt.QHBoxLayout(self.brushSizeRow)
        brush_layout.setContentsMargins(0, 4, 0, 0)
        brush_layout.setSpacing(6)
        brush_layout.addWidget(qt.QLabel("Brush / erase size (mm)"))
        self.brushSizeSlider = qt.QSlider(qt.Qt.Horizontal)
        self.brushSizeSlider.setRange(1, 100)
        self.brushSizeSlider.setValue(5)
        self.brushSizeSlider.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Fixed)
        self.brushSizeValue = qt.QSpinBox()
        self.brushSizeValue.setRange(1, 100)
        self.brushSizeValue.setValue(5)
        self.brushSizeValue.setSuffix(" mm")
        self.brushSizeValue.setFixedWidth(76)
        brush_layout.addWidget(self.brushSizeSlider, 1)
        brush_layout.addWidget(self.brushSizeValue)
        self.brushSizeSlider.connect("valueChanged(int)", self._brush_slider_changed)
        self.brushSizeValue.connect("valueChanged(int)", self._brush_value_changed)
        self.brushSizeRow.visible = False
        editor_layout.addWidget(self.brushSizeRow)
        self.editorHint = qt.QLabel("Select Start Slice to begin correction timing.")
        self.editorHint.setProperty("monitorHint", True)
        self.editorHint.wordWrap = True
        self.editorHint.visible = False
        self.segmentEditorWidget = None
        self._editor_shown = False
        try:
            self.segmentEditorWidget = slicer.qMRMLSegmentEditorWidget()
            self.segmentEditorWidget.setMinimumHeight(1)
            try:
                for table in self.segmentEditorWidget.findChildren(qt.QTableView):
                    table.setMinimumHeight(260)
            except Exception:
                pass
            # Do not bind the native editor while the panel is being created.
            # Slicer may not have a scene (or SolidBody) yet; configuring it at
            # that point emits SetSourceVolumeNode warnings and leaves the
            # widget in a partially initialized state.  _show_editor() retries
            # after the patient scene is available.
            if self.host.has_scene():
                if not self.host.configure_segment_editor(self.segmentEditorWidget):
                    self.editorHint.text = "No SolidBody segmentation is available in this scene."
            editor_layout.addWidget(self.segmentEditorWidget)
            self.segmentEditorWidget.visible = False
        except Exception as error:
            self.editorHint.text = "Segment Editor unavailable: %s" % error
        self.previousSlice.connect("clicked()", self.previous_slice)
        self.nextSlice.connect("clicked()", self.next_slice)
        self.sliceInput.connect("valueChanged(int)", self.go_to_slice)
        self.startCorrection.connect("clicked()", self.start_slice)
        self.endCorrection.connect("clicked()", self.end_slice)
        self.editorSection.visible = False
        layout.addWidget(self.editorSection)
        self._set_editor_content_visible(False)

        self.ctDisplaySection = qt.QWidget()
        self.ctDisplaySection.setObjectName("CTDisplaySection")
        self.ctDisplaySection.setStyleSheet(
            "QWidget#CTDisplaySection { border-top: 1px solid #8ED8BA; }"
        )
        display_layout = qt.QVBoxLayout(self.ctDisplaySection)
        display_layout.setContentsMargins(8, 6, 8, 6)
        display_heading = qt.QHBoxLayout()
        display_title = qt.QLabel("CT Display")
        display_title.setStyleSheet("font-weight: 600;")
        display_heading.addWidget(display_title, 1)
        self.ctDefaultStatus = qt.QLabel()
        self.ctDefaultStatus.setProperty("monitorHint", True)
        display_heading.addWidget(self.ctDefaultStatus)
        self.ctMakeDefault = qt.QPushButton("Make Default")
        self.ctMakeDefault.setToolTip("Apply these display settings whenever a CT scene is imported on this workstation.")
        self.ctMakeDefault.connect("clicked()", self._save_ct_display_default)
        self.ctRestoreOriginal = qt.QPushButton("Restore Original")
        self.ctRestoreOriginal.setToolTip("Restore the display settings loaded with this scene.")
        self.ctRestoreOriginal.connect("clicked()", self._restore_original_ct_display)
        display_heading.addWidget(self.ctRestoreOriginal)
        display_heading.addWidget(self.ctMakeDefault)
        display_layout.addLayout(display_heading)

        display_layout.addWidget(qt.QLabel("Presets"))
        preset_row = qt.QHBoxLayout()
        preset_row.setSpacing(4)
        for preset_id, label, icon_name in CT_DISPLAY_PRESETS:
            button = qt.QToolButton()
            button.setObjectName("MonitorPreset_" + preset_id)
            button.setText(label)
            button.setToolTip(label)
            icon = qt.QIcon(":/Icons/WindowLevelPreset-" + icon_name + ".png")
            if not icon.isNull():
                button.setIcon(icon)
                button.setIconSize(qt.QSize(32, 32))
            button.setSizePolicy(qt.QSizePolicy.Ignored, qt.QSizePolicy.Fixed)
            button.setMinimumSize(30, 39)
            button.connect("clicked()", lambda preset=preset_id: self._apply_ct_preset(preset))
            preset_row.addWidget(button, 1)
        display_layout.addLayout(preset_row)
        self.ctWindowLevel = slicer.qMRMLWindowLevelWidget()
        display_layout.addWidget(self.ctWindowLevel)
        self._display_volume = None
        self._original_ct_displays = {}
        self.ctDisplaySection.hide()
        layout.addWidget(self.ctDisplaySection)

        self.monitorSection = qt.QWidget()
        self.monitorSection.setObjectName("MonitorSection")
        self.monitorSection.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Preferred)
        self.monitorSection.setStyleSheet("QWidget#MonitorSection { border-top: 1px solid #8ED8BA; }")
        monitor_layout = qt.QVBoxLayout(self.monitorSection)
        monitor_layout.setContentsMargins(8, 6, 8, 6)
        self.monitorText = qt.QPlainTextEdit()
        self.monitorText.setReadOnly(True)
        self.monitorText.setMinimumHeight(260)
        self.monitorText.setMaximumHeight(560)
        self.monitorText.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Expanding)
        self.monitorText.setLineWrapMode(qt.QPlainTextEdit.NoWrap)
        self.monitorText.setPlaceholderText("Saved session data will appear here.")
        monitor_layout.addWidget(self.monitorText)
        self.monitorSection.visible = False
        layout.addWidget(self.monitorSection)

        self.sessionsSection = qt.QWidget()
        self.sessionsSection.setObjectName("SessionsSection")
        self.sessionsSection.setStyleSheet("QWidget#SessionsSection { border-top: 1px solid #8ED8BA; }")
        self.sessionsSection.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Maximum)
        session_layout = qt.QVBoxLayout(self.sessionsSection)
        session_layout.setContentsMargins(8, 6, 8, 6)
        self.sessionDayLabel = qt.QLabel("")
        self.sessionDayLabel.setStyleSheet("color: palette(mid); font-size: 11px;")
        session_layout.addWidget(self.sessionDayLabel)
        self.sessionsTable = qt.QTableWidget(0, 2)
        self.sessionsTable.setHorizontalHeaderLabels(["Login", "Logout"])
        self.sessionsTable.setEditTriggers(qt.QAbstractItemView.NoEditTriggers)
        self.sessionsTable.setSelectionMode(qt.QAbstractItemView.NoSelection)
        self.sessionsTable.setMinimumHeight(75)
        try:
            self.sessionsTable.horizontalHeader().setStretchLastSection(True)
            self.sessionsTable.horizontalHeader().setSectionResizeMode(0, qt.QHeaderView.ResizeToContents)
        except Exception:
            pass
        session_layout.addWidget(self.sessionsTable)
        self.sessionsSection.visible = False
        layout.addWidget(self.sessionsSection)

        # Keep the four workflow sections permanently expanded.  The CTK
        # collapse signal is guarded as well so themes cannot hide content.
        self.dashboard = qt.QLabel("")
        self.dashboard.setProperty("monitorHint", True)
        self.dashboard.wordWrap = True
        self.dashboard.visible = False
        layout.addWidget(self.dashboard)
        self.updateInfo = qt.QLabel("")
        self.updateInfo.setStyleSheet("color: palette(mid); font-size: 10px; padding: 3px 2px;")
        self.updateInfo.setAlignment(qt.Qt.AlignRight)
        layout.addWidget(self.updateInfo)
        self.metadataTimer = qt.QTimer()
        # MRML metadata can change while the user is editing.  Poll lightly so
        # the log reflects those changes within about one second without
        # adding an MRML observer to the remotely supplied UI.
        self.metadataTimer.setInterval(1000)
        self.metadataTimer.connect("timeout()", self._refresh_metadata_clock)
        self.metadataTimer.start()
        self.syncTimer = qt.QTimer()
        # Cloud sync and monitoring-copy autosave run every five minutes.
        self.syncTimer.setInterval(300000)
        self.syncTimer.connect("timeout()", self._sync_monitor_data)
        self.statusTimer = qt.QTimer()
        # Internet-only status check; do not poll the Vercel API every few
        # seconds.  The first check runs immediately below, then repeats every
        # two minutes and marks Offline only on an actual failed probe.
        self.statusTimer.setInterval(120000)
        self.statusTimer.connect("timeout()", self._check_api_health)
        self.statusTimer.start()
        self._status(True)
        self._check_api_health()
        self._refresh_update_info()
        stored_token = str(self.tokenEdit.text or "").strip()
        if stored_token:
            # Restore the saved access state locally. Refresh must not ask the
            # user to verify again; verification is only for a newly edited
            # token. The active-session flag determines whether we restore the
            # logged-in actions or the Login screen.
            self._token = stored_token
            self._verified = True
            self.tokenEdit.setReadOnly(True)
            self.verifyButton.visible = False
            self.verifiedMark.visible = True
            self.editToken.visible = True
            self.sessionRow.visible = True
            self.loginButton.enabled = True
            self.authHint.text = "Token saved. Click Login to start monitoring."
            self.authHint.visible = True
            self._monitor_session_id = getattr(self.host, "_monitor_session_id", "")
            if self._monitor_session_id:
                self._resume_existing_session = True
                self.login()

    def _action_popup(self, title, message, action_text):
        """Show a centered, consistent Gen3D-style confirmation popup."""
        dialog = qt.QDialog(slicer.util.mainWindow())
        dialog.setWindowTitle(str(title))
        dialog.setModal(True)
        dialog.setMinimumWidth(360)
        dialog.setStyleSheet(
            "QDialog { background: #FFFFFF; }"
            "QLabel#PopupBrand { color: #16324F; font-size: 16px; font-weight: 600; }"
            "QLabel#PopupSubtitle { color: #64748B; font-size: 11px; }"
            "QLabel#PopupTitle { color: #16324F; font-size: 15px; font-weight: 600; }"
            "QLabel#PopupMessage { color: #263238; font-size: 12px; padding: 4px; }"
            "QPushButton { min-height: 34px; min-width: 150px; padding: 5px 18px; "
            "border: 1px solid #188B57; border-radius: 6px; background: #16A34A; color: white; font-weight: 600; }"
            "QPushButton:hover { background: #15803D; border: 2px solid #0F6B32; }"
        )
        outer = qt.QVBoxLayout(dialog)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(8)
        brand = qt.QHBoxLayout()
        try:
            icon = qt.QLabel()
            monitor_icon = getattr(self.host, "monitor_icon", None)
            if monitor_icon is not None:
                icon.setPixmap(monitor_icon.pixmap(38, 38))
                brand.addWidget(icon, 0)
        except Exception:
            pass
        brand_text = qt.QVBoxLayout()
        brand_title = qt.QLabel("Gen3DMonitor")
        brand_title.setObjectName("PopupBrand")
        brand_subtitle = qt.QLabel("Clinical Team Usage Monitor")
        brand_subtitle.setObjectName("PopupSubtitle")
        brand_text.addWidget(brand_title)
        brand_text.addWidget(brand_subtitle)
        brand.addLayout(brand_text, 1)
        outer.addLayout(brand)
        separator = qt.QFrame()
        separator.setFrameShape(qt.QFrame.HLine)
        separator.setStyleSheet("QFrame { color: #B8C9D9; }")
        outer.addWidget(separator)
        heading = qt.QHBoxLayout()
        title_label = qt.QLabel(str(title))
        title_label.setObjectName("PopupTitle")
        heading.addWidget(title_label, 1)
        outer.addLayout(heading)
        body = qt.QLabel(str(message))
        body.setObjectName("PopupMessage")
        body.wordWrap = True
        outer.addWidget(body)
        action_row = qt.QHBoxLayout()
        action_row.setAlignment(qt.Qt.AlignCenter)
        action = qt.QPushButton(str(action_text))
        action_row.addWidget(action, 0, qt.Qt.AlignCenter)
        outer.addLayout(action_row)
        action.connect("clicked()", dialog.accept)
        dialog.exec_()
        return bool(dialog.result() == qt.QDialog.Accepted)

    def _session_choice_popup(self):
        """Offer the appropriate first-time or resume action after import."""
        data = getattr(self.host, "monitor_data", lambda: {})() or {}
        started = bool(isinstance(data, dict) and data.get("started_at"))
        action_text = "Continue" if started else "Get Started"
        title = "Continue monitoring" if started else "Start monitoring"
        message = (
            "This scene already has a saved monitoring session. Continue from the saved slice and keep the existing timing data."
            if started else
            "Start monitoring this scene now. The current correction session will begin at slice 1."
        )
        dialog = qt.QDialog(slicer.util.mainWindow())
        dialog.setWindowTitle("Gen3DMonitor")
        dialog.setModal(True)
        dialog.setMinimumWidth(360)
        dialog.setStyleSheet(
            "QDialog { background: #FFFFFF; }"
            "QLabel#ChoiceBrand { color: #16324F; font-size: 16px; font-weight: 600; }"
            "QLabel#ChoiceTitle { color: #16324F; font-size: 15px; font-weight: 600; }"
            "QLabel#ChoiceMessage { color: #263238; font-size: 12px; padding: 4px; }"
            "QPushButton { min-height: 38px; min-width: 150px; padding: 5px 18px; border: 1px solid #188B57; border-radius: 6px; background: #16A34A; color: white; font-weight: 600; }"
            "QPushButton:hover { background: #15803D; border: 2px solid #0F6B32; }"
        )
        outer = qt.QVBoxLayout(dialog)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(8)
        brand = qt.QHBoxLayout()
        icon = qt.QLabel(dialog)
        icon.setPixmap(self.host.monitor_icon.pixmap(38, 38))
        brand.addWidget(icon, 0)
        brand_title = qt.QLabel("Gen3DMonitor", dialog)
        brand_title.setObjectName("ChoiceBrand")
        brand.addWidget(brand_title, 1)
        outer.addLayout(brand)
        separator = qt.QFrame()
        separator.setFrameShape(qt.QFrame.HLine)
        outer.addWidget(separator)
        choice_title = qt.QLabel(title, dialog)
        choice_title.setObjectName("ChoiceTitle")
        outer.addWidget(choice_title)
        choice_message = qt.QLabel(message, dialog)
        choice_message.setObjectName("ChoiceMessage")
        choice_message.setWordWrap(True)
        outer.addWidget(choice_message)
        buttons = qt.QHBoxLayout()
        buttons.setAlignment(qt.Qt.AlignCenter)
        action = qt.QPushButton(action_text, dialog)
        buttons.addWidget(action, 0, qt.Qt.AlignCenter)
        outer.addLayout(buttons)
        action.connect("clicked()", dialog.accept)
        dialog.exec_()
        if dialog.result() == qt.QDialog.Accepted:
            self.start_patient_session()

    def _claim_save_shortcut(self):
        """Prevent Slicer's competing Ctrl+S action from becoming ambiguous."""
        self._disabled_save_actions = []
        try:
            main_window = slicer.util.mainWindow()
            for action in main_window.findChildren(qt.QAction):
                shortcut = action.shortcut()
                value = str(shortcut.toString()) if shortcut is not None else ""
                if value.replace(" ", "").lower() in ("ctrl+s", "control+s"):
                    self._disabled_save_actions.append((action, bool(action.enabled)))
                    action.enabled = False
        except Exception:
            self._disabled_save_actions = []

    def _restore_save_shortcuts(self):
        for action, was_enabled in getattr(self, "_disabled_save_actions", []):
            try:
                action.enabled = was_enabled
            except Exception:
                pass
        self._disabled_save_actions = []

    def _refresh_update_info(self):
        try:
            local, global_updated = self.host.extension_update_info()
            self.updateInfo.text = "Local: %s    Global: %s" % (local, global_updated)
        except Exception:
            self.updateInfo.text = "Local: —    Global: —"

    def _reload_shortcut(self):
        if (self.actionReload.visible and self.actionReload.enabled
                and slicer.util.selectedModule() == "Gen3DMonitor"):
            self.actionReload.click()

    def reload_ui(self):
        if not self.actionReload.enabled:
            return
        if self._slice_lock_active_for_ui():
            self.end_slice()
        reloader = getattr(self.host, "reload_monitor_ui", None)
        if reloader is not None:
            self.actionReload.enabled = False
            self.actionReload.text = "Reloading…"
            reloader()

    def _refresh_metadata_clock(self):
        if self._logged_in and self.host.has_scene():
            if self._editor_shown and not self.host._slice_lock_active:
                self._refresh_slice_labels()
            self._refresh_scene_actions()
            self._refresh_monitor_data()
            self._refresh_sync_text()
        elif self._display_volume is not None:
            self._refresh_ct_display(False)

    def _refresh_sync_text(self):
        if self._last_sync_at is None:
            return
        seconds = max(0, int((datetime.now().astimezone() - self._last_sync_at).total_seconds()))
        if seconds < 60:
            text = "Synced just now"
        elif seconds < 3600:
            text = "Synced %d minutes ago" % max(1, seconds // 60)
        else:
            text = "Synced %d hours ago" % max(1, seconds // 3600)
        self.syncText.text = text
        self.headerStatusText.text = "● Online" if self._api_online else "● Offline"
        self.headerStatusText.setStyleSheet("QLabel { color: #15803D; background: #DCFCE7; border: 1px solid #86EFAC; border-radius: 18px; padding: 6px 14px; font-size: 14px; font-weight: 600; }" if self._api_online else "QLabel { color: #B91C1C; background: #FEE2E2; border: 1px solid #FCA5A5; border-radius: 18px; padding: 6px 14px; font-size: 14px; font-weight: 600; }")

    def _sync_monitor_data(self, trigger="interval"):
        if not self._logged_in or not self.host.has_scene():
            return
        sync = getattr(self.host, "sync_monitor_data", None)
        getter = getattr(self.host, "monitor_data", None)
        if sync is None or getter is None:
            return
        self.syncText.text = "Syncing…"
        if trigger == "interval":
            autosave = getattr(self.host, "autosave_scene", None)
            if autosave is not None:
                autosave()
        request_id = object()
        self._pending_snapshot = request_id
        def completed(success, value):
            if self._pending_snapshot is request_id:
                self._sync_result(success, value)
        sync(self._token, getter(), trigger, completed)

    def _sync_result(self, success, value):
        if success and isinstance(value, dict) and value.get("synced"):
            self._last_sync_at = datetime.now().astimezone()
            self.syncText.setStyleSheet("color: #16A34A; font-size: 11px;")
            self._refresh_sync_text()
        else:
            self.syncText.text = "Sync unavailable"
            self.syncText.setStyleSheet("color: #B45309; font-size: 11px;")

    def _check_api_health(self):
        checker = getattr(self.host, "check_internet_status", None)
        if checker is None:
            checker = getattr(self.host, "check_monitor_status", None)
        if checker is not None:
            checker(self._status_result)

    def _refresh_monitor_data(self):
        getter = getattr(self.host, "monitor_data", None)
        if getter is None:
            return
        try:
            data = getter() or {}
            if not isinstance(data, dict) or not data:
                self._set_monitor_text("No monitor data recorded yet.")
                return
            lines = ["MONITOR LOG", "=" * 40]
            patient = data.get("patient_id") or data.get("scene_name") or "-"
            lines.append("Patient: %s" % patient)
            started_value = data.get("started_at")
            updated_value = data.get("updated_at")
            last_updated_text = self._relative_monitor_time(updated_value) if updated_value else "No Updates"
            self.headerUpdatedText.text = "Last Updated: %s" % last_updated_text
            lines.append("Started: %s" % (self._format_monitor_time(started_value) if started_value else "Not Started"))
            lines.append("Last updated: %s" % (self._format_monitor_time(updated_value) if updated_value else "No Updates"))
            editor = data.get("editor") if isinstance(data.get("editor"), dict) else {}
            current_slice = editor.get("current_slice")
            lines.append("Current slice: %s" % (int(current_slice) + 1 if current_slice is not None else "-"))
            slices = editor.get("slices") if isinstance(editor.get("slices"), dict) else {}
            lines.append("")
            lines.append("SLICE LOG")
            lines.append("-" * 40)
            if slices:
                def slice_key(value):
                    try:
                        return int(value)
                    except Exception:
                        return str(value)
                for index in sorted(slices, key=slice_key):
                    record = slices.get(index) if isinstance(slices.get(index), dict) else {}
                    duration = float(record.get("duration_seconds", 0.0) or 0.0)
                    visits = int(record.get("visits", 0) or 0)
                    try:
                        display_index = int(index) + 1
                    except Exception:
                        display_index = index
                    lines.append("Slice %s: %.3f seconds | visits: %d" % (display_index, duration, visits))
            else:
                lines.append("No completed slice records yet.")
            self._set_monitor_text("\n".join(lines))
        except Exception as error:
            self._set_monitor_text("Unable to read saved monitor data: %s" % error)

    def _refresh_sessions(self):
        getter = getattr(self.host, "monitor_sessions", None)
        if getter is None or not self._token:
            return
        getter(self._token, self._sessions_result)

    def _sessions_result(self, success, value):
        if not success or not isinstance(value, dict) or not value.get("verified"):
            return
        day = str(value.get("day") or "")
        self.sessionDayLabel.text = "Today: %s | Current operator" % day
        sessions = value.get("sessions") if isinstance(value.get("sessions"), list) else []
        self.sessionsTable.setRowCount(len(sessions))
        for row, session in enumerate(sessions):
            if not isinstance(session, dict):
                session = {}
            self.sessionsTable.setItem(row, 0, qt.QTableWidgetItem(self._format_monitor_time(session.get("login_at"))))
            end = self._format_monitor_time(session.get("logout_at"))
            if session.get("estimated"):
                end += " (estimated)"
            self.sessionsTable.setItem(row, 1, qt.QTableWidgetItem(end))
        self.sessionsSection.visible = True

    def _set_monitor_text(self, text):
        """Update the live log without unexpectedly moving the user's scroll."""
        scrollbar = self.monitorText.verticalScrollBar()
        value_attr = getattr(scrollbar, "value", 0)
        maximum_attr = getattr(scrollbar, "maximum", 0)
        old_value = int(value_attr() if callable(value_attr) else value_attr)
        maximum = int(maximum_attr() if callable(maximum_attr) else maximum_attr)
        was_at_bottom = old_value >= maximum - 2
        self.monitorText.setPlainText(str(text))
        maximum_attr = getattr(scrollbar, "maximum", 0)
        maximum = int(maximum_attr() if callable(maximum_attr) else maximum_attr)
        if was_at_bottom:
            scrollbar.setValue(maximum)
        else:
            scrollbar.setValue(min(old_value, maximum))

    @staticmethod
    def _format_monitor_time(value):
        if not value:
            return "-"
        try:
            text = str(value).strip()
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone()
            return parsed.strftime("%d %b %Y, %I:%M:%S %p")
        except Exception:
            return str(value)

    @staticmethod
    def _relative_monitor_time(value):
        if not value:
            return "-NA-"
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.astimezone()
            seconds = max(0, int((datetime.now().astimezone() - parsed.astimezone()).total_seconds()))
            if seconds < 60:
                return "Just now"
            if seconds < 3600:
                count = max(1, seconds // 60)
                return "%d minute%s ago" % (count, "" if count == 1 else "s")
            if seconds < 86400:
                count = max(1, seconds // 3600)
                return "%d hour%s ago" % (count, "" if count == 1 else "s")
            count = max(1, seconds // 86400)
            return "%d day%s ago" % (count, "" if count == 1 else "s")
        except Exception:
            return "-NA-"

    def _status(self, online):
        self._api_online = bool(online)
        color = "#16A34A" if online else "#DC2626"
        self.statusText.text = "Online" if online else "Offline"
        self.statusText.setStyleSheet("color: %s; font-weight: 600;" % color)
        self.statusDot.setStyleSheet("QLabel { background: %s; border-radius: 5px; }" % color)
        self.headerStatusText.text = "● Online" if online else "● Offline"
        self.headerStatusText.setStyleSheet("QLabel { color: %s; background: %s; border: 1px solid %s; border-radius: 18px; padding: 6px 14px; font-size: 14px; font-weight: 600; }" % ("#15803D" if online else "#B91C1C", "#DCFCE7" if online else "#FEE2E2", "#86EFAC" if online else "#FCA5A5"))

    def _blink_status(self):
        self.statusDot.visible = True

    def verify_token(self):
        token = str(self.tokenEdit.text or "").strip()
        if not token:
            self.authHint.text = "Enter an access token."
            self.authHint.visible = True
            return
        self.verifyButton.enabled = False
        self.verifyButton.text = "Verifying…"
        self.tokenEdit.enabled = False
        self.authHint.text = ""
        self.authHint.visible = False
        self.host.verify_monitor_token(token, self._token_result)

    def _token_result(self, success, value):
        auto_verify = bool(getattr(self, "_auto_verify_pending", False))
        self._auto_verify_pending = False
        self.verifyButton.enabled = True
        self.verifyButton.text = "Verify"
        self.tokenEdit.enabled = True
        if success:
            self._token = str(self.tokenEdit.text or "").strip()
            self._operator_name = ""
            if isinstance(value, dict):
                self._operator_name = str(value.get("user_name") or "").strip()
            slicer.app.settings().setValue("Gen3DMonitor/AccessToken", self._token)
            self._verified = True
            self.tokenEdit.setReadOnly(True)
            self.verifyButton.visible = False
            self.verifiedMark.visible = True
            self.editToken.visible = True
            self.sessionRow.visible = True
            self.loginButton.enabled = True
            self.logoutButton.enabled = False
            self.authHint.text = "Access token verified. Click Login to start monitoring."
            self.authHint.visible = True
            setter = getattr(self.host, "set_monitor_operator", None)
            if setter is not None and self._operator_name:
                setter(self._operator_name)
            self._monitor_session_id = getattr(self.host, "_monitor_session_id", "")
            if self._monitor_session_id:
                self._resume_existing_session = True
                self.login()
        else:
            print("[Gen3DMonitor] access-token verification failed: %s" % str(value))
            # A transient timeout/connection failure must not throw a user
            # with a saved token back to the first-time Verify form.  Keep the
            # verified Login screen unless the API explicitly rejects it.
            if auto_verify:
                self._verified = True
                self.tokenEdit.setReadOnly(True)
                self.verifyButton.visible = False
                self.verifiedMark.visible = True
                self.editToken.visible = True
                self.sessionRow.visible = True
                self.loginButton.enabled = True
                self.logoutButton.enabled = False
                self.authHint.text = "Token saved. Click Login to start monitoring. Retrying validation…"
                self.authHint.visible = True
                qt.QTimer.singleShot(5000, self._retry_saved_token)
                return
            self._verified = False
            self._logged_in = False
            self.tokenEdit.setReadOnly(False)
            self.verifyButton.visible = True
            self.verifiedMark.visible = False
            self.editToken.visible = False
            self.sessionRow.visible = False
            self.dashboard.visible = False
            self.authHint.text = "Access token is invalid or unavailable."
            self.authHint.visible = True

    def _retry_saved_token(self):
        if str(self.tokenEdit.text or "").strip() and self._verified:
            self._auto_verify_pending = True
            self.verify_token()

    def edit_token(self):
        self._verified = False
        self._logged_in = False
        self.tokenEdit.setReadOnly(False)
        self.tokenEdit.enabled = True
        self.tokenEdit.selectAll()
        self.verifyButton.visible = True
        self.verifyButton.enabled = True
        self.verifiedMark.visible = False
        self.editToken.visible = False
        self.sessionRow.visible = False
        self.actionsSection.visible = False
        self._editor_shown = False
        self.editorSection.visible = False
        self.editorStartButton.visible = False
        self._set_editor_content_visible(False)
        self.authHint.text = "Enter the token and click Verify."
        self.authHint.visible = True

    def login(self):
        if not self._verified or self._logged_in:
            return
        resume = bool(getattr(self, "_resume_existing_session", False))
        self._resume_existing_session = False
        if not resume:
            try:
                self._monitor_session_id = self.host.monitor_login(self._token, self._monitor_login_result) or ""
            except Exception as error:
                self.authHint.text = "Cannot start a local session: %s" % error
                self.authHint.visible = True
                return
        self._logged_in = True
        setter = getattr(self.host, "set_monitor_operator", None)
        if setter is not None and getattr(self, "_operator_name", ""):
            setter(self._operator_name)
        self.loginButton.enabled = False
        self.logoutButton.enabled = True
        self.sessionRow.visible = False
        self.accessSection.visible = False
        self.acknowledgementSection.visible = False
        self.actionsSection.visible = True
        self.editorSection.visible = True
        self.monitorSection.visible = True
        self.sessionsSection.visible = True
        self.editorStartButton.visible = False
        self._set_editor_content_visible(False)
        self._refresh_scene_actions()
        self._refresh_monitor_data()
        # A successful token/login flow means the service is reachable now;
        # let the periodic health check change this only after a real failure.
        self._status(True)
        self.syncTimer.start()
        self.statusTimer.start()
        self._check_api_health()
        self._sync_monitor_data("login")
        if resume:
            self._refresh_sessions()
        # After an automatic refresh/reload, restore the same session choice
        # that is shown after import instead of leaving a blank Editor area.
        if self.host.has_scene():
            qt.QTimer.singleShot(0, self._session_choice_popup)

    def _monitor_login_result(self, success, value):
        if success and isinstance(value, dict) and value.get("recorded"):
            self._monitor_session_id = str(value.get("session_id") or "")
            setter = getattr(self.host, "set_monitor_session_id", None)
            if setter is not None:  # Older installed clients
                setter(self._monitor_session_id)
            self._refresh_sessions()
            self._refresh_monitor_data()
        elif self._logged_in:
            self.authHint.text = "Login usage could not be recorded; monitoring remains active."
            self.authHint.visible = True

    def logout(self):
        # Logout is save-first when a patient scene is open.  There is no
        # logout-without-saving path, so the monitoring copy remains valid.
        if self.host.has_scene():
            if self._action_popup("Logout", "The current monitoring scene will be saved first. Then the operator session will close and you will be logged out. You can continue later by importing the saved monitoring scene.", "Save and Logout"):
                ender = getattr(self.host, "end_patient_session", None)
                if ender is not None:
                    ender()
                if not self.host.save_scene():
                    return
            else:
                return
        try:
            self._logout_usage_session()
        except OSError as error:
            self.host.show_message("Logout", "Could not save the logout record locally. Please retry.\n%s" % error, True)
            return
        self._sync_monitor_data("logout")
        self._logged_in = False
        sync_timer = getattr(self, "syncTimer", None)
        if sync_timer is not None:
            sync_timer.stop()
        status_timer = getattr(self, "statusTimer", None)
        if status_timer is not None:
            status_timer.stop()
        self.loginButton.enabled = True
        self.logoutButton.enabled = False
        self.sessionRow.visible = True
        self.accessSection.visible = True
        self.acknowledgementSection.visible = True
        self.actionsSection.visible = False
        self._editor_shown = False
        self.editorSection.visible = False
        self.monitorSection.visible = False
        self.sessionsSection.visible = False
        self.editorStartButton.visible = False
        self._set_editor_content_visible(False)
        self.dashboard.visible = False
        self.statusDot.visible = True
        # Logout also closes the patient scene so the next operator starts
        # from a clean state and Import Scene becomes available.
        if self.host.has_scene():
            self.host.close_scene()
        self._refresh_scene_actions()

    def _logout_usage_session(self):
        if not self._monitor_session_id or not self._token:
            return
        def completed(success, value):
            if not success or not isinstance(value, dict) or not value.get("recorded"):
                if not self._logged_in:
                    self.authHint.text = "Logged out locally. The logout record will sync when connected."
                    self.authHint.visible = True
                return
            if not self._logged_in:
                self._refresh_sessions()
        self.host.monitor_logout(self._token, self._monitor_session_id, completed)
        self._monitor_session_id = ""

    def save_scene(self):
        self.actionSave.text = "Saving..."
        self.actionSave.enabled = False
        try:
            self.actionSave.repaint()
        except Exception:
            pass
        try:
            qt.QApplication.processEvents()
        except Exception:
            pass
        saved = self.host.save_scene()
        if saved:
            self.actionSave.text = "Saved ✓"
            self.actionSave.enabled = True
            try:
                self.actionSave.repaint()
            except Exception:
                pass
            self._refresh_monitor_data()
            self._sync_monitor_data("save")
            qt.QTimer.singleShot(1800, self._reset_save_button)
        else:
            self.actionSave.enabled = True
            self._reset_save_button()

    def _reset_save_button(self):
        self.actionSave.text = "Save"
        self.actionSave.setStyleSheet(self._save_button_style)

    def start_patient_session(self):
        # A new session always begins at display slice 1 (zero-based index 0).
        # Resuming an existing session restores the saved guided slice instead
        # of using whatever slice happens to be visible before clicking.
        monitor_data = getattr(self.host, "monitor_data", lambda: {})()
        was_started = bool(isinstance(monitor_data, dict) and monitor_data.get("started_at"))
        current_slice = 0
        if was_started:
            try:
                current_slice = int(self.host.editor_state().get("current_slice", 0))
            except Exception:
                current_slice = int(getattr(self.host, "current_slice_index", lambda: 0)())
        starter = getattr(self.host, "start_patient_session", None)
        if starter is not None and starter():
            # Preserve the slice already visible in the Red view.  Starting
            # a monitoring session must not jump the user to slice zero.
            setter = getattr(self.host, "set_slice_index", None)
            if setter is not None:
                setter(current_slice)
            setter = getattr(self.host, "set_monitor_operator", None)
            if setter is not None and self._operator_name:
                setter(self._operator_name)
            focus = getattr(self.host, "focus_axial_view", None)
            if focus is not None:
                focus()
            self._show_editor()
            self._refresh_scene_actions()
            self._refresh_monitor_data()

    def _show_editor(self):
        self._editor_shown = True
        self.editorStartButton.visible = False
        self._set_editor_content_visible(True)
        prepare = getattr(self.host, "prepare_free_slice_view", None)
        if prepare is not None:
            prepare()
        self._populate_custom_labels()
        if self.segmentEditorWidget is not None:
            try:
                self.host.configure_segment_editor(self.segmentEditorWidget)
            except Exception as error:
                self.editorHint.text = "Segment Editor unavailable: %s" % error
        self.editorSection.visible = True
        self._update_editor_state()

    def _set_editor_content_visible(self, visible):
        for widget in (
            self.previousSlice, self.sliceInput, self.nextSlice,
            self.sliceActionButton, self.sliceIntersections,
            self.sliceLabelCount, self.labelSearch, self.labelList,
            self.labelVisibility, self.mouseTool, self.paintTool, self.eraseTool,
            self.undoTool, self.redoTool,
        ):
            if widget is not None:
                widget.visible = bool(visible)
        if not visible and self.brushSizeRow is not None:
            self.brushSizeRow.visible = False

    def _brush_slider_changed(self, value):
        self.brushSizeValue.blockSignals(True)
        self.brushSizeValue.value = int(value)
        self.brushSizeValue.blockSignals(False)
        self._apply_brush_size(value)

    def _brush_value_changed(self, value):
        self.brushSizeSlider.blockSignals(True)
        self.brushSizeSlider.value = int(value)
        self.brushSizeSlider.blockSignals(False)
        self._apply_brush_size(value)

    def _apply_brush_size(self, value):
        if self.segmentEditorWidget is None or not self._slice_lock_active_for_ui():
            return
        try:
            effect = self.segmentEditorWidget.activeEffect()
            if effect is None:
                return
            effect.setParameter("BrushAbsoluteDiameter", float(value))
            try:
                effect.setParameter("BrushRelativeDiameter", float(value))
            except Exception:
                pass
        except Exception:
            pass

    def _display_label_choices(self):
        choices = [entry for entry in self.host.editor_segment_choices()
                   if str(entry[1]).strip().casefold() not in ("body", "support")]
        node = self.host._solidbody_segmentation()
        if node is not None:
            segmentation = node.GetSegmentation()
            body_id = segmentation.GetSegmentIdBySegmentName("Body")
            if body_id:
                body = segmentation.GetSegment(body_id)
                choices.insert(0, (body_id, body.GetName(), body.GetColor()))
        return choices

    def _populate_custom_labels(self):
        self._label_plane = None
        self._slice_labels = None
        self.labelSearch.clear()
        self._label_choices = self._display_label_choices()
        self.labelList.clear()
        self._refresh_slice_labels(force=True)

    def _label_display(self, include_body=True):
        node = self.host._solidbody_segmentation()
        if node is None:
            return None, {}
        segmentation = node.GetSegmentation()
        return node.GetDisplayNode(), {
            str(entry[0]): segmentation.GetSegment(str(entry[0]))
            for entry in self._display_label_choices()
            if include_body or str(entry[1]).strip().casefold() != "body"
        }

    def _refresh_label_display(self):
        display, segments = self._label_display()
        self.labelVisibility.enabled = bool(display is not None and segments)
        if display is None:
            return
        states = {sid: bool(display.GetSegmentVisibility(sid)) for sid in segments}
        self.labelVisibility.text = "Hide all" if states and all(states.values()) else "Show all"
        for sid, button in self._label_eyes.items():
            visible = states.get(sid, False)
            button.enabled = sid in states
            button.setIcon(self._eye_icons[visible])
            button.setToolTip("Hide label" if visible else "Show label")
            button.setAccessibleName(button.toolTip)

    @staticmethod
    def _label_eye_icon(visible):
        pixmap = qt.QPixmap(16, 16)
        pixmap.fill(qt.Qt.transparent)
        painter = qt.QPainter(pixmap)
        try:
            painter.setRenderHint(qt.QPainter.Antialiasing)
            painter.setPen(qt.QPen(qt.QColor("#334155" if visible else "#64748B"), 1.4))
            eye = qt.QPainterPath(qt.QPointF(1.5, 8.0))
            eye.quadTo(8.0, 0.0, 14.5, 8.0)
            eye.quadTo(8.0, 16.0, 1.5, 8.0)
            painter.drawPath(eye)
            painter.drawEllipse(qt.QPointF(8.0, 8.0), 2.0, 2.0)
            if not visible:
                painter.drawLine(qt.QPointF(2.0, 14.0), qt.QPointF(14.0, 2.0))
        finally:
            painter.end()
        return qt.QIcon(pixmap)

    def _change_label_visibility(self, sid):
        display, segments = self._label_display()
        if display is not None and sid in segments:
            display.SetSegmentVisibility(sid, not display.GetSegmentVisibility(sid))
        self._refresh_label_display()

    def _toggle_all_label_visibility(self):
        display, segments = self._label_display()
        if display is None or not segments:
            return
        visible = not all(display.GetSegmentVisibility(sid) for sid in segments)
        for sid in segments:
            display.SetSegmentVisibility(sid, visible)
        self._refresh_label_display()

    def _change_label_color(self, sid):
        _, segments = self._label_display()
        segment = segments.get(sid)
        if segment is None:
            return
        initial = qt.QColor.fromRgbF(*segment.GetColor())
        color = qt.QColorDialog.getColor(initial, self, "Label color")
        if color.isValid():
            segment.SetColor(color.redF(), color.greenF(), color.blueF())
            self._label_choices = self._display_label_choices()
            self._order_slice_labels()

    def _style_label_selection(self, present):
        color = "#1976D2" if present is None else ("#047857" if present else "#92400E")
        self.labelList.setStyleSheet(
            "QListWidget { border: 1px solid #9CA3AF; border-top: 0px; border-radius: 0px 0px 6px 6px; background: #FFFFFF; }"
            "QListWidget::item:selected { background: %s; }" % color)
        current = self.labelList.currentItem()
        selected_id = current.data(qt.Qt.UserRole) if current is not None else None
        for sid, button in getattr(self, "_label_names", {}).items():
            foreground = "#1E293B"
            if sid == selected_id:
                foreground = "#FFFFFF"
            elif self._slice_labels is not None:
                foreground = "#047857" if sid in self._slice_labels else "#92400E"
            button.setStyleSheet(
                "QPushButton { background: transparent; border: none; text-align: left;"
                " padding: 0 4px; color: %s; }" % foreground)

    def _order_slice_labels(self):
        current = self.labelList.currentItem()
        selected = str(current.data(qt.Qt.UserRole)) if current is not None else None
        choices = self._label_choices
        if self._slice_labels is not None:
            choices = sorted(choices, key=lambda entry: str(entry[0]) not in self._slice_labels)
        self.labelList.blockSignals(True)
        self._label_eyes.clear()
        self._label_names.clear()
        self.labelList.clear()
        selected_row = -1
        for row, entry in enumerate(choices):
            segment_id, name = entry[0], entry[1]
            editable = str(name).strip().casefold() != "body"
            item = qt.QListWidgetItem()
            if not editable:
                item.setFlags(item.flags() & ~qt.Qt.ItemIsSelectable)
            item.setData(qt.Qt.UserRole, str(segment_id))
            item.setData(qt.Qt.UserRole + 1, str(name))
            item.setData(qt.Qt.AccessibleTextRole, str(name))
            item.setSizeHint(qt.QSize(0, 27))
            if editable and str(segment_id) == selected:
                selected_row = row
            if self._slice_labels is not None:
                present = str(segment_id) in self._slice_labels
                item.setToolTip("Present on this slice" if present else "Absent on this slice — select to paint")
            self.labelList.addItem(item)
            controls = qt.QWidget()
            layout = qt.QHBoxLayout(controls)
            layout.setContentsMargins(5, 0, 5, 0)
            layout.setSpacing(5)
            eye = qt.QToolButton(controls)
            eye.setFixedSize(21, 21)
            eye.setIconSize(qt.QSize(16, 16))
            eye.setAutoRaise(True)
            eye.setFocusPolicy(qt.Qt.NoFocus)
            eye.connect("clicked()", lambda sid=str(segment_id): self._change_label_visibility(sid))
            self._label_eyes[str(segment_id)] = eye
            swatch = qt.QToolButton(controls)
            swatch.setFixedSize(15, 15)
            swatch.setToolTip("Change color")
            swatch.setAccessibleName("Change color for " + str(name))
            swatch.setFocusPolicy(qt.Qt.NoFocus)
            if len(entry) > 2:
                color = qt.QColor.fromRgbF(*entry[2])
                swatch.setStyleSheet("QToolButton { background: %s; border: 1px solid #64748B; border-radius: 2px; }" % color.name())
            swatch.connect("clicked()", lambda sid=str(segment_id): self._change_label_color(sid))
            layout.addWidget(eye)
            layout.addWidget(swatch)
            name_button = qt.QPushButton(str(name), controls)
            name_button.setFlat(True)
            name_button.setFocusPolicy(qt.Qt.NoFocus)
            name_button.setSizePolicy(qt.QSizePolicy.Ignored, qt.QSizePolicy.Expanding)
            name_button.setToolTip(str(name))
            if editable:
                name_button.connect("clicked()", lambda item=item: self.labelList.setCurrentItem(item))
            else:
                name_button.setEnabled(False)
                name_button.setToolTip("Body display only")
            self._label_names[str(segment_id)] = name_button
            layout.addWidget(name_button, 1)
            self.labelList.setItemWidget(item, controls)
        self.labelList.setCurrentRow(selected_row)
        self.labelList.blockSignals(False)
        if selected_row >= 0:
            self.select_editor_label(selected_row)
        self._filter_labels(self.labelSearch.text)
        current = self.labelList.currentItem()
        self._style_label_selection(
            None if current is None or self._slice_labels is None
            else current.data(qt.Qt.UserRole) in self._slice_labels)
        self._refresh_label_display()
        self.labelList.scrollToTop()

    def _refresh_slice_labels(self, force=False):
        # Freeze membership during a stroke. Navigation and Stop Slice refresh it.
        previous = self._slice_labels
        try:
            node = self.host._solidbody_segmentation()
            red = self.host._slice_view().sliceLogic().GetSliceNode()
            matrix = red.GetSliceToRAS()
            normal = tuple(matrix.GetElement(i, 2) for i in range(3))
            offset = sum(normal[i] * matrix.GetElement(i, 3) for i in range(3))
            key = (node.GetID(), normal, offset)
            if not force and key == self._label_plane:
                return
            self._label_plane = key
            self._slice_labels = self._labels_on_plane(node, normal, offset)
            if self._slice_labels is not None:
                self._slice_labels.intersection_update(str(entry[0]) for entry in self.host.editor_segment_choices())
        except Exception as error:
            self._slice_labels = None
            if not getattr(self, "_label_filter_warned", False):
                print("[Gen3DMonitor] Showing all labels: %s" % error)
                self._label_filter_warned = True
        count = len(self._slice_labels) if self._slice_labels is not None else "—"
        self.sliceLabelCount.text = "Slice labels: %s" % count
        if self.labelList.count == 0 or previous != self._slice_labels:
            self._order_slice_labels()
        self._filter_labels(self.labelSearch.text)

    @staticmethod
    def _labels_on_plane(node, normal, offset):
        import numpy as np
        import vtk
        from vtk.util.numpy_support import vtk_to_numpy

        # Each shared layer can have its own cropped extent and orientation.
        transform = vtk.vtkMatrix4x4()
        transform.Identity()
        parent = node.GetParentTransformNode()
        if parent is not None and not parent.GetMatrixTransformToWorld(transform):
            return None
        segmentation = node.GetSegmentation()
        layers = {}
        present = set()
        for index in range(segmentation.GetNumberOfSegments()):
            sid = segmentation.GetNthSegmentID(index)
            segment = segmentation.GetSegment(sid)
            image = segment.GetRepresentation("Binary labelmap")
            if image is None:
                return None
            if not image.GetNumberOfPoints():
                continue
            layer = image.GetAddressAsString("")
            if layer not in layers:
                local = vtk.vtkMatrix4x4()
                image.GetImageToWorldMatrix(local)
                world = vtk.vtkMatrix4x4()
                vtk.vtkMatrix4x4.Multiply4x4(transform, local, world)
                # Project the Red plane into this layer's voxel coordinates.
                coeff = [sum(normal[r] * world.GetElement(r, c) for r in range(3)) for c in range(4)]
                axes = [a for a in range(3) if abs(coeff[a]) > 1e-6]
                if len(axes) != 1:
                    return None  # Oblique cut: avoid hiding potentially present labels.
                axis = axes[0]
                extent = image.GetExtent()
                plane = int(np.floor((offset - coeff[3]) / coeff[axis] + 0.5))
                layers[layer] = set()
                if extent[2*axis] <= plane <= extent[2*axis+1]:
                    voxels = vtk_to_numpy(image.GetPointData().GetScalars()).reshape(image.GetDimensions()[::-1])
                    section = voxels.take(plane - extent[2*axis], axis=2-axis)
                    layers[layer] = set(np.unique(section))
            if segment.GetLabelValue() in layers[layer]:
                present.add(str(sid))
        return present

    def _filter_labels(self, query):
        """Filter the custom segment list without changing segment IDs."""
        query = str(query or "").strip().lower()
        first_visible = -1
        for row in range(self.labelList.count):
            item = self.labelList.item(row)
            visible = not query or query in str(item.data(qt.Qt.UserRole + 1)).lower()
            item.setHidden(not visible)
            if visible and first_visible < 0 and item.flags() & qt.Qt.ItemIsSelectable:
                first_visible = row
        current = self.labelList.currentRow
        current = int(current() if callable(current) else current)
        if current < 0 or self.labelList.item(current).isHidden():
            if self.host._slice_lock_active:
                self.activate_editor_effect(None)
                self.labelList.setCurrentRow(-1)
            else:
                self.labelList.setCurrentRow(first_visible)
        self._update_paint_availability()

    def _update_paint_availability(self):
        item = self.labelList.currentItem()
        enabled = bool(self.host._slice_lock_active and item is not None and not item.isHidden()
                       and item.flags() & qt.Qt.ItemIsSelectable)
        self.paintTool.enabled = self.eraseTool.enabled = enabled
        return enabled

    def select_editor_label(self, row):
        if row < 0:
            self._style_label_selection(None)
            self._update_paint_availability()
            return
        try:
            item = self.labelList.item(row)
            if not item.flags() & qt.Qt.ItemIsSelectable:
                self._update_paint_availability()
                return
            segment_id = item.data(qt.Qt.UserRole)
            self.host.select_editor_segment(segment_id)
            self._style_label_selection(None if self._slice_labels is None else str(segment_id) in self._slice_labels)
            self._update_paint_availability()
        except Exception:
            pass

    def _select_label_segment(self, segment_id):
        for row in range(self.labelList.count):
            item = self.labelList.item(row)
            if str(item.data(qt.Qt.UserRole)) == str(segment_id):
                if item.isHidden():
                    self.labelSearch.clear()
                self.labelList.setCurrentRow(row)
                self.labelList.scrollToItem(item)
                return

    def _apply_tool_styles(self):
        colors = {
            "Mouse": ("#E8F1FF", "#2563EB"),
            "Paint": ("#E7F8EE", "#16A34A"),
            "Erase": ("#FFF1F2", "#DC2626"),
            "Undo": ("#F3E8FF", "#7C3AED"),
            "Redo": ("#FFF7ED", "#EA580C"),
        }
        buttons = {
            "Mouse": self.mouseTool,
            "Paint": self.paintTool,
            "Erase": self.eraseTool,
            "Undo": self.undoTool,
            "Redo": self.redoTool,
        }
        for name, button in buttons.items():
            background, accent = colors[name]
            selected = name == self._active_tool_name
            border_width = 3 if selected else 1
            button.setStyleSheet(
                "QPushButton { background: %s; color: #1F2937; border: %dpx solid %s; "
                "border-radius: 6px; padding: 6px; text-align: center; font-size: 12px; } "
                "QPushButton:hover { background: %s; border: 2px solid %s; } "
                "QPushButton:disabled { background: #E5E7EB; color: #9CA3AF; border-color: #D1D5DB; }"
                % (background, border_width, accent if selected else "#94A3B8", background, accent)
            )

    def activate_editor_effect(self, effect_name):
        if self._slice_lock_active_for_ui():
            if effect_name and not self._update_paint_availability():
                return
            self.host.set_editor_effect(self.segmentEditorWidget, effect_name)
            self._active_tool_name = {None: "Mouse", "Paint": "Paint", "Erase": "Erase"}.get(effect_name)
            self._apply_tool_styles()
            self.brushSizeRow.visible = effect_name in ("Paint", "Erase")
            if effect_name in ("Paint", "Erase"):
                self._apply_brush_size(self.brushSizeValue.value)

    def undo_editor(self):
        if self._slice_lock_active_for_ui():
            self.host.editor_undo(self.segmentEditorWidget)

    def redo_editor(self):
        if self._slice_lock_active_for_ui():
            self.host.editor_redo(self.segmentEditorWidget)

    def _slice_lock_active_for_ui(self):
        try:
            return bool(self.host.editor_state().get("active"))
        except Exception:
            return False

    def _update_editor_state(self):
        state_getter = getattr(self.host, "editor_state", None)
        state = state_getter() if state_getter is not None else {}
        current = state.get("current_slice", 0)
        self.sliceInput.blockSignals(True)
        self.sliceInput.value = int(current) + 1
        self.sliceInput.blockSignals(False)
        self.startSliceLabel.text = "Start slice: %s" % (state.get("start_slice") if state.get("start_slice") is not None else "—")
        self.endSliceLabel.text = "End slice: %s" % (state.get("end_slice") if state.get("end_slice") is not None else "—")
        active = bool(state.get("active"))
        self.previousSlice.enabled = not active
        self.nextSlice.enabled = not active
        self.sliceInput.enabled = not active
        self.sliceActionButton.enabled = True
        for button in (self.mouseTool, self.paintTool, self.eraseTool, self.undoTool, self.redoTool):
            button.enabled = active
        self.labelList.enabled = True
        self._refresh_slice_labels(force=True)
        if not active:
            self._active_tool_name = None
            self._apply_tool_styles()
            self.brushSizeRow.visible = False
        if active:
            self.sliceActionButton.text = "Stop Slice (Space)"
            self.sliceActionButton.setIcon(self._custom_icon("stop", qt.QStyle.SP_MediaStop))
            self.sliceActionButton.setStyleSheet("QPushButton { background: #DC2626; color: white; border: 1px solid #B91C1C; border-radius: 6px; padding: 5px 12px; font-weight: 600; } QPushButton:hover { background: #B91C1C; border: 2px solid #7F1D1D; }")
        else:
            self.sliceActionButton.text = "Start Slice (Space)"
            self.sliceActionButton.setIcon(self._custom_icon("play", qt.QStyle.SP_MediaPlay))
            self.sliceActionButton.setStyleSheet("QPushButton { background: #16A34A; color: white; border: 1px solid #15803D; border-radius: 6px; padding: 5px 12px; font-weight: 600; } QPushButton:hover { background: #15803D; border: 2px solid #166534; }")

    def go_to_slice(self, value=None):
        setter = getattr(self.host, "set_slice_index", None)
        if setter is not None:
            display_value = int(self.sliceInput.value if value is None else value)
            setter(max(0, display_value - 1))
        self._update_editor_state()
        # Keep the explicit selectors usable like the standard Slicer editor;
        # while timing is active, selection changes are ignored until End
        # Slice so the tracked correction target remains stable.
        self.editorHint.text = "Correction active: scrolling is locked for this slice." if self.host._slice_lock_active else "Select Start Slice to begin correction timing."

    def previous_slice(self):
        stepper = getattr(self.host, "step_slice", None)
        if stepper is not None:
            stepper(-1)
        self._update_editor_state()

    def next_slice(self):
        stepper = getattr(self.host, "step_slice", None)
        if stepper is not None:
            stepper(1)
        self._update_editor_state()

    def start_slice(self):
        # Ensure the custom list selection is also the Segment Editor's active
        # segment before Paint/Erase is enabled.
        try:
            current_row = getattr(self.labelList, "currentRow", -1)
            row = int(current_row() if callable(current_row) else current_row)
            if row >= 0:
                self.select_editor_label(row)
        except Exception:
            pass
        starter = getattr(self.host, "start_slice_correction", None)
        if starter is not None and starter(self.segmentEditorWidget):
            self._update_editor_state()
            self.activate_editor_effect(None)

    def end_slice(self):
        ender = getattr(self.host, "end_slice_correction", None)
        if ender is not None and ender(self.segmentEditorWidget):
            clearer = getattr(self.host, "clear_editor_effect", None)
            if clearer is not None:
                clearer(self.segmentEditorWidget)
            self._update_editor_state()
            self._refresh_monitor_data()

    def _slice_shortcut(self, button, history=False):
        if not button.visible or not button.enabled:
            return
        if slicer.util.selectedModule() != "Gen3DMonitor":
            return
        if button is not self.sliceActionButton and self._slice_lock_active_for_ui() != history:
            return
        focus = qt.QApplication.focusWidget()
        if focus is not None and any(focus.inherits(kind) for kind in (
                "QLineEdit", "QTextEdit", "QPlainTextEdit")):
            return
        button.click()

    def toggle_slice(self):
        try:
            active = bool(self.host.editor_state().get("active"))
        except Exception:
            active = False
        if active:
            self.end_slice()
        else:
            self.start_slice()

    def _refresh_ct_display(self, has_scene):
        volume = None
        if self._logged_in and has_scene:
            manager = slicer.app.layoutManager()
            red = manager.sliceWidget("Red") if manager is not None else None
            if red is not None:
                background = red.sliceLogic().GetBackgroundLayer().GetVolumeNode()
                if (background is not None and background.IsA("vtkMRMLScalarVolumeNode")
                        and not background.IsA("vtkMRMLLabelMapVolumeNode")
                        and background.GetImageData() is not None):
                    volume = background
            if volume is None:
                volume = self.host._source_volume()
            if volume is not None and volume.GetDisplayNode() is None:
                volume = None
        if not has_scene:
            self._original_ct_displays.clear()
        if volume is not None:
            display = volume.GetDisplayNode()
            if display.GetID() not in self._original_ct_displays:
                self._original_ct_displays[display.GetID()] = self._ct_display_settings(display)
        if volume != self._display_volume:
            self.ctWindowLevel.setMRMLVolumeNode(volume)
            self._display_volume = volume
            self.ctDefaultStatus.text = ""
        self.ctDisplaySection.setVisible(volume is not None)

    def _apply_ct_preset(self, preset_id):
        if self._display_volume is not None:
            slicer.modules.volumes.logic().ApplyVolumeDisplayPreset(
                self._display_volume.GetDisplayNode(), preset_id
            )

    @staticmethod
    def _ct_display_settings(display):
        return {
            "auto": bool(display.GetAutoWindowLevel()),
            "window": display.GetWindow(),
            "level": display.GetLevel(),
            "color": display.GetColorNodeID(),
        }

    def _restore_original_ct_display(self):
        if self._display_volume is None:
            return
        display = self._display_volume.GetDisplayNode()
        original = self._original_ct_displays.get(display.GetID())
        if original is not None:
            self._apply_ct_display_settings(display, original)
            self.ctDefaultStatus.text = "Original restored"

    def _save_ct_display_default(self):
        if self._display_volume is None:
            return
        display = self._display_volume.GetDisplayNode()
        settings = slicer.app.settings()
        settings.setValue(CT_DISPLAY_DEFAULT_KEY, json.dumps(self._ct_display_settings(display)))
        settings.sync()
        self.ctDefaultStatus.text = (
            "Default saved" if settings.status() == qt.QSettings.NoError else "Could not save default"
        )

    def _apply_ct_display_default(self):
        if self._display_volume is None:
            return
        raw = slicer.app.settings().value(CT_DISPLAY_DEFAULT_KEY, "")
        if not raw:
            return
        try:
            settings = json.loads(str(raw))
            auto = settings["auto"]
            window = float(settings["window"])
            level = float(settings["level"])
        except (KeyError, TypeError, ValueError):
            return
        if not isinstance(auto, bool) or not (math.isfinite(window) and math.isfinite(level) and window >= 0):
            return
        display = self._display_volume.GetDisplayNode()
        self._apply_ct_display_settings(display, {
            "auto": auto, "window": window, "level": level, "color": settings.get("color"),
        })
        self.ctDefaultStatus.text = "Default applied"

    @staticmethod
    def _apply_ct_display_settings(display, settings):
        color_id = settings["color"]
        previous_state = display.StartModify()
        try:
            color = slicer.mrmlScene.GetNodeByID(color_id) if isinstance(color_id, str) else None
            if color is not None and color.IsA("vtkMRMLColorNode"):
                display.SetAndObserveColorNodeID(color_id)
            elif color_id is None:
                display.SetAndObserveColorNodeID(None)
            display.SetAutoWindowLevel(settings["auto"])
            if not settings["auto"]:
                display.SetWindowLevel(settings["window"], settings["level"])
        finally:
            display.EndModify(previous_state)

    def _refresh_scene_actions(self):
        has_scene = bool(self.host.has_scene())
        self._refresh_ct_display(has_scene)
        if not has_scene:
            self._editor_shown = False
            self.editorSection.visible = False
            self.monitorSection.visible = False
        started = bool(getattr(self.host, "patient_session_started", lambda: False)())
        self.actionImport.enabled = not has_scene
        self.actionImport.visible = not has_scene
        self.actionClose.enabled = has_scene
        self.actionClose.visible = has_scene
        self.actionClose.text = "Remove Scene"
        self.actionSave.enabled = has_scene
        if has_scene:
            self.editorSection.visible = True
            self.monitorSection.visible = True
            if not self._editor_shown:
                # Session start/resume is offered once in the post-import
                # dialog instead of leaving a second persistent button here.
                self.editorStartButton.visible = False
                self._set_editor_content_visible(False)
        if has_scene:
            values = {}
            for line in self.host.scene_info().split("\n"):
                if ":" in line:
                    label, value = line.split(":", 1)
                    values[label.strip().lower()] = html.escape(value.strip())
            name = values.get("name", "-")
            started = values.get("started", "Not Started")
            updated = values.get("last updated", "No Updates")
            slices = values.get("slices", "0")
            labels = values.get("labels", "0")
            online = bool(getattr(self, "_api_online", False))
            status_text = "Online" if online else "Offline"
            status_fg = "#166534" if online else "#991B1B"
            synced = html.escape(str(self.syncText.text or "Not synced"))
            self.sceneInfo.text = (
                "<table width='100%%' cellspacing='0' cellpadding='0'>"
                "<tr><td colspan='2' valign='middle' style='padding:2px 4px 5px 4px;'><span style='font-size:15px; font-weight:500; color:#16324F;'>%s</span></td>"
                "<td align='right' valign='middle' style='padding:2px 4px 5px 4px;'><span style='color:%s; font-size:14px; font-weight:600;'>● %s</span><br>"
                "<span style='color:#64748B; font-size:11px;'>%s</span></td></tr>"
                "<tr><td colspan='3' style='padding:0 4px 1px 4px;'><hr style='color:#B8C9D9;'></td></tr>"
                "<tr><td colspan='2' style='padding:2px 4px;'><span style='color:#64748B; font-size:11px;'>Started</span><br><span style='font-size:13px; font-weight:500; color:#172B4D;'>%s</span></td>"
                "<td style='padding:2px 4px;'><span style='color:#64748B; font-size:11px;'>Last updated</span><br><span style='font-size:13px; font-weight:500; color:#172B4D;'>%s</span></td></tr>"
                "<tr><td colspan='2' valign='middle' style='padding:4px 4px 1px 4px;'><span style='font-size:15px; font-weight:500; color:#172B4D;'>%s</span> <span style='font-size:11px; color:#40566F;'>slices</span></td>"
                "<td valign='middle' style='padding:4px 4px 1px 4px;'><span style='font-size:15px; font-weight:500; color:#172B4D;'>%s</span> <span style='font-size:11px; color:#40566F;'>labels</span></td></tr>"
                "</table>"
                % (name, status_fg, status_text, synced, started, updated, slices, labels)
            )
            self.sceneInfo.setAlignment(qt.Qt.AlignLeft | qt.Qt.AlignVCenter)
            self.sceneInfo.setStyleSheet("QLabel { color: #1F2937; font-size: 13px; background: #FFFFFF; border: 1px solid #B8C9D9; border-radius: 8px; padding: 8px; }")
            self.sceneInfo.setMinimumHeight(118)
        else:
            self.sceneInfo.text = "No Uploads"
            self.sceneInfo.setAlignment(qt.Qt.AlignCenter)
            self.sceneInfo.setStyleSheet("QLabel { color: #222222; font-size: 13px; background: #FFFFFF; border: 1px solid #B8C9D9; border-radius: 10px; padding: 12px; }")
            self.sceneInfo.setMinimumHeight(90)

    def import_scene(self):
        imported = self.host.import_scene()
        if not imported or not self.host.has_scene():
            return
        self._original_ct_displays.clear()
        # Apply the default once on import. Preserve manual visibility changes
        # as the operator navigates slices or reloads the editor.
        display, segments = self._label_display(include_body=False)
        if display is not None:
            for segment_id in segments:
                display.SetSegmentVisibility(segment_id, True)
        self._last_sync_at = None
        setter = getattr(self.host, "set_monitor_operator", None)
        if setter is not None and self._operator_name:
            setter(self._operator_name)
        self._editor_shown = False
        self.editorSection.visible = True
        self.monitorSection.visible = True
        self.editorStartButton.visible = False
        self._set_editor_content_visible(False)
        self._refresh_scene_actions()
        if self.host.has_scene():
            self._apply_ct_display_default()
            self._sync_monitor_data("import")
            self._session_choice_popup()

    def close_scene(self):
        if not self.host.has_scene():
            return
        if self._action_popup("Remove Scene", "The current monitoring scene will be saved first, then removed from Slicer. This keeps your corrections and monitoring data safe for later import.", "Save and Remove"):
            ender = getattr(self.host, "end_patient_session", None)
            if ender is not None:
                ender()
            if not self.host.save_scene():
                return
        else:
            return
        self._sync_monitor_data("close")
        # Do not clear MRML nodes on removal/reload.  Slicer may already have
        # detached the native editor widget by this point, and calling
        # setSourceVolumeNode(None) then produces a misleading VTK warning.
        # The widget is discarded with the panel and will be initialized from
        # scratch when the next scene is opened.
        if self.host.has_scene():
            self.host.close_scene()
        self._editor_shown = False
        self.editorSection.visible = False
        self.monitorSection.visible = False
        self.editorStartButton.visible = False
        self._set_editor_content_visible(False)
        self._refresh_scene_actions()

    def _status_result(self, success, value):
        if self._logged_in:
            if not success:
                formatter = getattr(self.host, "_friendly_network_error", None)
                reason = formatter(value) if callable(formatter) else str(value)
                if reason != self._last_status_failure:
                    print("[Gen3DMonitor] Internet connectivity check failed: %s" % reason)
                    self._last_status_failure = reason
            else:
                self._last_status_failure = ""
            self._status(bool(success))


def create_panel(host):
    return MonitorPanel(host)
