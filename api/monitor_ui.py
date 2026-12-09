"""Server-owned UI for the separate Gen3D clinical monitoring module.

This intentionally contains only access verification, Login/Logout, and the
online status/dashboard shell. Monitoring metrics can be added later without
changing the Slicer transport module.
"""
import qt
import ctk
import slicer

MONITOR_STYLE = """
QWidget { font-size: 12px; }
QFrame#MonitorHeader { background: #ECFDF5; border: 1px solid #8ED8BA; border-radius: 6px; }
QLabel#MonitorTitle { color: #115E59; font-size: 17px; font-weight: bold; }
QLabel#MonitorSubtitle { color: #0F766E; font-size: 11px; }
QLineEdit { min-height: 24px; padding: 1px 7px; border: 1px solid palette(mid); border-radius: 6px; }
QPushButton { min-height: 24px; padding: 2px 10px; border: 1px solid #8ED8BA; border-radius: 6px; }
QPushButton:hover { border-color: #0F766E; }
QGroupBox { border: none; border-top: 2px solid #8ED8BA; margin-top: 10px; padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 5px; color: #115E59; font-weight: 600; }
QLabel#MonitorHint { color: palette(mid); font-size: 11px; }
"""


class MonitorPanel(qt.QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self._token = ""
        self._verified = False
        self._logged_in = False
        self.setStyleSheet(MONITOR_STYLE)
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(7)

        header = qt.QFrame()
        header.setObjectName("MonitorHeader")
        header_layout = qt.QHBoxLayout(header)
        header_layout.setContentsMargins(10, 7, 10, 7)
        try:
            logo = qt.QLabel()
            icon = getattr(self.host, "monitor_icon", None)
            if icon is None:
                icon = self.host.parent.icon
            logo.setPixmap(icon.pixmap(34, 34))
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
        version.setStyleSheet("color: #0F766E; font-size: 10px;")
        title_row.addWidget(version)
        heading.addLayout(title_row)
        subtitle = qt.QLabel("Clinical Team Usage Monitor")
        subtitle.setObjectName("MonitorSubtitle")
        heading.addWidget(subtitle)
        header_layout.addLayout(heading)
        header_layout.addStretch(1)
        layout.addWidget(header)

        acknowledgement = ctk.ctkCollapsibleButton()
        acknowledgement.text = "Acknowledgement"
        acknowledgement.collapsed = True
        acknowledgement.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Maximum)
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
        auth.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Maximum)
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
        self.authHint.setObjectName("MonitorHint")
        self.authHint.visible = False
        auth_form.addRow(self.authHint)
        layout.addWidget(auth)
        self.accessSection = auth

        self.sessionRow = qt.QWidget()
        session_layout = qt.QHBoxLayout(self.sessionRow)
        session_layout.setContentsMargins(0, 0, 0, 0)
        session_layout.setSpacing(5)
        self.loginButton = qt.QPushButton("Login")
        self.logoutButton = qt.QPushButton("Logout")
        self.loginButton.enabled = False
        self.logoutButton.enabled = False
        self.loginButton.connect("clicked()", self.login)
        self.logoutButton.connect("clicked()", self.logout)
        session_layout.addWidget(self.loginButton)
        session_layout.addWidget(self.logoutButton)
        session_layout.addStretch(1)
        self.sessionRow.visible = False
        layout.addWidget(self.sessionRow)

        self.actionsSection = ctk.ctkCollapsibleButton()
        self.actionsSection.text = "Scene and Actions"
        self.actionsSection.collapsed = False
        self.actionsSection.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Maximum)
        self.actionsSection.setStyleSheet("ctkCollapsibleButton { border-top: 1px solid #8ED8BA; padding-top: 6px; margin-top: 3px; }")
        actions_layout = qt.QVBoxLayout(self.actionsSection)
        actions_layout.setContentsMargins(8, 6, 8, 6)
        actions_layout.setSpacing(5)
        content_row = qt.QWidget()
        content_layout = qt.QHBoxLayout(content_row)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(16)
        content_layout.setStretch(0, 3)
        content_layout.setStretch(1, 2)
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
        status_layout.addStretch(1)
        info_layout.addWidget(status_row)
        self.sceneInfo = qt.QLabel("No Uploads")
        self.sceneInfo.setObjectName("MonitorHint")
        self.sceneInfo.wordWrap = True
        self.sceneInfo.setTextFormat(qt.Qt.RichText)
        self.sceneInfo.visible = True
        self.sceneInfo.setAlignment(qt.Qt.AlignCenter)
        self.sceneInfo.setStyleSheet("color: #222222; font-size: 11px; border: none;")
        self.sceneInfo.setMinimumHeight(100)
        info_layout.addWidget(self.sceneInfo)
        info_layout.addStretch(1)
        content_layout.addWidget(info_column, 1)
        action_row = qt.QWidget()
        action_row_layout = qt.QVBoxLayout(action_row)
        action_row_layout.setContentsMargins(0, 0, 0, 0)
        action_row_layout.setSpacing(5)
        self.actionLogout = qt.QPushButton("Logout")
        self.actionReload = qt.QPushButton("Reload")
        self.actionSave = qt.QPushButton("Save")
        self.actionImport = qt.QPushButton("Import Scene")
        self.actionClose = qt.QPushButton("Close Scene")
        self.actionStart = qt.QPushButton("Get Started")
        for button in (self.actionLogout, self.actionReload, self.actionSave,
                       self.actionImport, self.actionClose, self.actionStart):
            button.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Fixed)
            button.setMinimumHeight(26)
        self.actionReload.setFixedHeight(26)
        self.actionReload.setIconSize(qt.QSize(13, 13))
        reload_font = self.actionReload.font
        reload_font.setPointSize(10)
        self.actionReload.font = reload_font
        self.actionLogout.connect("clicked()", self.logout)
        self.actionReload.setIcon(self.style().standardIcon(qt.QStyle.SP_BrowserReload))
        self.actionReload.setToolTip("Reload the extension and latest UI from the API")
        self.actionReload.connect("clicked()", self.reload_ui)
        self.actionSave.connect("clicked()", self.save_scene)
        self.actionImport.connect("clicked()", self.import_scene)
        self.actionClose.connect("clicked()", self.close_scene)
        self.actionStart.connect("clicked()", self.start_patient_session)
        action_row_layout.addWidget(self.actionLogout)
        action_row_layout.addWidget(self.actionReload)
        action_row_layout.addWidget(self.actionSave)
        action_row_layout.addWidget(self.actionStart)
        action_row_layout.addWidget(self.actionImport)
        action_row_layout.addWidget(self.actionClose)
        action_column = qt.QWidget()
        action_column_layout = qt.QVBoxLayout(action_column)
        action_column_layout.setContentsMargins(0, 0, 0, 0)
        action_column_layout.addWidget(action_row)
        action_column_layout.addStretch(1)
        content_layout.addWidget(action_column, 1)
        actions_layout.addWidget(content_row)
        self.actionsSection.visible = False
        layout.addWidget(self.actionsSection)

        self.editorSection = ctk.ctkCollapsibleButton()
        self.editorSection.text = "Editor"
        self.editorSection.collapsed = False
        self.editorSection.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Maximum)
        self.editorSection.setStyleSheet("ctkCollapsibleButton { border-top: 1px solid #8ED8BA; padding-top: 6px; margin-top: 3px; }")
        editor_layout = qt.QVBoxLayout(self.editorSection)
        editor_layout.setContentsMargins(8, 6, 8, 6)
        editor_layout.setSpacing(5)
        selectors = qt.QFormLayout()
        self.segmentationSelect = qt.QComboBox()
        self.sourceVolumeSelect = qt.QComboBox()
        selectors.addRow("Segmentation", self.segmentationSelect)
        selectors.addRow("Source volume", self.sourceVolumeSelect)
        editor_layout.addLayout(selectors)
        self._populate_editor_choices()
        self.segmentationSelect.connect("currentIndexChanged(int)", self.editor_selection_changed)
        self.sourceVolumeSelect.connect("currentIndexChanged(int)", self.editor_selection_changed)
        navigation = qt.QHBoxLayout()
        self.previousSlice = qt.QPushButton("Previous")
        self.nextSlice = qt.QPushButton("Next")
        self.currentSlice = qt.QLabel("Slice: —")
        self.currentSlice.setAlignment(qt.Qt.AlignCenter)
        navigation.addWidget(self.previousSlice)
        navigation.addWidget(self.currentSlice, 1)
        navigation.addWidget(self.nextSlice)
        editor_layout.addLayout(navigation)
        range_row = qt.QHBoxLayout()
        self.startSliceLabel = qt.QLabel("Start slice: —")
        self.endSliceLabel = qt.QLabel("End slice: —")
        self.startCorrection = qt.QPushButton("Start Slice")
        self.endCorrection = qt.QPushButton("End Slice")
        range_row.addWidget(self.startSliceLabel)
        range_row.addWidget(self.endSliceLabel)
        range_row.addStretch(1)
        range_row.addWidget(self.startCorrection)
        range_row.addWidget(self.endCorrection)
        editor_layout.addLayout(range_row)
        self.editorHint = qt.QLabel("Select Start Slice to begin correction timing.")
        self.editorHint.setObjectName("MonitorHint")
        self.editorHint.wordWrap = True
        editor_layout.addWidget(self.editorHint)
        self.segmentEditorWidget = None
        self._editor_shown = False
        try:
            self.segmentEditorWidget = slicer.qMRMLSegmentEditorWidget()
            self.segmentEditorWidget.setMinimumHeight(260)
            if not self.host.configure_segment_editor(self.segmentEditorWidget):
                self.editorHint.text = "No SolidBody segmentation is available in this scene."
            editor_layout.addWidget(self.segmentEditorWidget)
        except Exception as error:
            self.editorHint.text = "Segment Editor unavailable: %s" % error
        self.previousSlice.connect("clicked()", self.previous_slice)
        self.nextSlice.connect("clicked()", self.next_slice)
        self.startCorrection.connect("clicked()", self.start_slice)
        self.endCorrection.connect("clicked()", self.end_slice)
        self.editorSection.visible = False
        layout.addWidget(self.editorSection)

        self.dashboard = qt.QLabel("")
        self.dashboard.setObjectName("MonitorHint")
        self.dashboard.wordWrap = True
        self.dashboard.visible = False
        layout.addWidget(self.dashboard)
        layout.addStretch(1)
        stored_token = str(self.tokenEdit.text or "").strip()
        if stored_token:
            qt.QTimer.singleShot(0, self.verify_token)

    def reload_ui(self):
        reloader = getattr(self.host, "reload_monitor_ui", None)
        if reloader is not None:
            self.actionReload.enabled = False
            self.actionReload.text = "Reload"
            reloader()

    def _status(self, online):
        color = "#16A34A" if online else "#DC2626"
        self.statusText.text = "Online" if online else "Offline"
        self.statusText.setStyleSheet("color: %s; font-weight: 600;" % color)
        self.statusDot.setStyleSheet("QLabel { background: %s; border-radius: 5px; }" % color)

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
        self.verifyButton.enabled = True
        self.verifyButton.text = "Verify"
        self.tokenEdit.enabled = True
        if success:
            self._token = str(self.tokenEdit.text or "").strip()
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
        else:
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
        self.authHint.text = "Enter the token and click Verify."
        self.authHint.visible = True

    def login(self):
        if not self._verified:
            return
        self._logged_in = True
        self.loginButton.enabled = False
        self.logoutButton.enabled = True
        self.sessionRow.visible = False
        self.accessSection.visible = False
        self.acknowledgementSection.visible = False
        self.actionsSection.visible = True
        self._refresh_scene_actions()
        self._status(False)
        self.host.check_monitor_status(self._status_result)

    def logout(self):
        self._logged_in = False
        self.loginButton.enabled = True
        self.logoutButton.enabled = False
        self.sessionRow.visible = True
        self.accessSection.visible = True
        self.acknowledgementSection.visible = True
        self.actionsSection.visible = False
        self._editor_shown = False
        self.editorSection.visible = False
        self.dashboard.visible = False
        self.statusDot.visible = True

    def save_scene(self):
        self.host.save_scene()

    def start_patient_session(self):
        starter = getattr(self.host, "start_patient_session", None)
        if starter is not None and starter():
            focus = getattr(self.host, "focus_axial_view", None)
            if focus is not None:
                focus()
            self._show_editor()
            self._refresh_scene_actions()

    def _show_editor(self):
        self._editor_shown = True
        self._populate_editor_choices()
        self.editor_selection_changed()
        if self.segmentEditorWidget is not None:
            try:
                self.host.configure_segment_editor(self.segmentEditorWidget)
            except Exception as error:
                self.editorHint.text = "Segment Editor unavailable: %s" % error
        self.editorSection.visible = True
        self._update_editor_state()

    def _update_editor_state(self):
        state_getter = getattr(self.host, "editor_state", None)
        state = state_getter() if state_getter is not None else {}
        current = state.get("current_slice", "—")
        self.currentSlice.text = "Slice: %s" % current
        self.startSliceLabel.text = "Start slice: %s" % (state.get("start_slice") if state.get("start_slice") is not None else "—")
        self.endSliceLabel.text = "End slice: %s" % (state.get("end_slice") if state.get("end_slice") is not None else "—")
        active = bool(state.get("active"))
        self.previousSlice.enabled = not active
        self.nextSlice.enabled = not active
        self.startCorrection.enabled = not active
        self.endCorrection.enabled = active
        # Keep the explicit selectors usable like the standard Slicer editor;
        # while timing is active, selection changes are ignored until End
        # Slice so the tracked correction target remains stable.
        self.segmentationSelect.enabled = True
        self.sourceVolumeSelect.enabled = True
        self.editorHint.text = "Correction active: scrolling is locked for this slice." if active else "Select Start Slice to begin correction timing."

    def _populate_editor_choices(self):
        segmentation_choices = getattr(self.host, "editor_segmentation_choices", lambda: [])()
        volume_choices = getattr(self.host, "editor_volume_choices", lambda: [])()
        selected_segmentation = ""
        selected_volume = ""
        try:
            if self.segmentationSelect.currentIndex() >= 0:
                selected_segmentation = str(self.segmentationSelect.itemData(self.segmentationSelect.currentIndex()) or "")
            if self.sourceVolumeSelect.currentIndex() >= 0:
                selected_volume = str(self.sourceVolumeSelect.itemData(self.sourceVolumeSelect.currentIndex()) or "")
        except Exception:
            pass
        self.segmentationSelect.blockSignals(True)
        self.sourceVolumeSelect.blockSignals(True)
        self.segmentationSelect.clear()
        self.sourceVolumeSelect.clear()
        solid_index = 0
        for index, (node_id, name) in enumerate(segmentation_choices):
            self.segmentationSelect.addItem(name, node_id)
            if name.startswith("SolidBody"):
                solid_index = index
        for node_id, name in volume_choices:
            self.sourceVolumeSelect.addItem(name, node_id)
        if segmentation_choices:
            self.segmentationSelect.setCurrentIndex(next((i for i, item in enumerate(segmentation_choices) if str(item[0]) == selected_segmentation), solid_index))
        if volume_choices:
            preferred = next((i for i, item in enumerate(volume_choices) if str(item[0]) == selected_volume), 0)
            self.sourceVolumeSelect.setCurrentIndex(preferred)
        self.segmentationSelect.blockSignals(False)
        self.sourceVolumeSelect.blockSignals(False)

    def _selected_editor_nodes(self):
        segmentation = None
        volume = None
        try:
            if self.segmentationSelect.currentIndex() >= 0:
                segmentation = self.host.node_by_id(self.segmentationSelect.itemData(self.segmentationSelect.currentIndex()))
            if self.sourceVolumeSelect.currentIndex() >= 0:
                volume = self.host.node_by_id(self.sourceVolumeSelect.itemData(self.sourceVolumeSelect.currentIndex()))
        except Exception:
            pass
        return segmentation, volume

    def editor_selection_changed(self, index=None):
        if self.segmentEditorWidget is None or self._slice_lock_active_for_ui():
            return
        segmentation, volume = self._selected_editor_nodes()
        configure = getattr(self.host, "configure_segment_editor", None)
        if configure is not None and segmentation is not None and volume is not None:
            if not configure(self.segmentEditorWidget, segmentation, volume):
                self.editorHint.text = "The selected segmentation/source could not be enabled."

    def _slice_lock_active_for_ui(self):
        try:
            return bool(self.host.editor_state().get("active"))
        except Exception:
            return False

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
        starter = getattr(self.host, "start_slice_correction", None)
        segmentation, volume = self._selected_editor_nodes()
        configure = getattr(self.host, "configure_segment_editor", None)
        if configure is not None and segmentation is not None and volume is not None:
            configure(self.segmentEditorWidget, segmentation, volume)
        if starter is not None and starter(self.segmentEditorWidget):
            self._update_editor_state()

    def end_slice(self):
        ender = getattr(self.host, "end_slice_correction", None)
        if ender is not None and ender(self.segmentEditorWidget):
            self._update_editor_state()

    def _refresh_scene_actions(self):
        has_scene = bool(self.host.has_scene())
        if not has_scene:
            self._editor_shown = False
            self.editorSection.visible = False
        started = bool(getattr(self.host, "patient_session_started", lambda: False)())
        self.actionImport.enabled = not has_scene
        self.actionImport.visible = not has_scene
        self.actionClose.enabled = has_scene
        self.actionClose.visible = has_scene
        self.actionClose.text = "Remove Scene"
        self.actionSave.enabled = has_scene
        self.actionStart.visible = has_scene
        self.actionStart.enabled = has_scene
        self.actionStart.text = "Continue" if started else "Get Started"
        if has_scene:
            lines = self.host.scene_info().split("\n")
            formatted = []
            for line in lines:
                if ":" in line:
                    label, value = line.split(":", 1)
                    formatted.append("<b>%s:</b>%s" % (label.strip(), value))
                else:
                    formatted.append(line)
            self.sceneInfo.text = "<div style='line-height:1.35;'>%s</div>" % "<br>".join(formatted)
            self.sceneInfo.setAlignment(qt.Qt.AlignLeft | qt.Qt.AlignVCenter)
            self.sceneInfo.setStyleSheet("color: #1F2937; font-size: 12px; border: none; padding: 2px;")
            self.sceneInfo.setMinimumHeight(78)
        else:
            self.sceneInfo.text = "No Uploads"
            self.sceneInfo.setAlignment(qt.Qt.AlignCenter)
            self.sceneInfo.setStyleSheet("color: #222222; font-size: 11px; border: none;")
            self.sceneInfo.setMinimumHeight(100)

    def import_scene(self):
        self.host.import_scene()
        self._editor_shown = False
        self.editorSection.visible = False
        self._refresh_scene_actions()

    def close_scene(self):
        if self.segmentEditorWidget is not None:
            try:
                self.segmentEditorWidget.setSegmentationNode(None)
                self.segmentEditorWidget.setSourceVolumeNode(None)
            except Exception:
                pass
        if self.host.has_scene():
            self.host.close_scene()
        self._editor_shown = False
        self.editorSection.visible = False
        self._refresh_scene_actions()

    def _status_result(self, success, value):
        if self._logged_in:
            self._status(bool(success))


def create_panel(host):
    return MonitorPanel(host)
