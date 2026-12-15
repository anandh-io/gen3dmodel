"""Minimal API-owned clinical monitoring shell for 3D Slicer."""
import json
import hashlib
import uuid
import importlib
import queue
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPRedirectHandler

import qt
import slicer
import vtk
from slicer.ScriptedLoadableModule import ScriptedLoadableModule, ScriptedLoadableModuleWidget

BASE_URL = "https://scripts-iitmed.vercel.app"
NAME = "Gen3DMonitor"


class SliceWheelBlocker(qt.QObject):
    """Consume wheel events while a guided slice correction is active."""
    def __init__(self, host):
        super().__init__()
        self.host = host

    def eventFilter(self, watched, event):
        try:
            if event.type() == qt.QEvent.Wheel:
                # Allow modified-wheel zoom gestures while blocking the
                # unmodified wheel gesture that changes slice number.
                if event.modifiers() != qt.Qt.NoModifier:
                    return False
                return True
        except Exception:
            pass
        return False


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Gen3DMonitor(ScriptedLoadableModule):
    def __init__(self, parent):
        super().__init__(parent)
        parent.title = NAME
        parent.icon = qt.QIcon(str(Path(__file__).resolve().parent / "Resources/Icons/Gen3DMonitor.png"))
        parent.categories = ["Segmentation"]
        parent.contributors = ["Anandh S (IIT Madras)"]
        parent.helpText = "Clinical monitoring shell for Gen3DModel workflows."
        slicer.app.connect("startupCompleted()", self.add_toolbar)
        qt.QTimer.singleShot(0, self.add_toolbar)

    def add_toolbar(self):
        """Add a compact Monitor shortcut beside Slicer's module selector."""
        main_window = slicer.util.mainWindow()
        if main_window is None:
            return
        toolbar = main_window.moduleSelector()
        if toolbar is None:
            return
        if any(action.objectName == "Gen3DMonitorOpenAction" for action in toolbar.actions()):
            return
        action = qt.QAction(self.parent.icon, NAME, toolbar)
        action.setObjectName("Gen3DMonitorOpenAction")
        action.setToolTip("Open " + NAME)
        action.connect("triggered()", lambda: slicer.util.selectModule(NAME))
        actions = list(toolbar.actions())
        toolbar.insertAction(actions[0] if actions else None, action)
        self.toolbar = toolbar
        self.toolbarAction = action


class Gen3DMonitorWidget(ScriptedLoadableModuleWidget):
    def custom_icon(self, name):
        path = Path(__file__).resolve().parent / "Resources" / "Icons" / ("monitor_%s.svg" % name)
        return qt.QIcon(str(path)) if path.exists() else qt.QIcon()

    def setup(self):
        # Remove Slicer's generic developer Help & Acknowledgement panel;
        # the API-owned monitor UI provides its own acknowledgement section.
        # Slicer may place its generic panel on either the widget or its
        # wrapper parent, depending on the build; hide both variants.
        roots = [self, self.parent]
        try:
            roots.append(self.parent.parent())
        except Exception:
            pass
        for root in roots:
            try:
                for box in root.findChildren("ctkCollapsibleButton"):
                    if "Help" in box.text and "Acknowledg" in box.text:
                        box.hide()
            except Exception:
                pass
        self.layout.setAlignment(qt.Qt.AlignTop)
        self.layout.setSpacing(5)
        self.results = queue.Queue()
        self._api_ui_updated_at = ""
        self.pending = False
        self._monitor_access_token = ""
        self._monitor_session_id = ""
        self._init_sessions()
        self._active_scene_path = ""
        self._working_scene_path = ""
        self._slice_lock_active = False
        self._slice_lock_offset = None
        self._slice_observer_tag = None
        self._slice_interaction_observer_tag = None
        self._segmentation_observer_tag = None
        self._slice_start_monotonic = None
        self._slice_active_index = None
        self._slice_view_filter = SliceWheelBlocker(self)
        self._slice_view_filtered = None
        self._slice_filtered_objects = []
        self._slice_view_disabled = None
        self._slice_widget_disabled = None
        self._previous_layout = None
        self._quit_hook_connected = False
        try:
            slicer.app.connect("aboutToQuit()", self._on_application_quit)
            self._quit_hook_connected = True
        except Exception:
            pass
        self._slice_lock_timer = qt.QTimer()
        # MRML ModifiedEvent/EndInteractionEvent and the wheel-event filter
        # provide the primary lock. This lightweight watchdog only needs a
        # 10 ms fallback cadence; 1 ms caused unnecessary CPU wake-ups.
        self._slice_lock_timer.setInterval(10)
        self._slice_lock_timer.connect("timeout()", self._enforce_slice_lock)
        self._editor_touch_timer = qt.QTimer()
        self._editor_touch_timer.setSingleShot(True)
        self._editor_touch_timer.setInterval(300)
        self._editor_touch_timer.connect("timeout()", self._commit_editor_touch)
        self._editor_parameter_node = None
        self._active_editor_effect = ""
        self.monitor_icon = qt.QIcon(str(Path(__file__).resolve().parent / "Resources/Icons/Gen3DMonitor.png"))
        self.content = qt.QWidget()
        self.contentLayout = qt.QVBoxLayout(self.content)
        self.contentLayout.setContentsMargins(0, 0, 0, 0)
        # Keep the loading panel inside the content widget and center it in
        # both axes. A standalone QLabel can briefly become a native top-level
        # window during reload, producing the geometry warning seen in Slicer.
        self.loading = qt.QWidget(self.content)
        loading_layout = qt.QVBoxLayout(self.loading)
        loading_layout.setContentsMargins(12, 12, 12, 12)
        loading_layout.setSpacing(6)
        loading_layout.setAlignment(qt.Qt.AlignCenter)
        loading_layout.addStretch(1)
        loading_logo = qt.QLabel(self.loading)
        loading_logo.setAlignment(qt.Qt.AlignCenter)
        loading_logo.setPixmap(self.monitor_icon.pixmap(64, 64))
        loading_layout.addWidget(loading_logo, 0, qt.Qt.AlignCenter)
        loading_title = qt.QLabel("Gen3DMonitor", self.loading)
        loading_title.setAlignment(qt.Qt.AlignCenter)
        loading_title.setStyleSheet("QLabel { color: #16324F; font-size: 18px; font-weight: 600; }")
        loading_layout.addWidget(loading_title, 0, qt.Qt.AlignCenter)
        self.loadingText = qt.QLabel("Loading Gen3D Monitor…", self.loading)
        self.loadingText.setAlignment(qt.Qt.AlignCenter)
        self.loadingText.setStyleSheet("QLabel { color: #64748B; font-size: 12px; }")
        loading_layout.addWidget(self.loadingText, 0, qt.Qt.AlignCenter)
        loading_layout.addStretch(1)
        self.contentLayout.addWidget(self.loading, 1)
        self.layout.addWidget(self.content, 1)
        # PythonQt's QTimer wrapper in Slicer accepts the no-argument form.
        self.timer = qt.QTimer()
        self.timer.setInterval(100)
        self.timer.connect("timeout()", self.poll)
        self.timer.start()
        qt.QTimer.singleShot(0, self.load_ui)

    def request(self, path, payload, callback):
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        def work():
            try:
                request = Request(BASE_URL + path, data=data, headers=headers)
                opener = build_opener() if path == "/version" else build_opener(NoRedirect())
                with opener.open(request, timeout=15) as response:
                    api_ui_updated = response.headers.get("X-Gen3D-UI-Updated", "") if path == "/monitor/ui" else ""
                    raw = response.read(4 * 1024 * 1024 + 1)
                    if len(raw) > 4 * 1024 * 1024:
                        raise ValueError("Monitor API response is too large")
                    value = raw.decode("utf-8")
                if api_ui_updated:
                    self._api_ui_updated_at = str(api_ui_updated)
                self.results.put((callback, True, value))
            except Exception as error:
                self.results.put((callback, False, error))
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _friendly_network_error(error):
        """Convert transport exceptions into actionable UI text."""
        raw = str(error or "").strip()
        text = raw.lower()
        if "11001" in text or "getaddrinfo failed" in text or "name or service not known" in text:
            return "Internet/DNS lookup failed. Check the network connection or DNS settings."
        if "timed out" in text or "timeout" in text:
            return "The server did not respond in time. Check the Internet connection and try Reload again."
        if "connection refused" in text or "actively refused" in text:
            return "The server refused the connection. The service may be unavailable."
        if "network is unreachable" in text or "no route" in text:
            return "The network is unreachable. Check the workstation network connection."
        return "Network request failed. Check the Internet connection and try Reload again."

    def show_message(self, title, message, error=False):
        """Show a centered Gen3D-style informational/error popup."""
        dialog = qt.QDialog(slicer.util.mainWindow())
        dialog.setWindowTitle(str(title))
        dialog.setModal(True)
        dialog.setMinimumWidth(380)
        accent = "#B91C1C" if error else "#16324F"
        button_color = "#DC2626" if error else "#1976D2"
        dialog.setStyleSheet(
            "QDialog { background: #FFFFFF; }"
            "QLabel#MessageTitle { color: %s; font-size: 15px; font-weight: 600; }"
            "QLabel#MessageBody { color: #263238; font-size: 12px; padding: 4px; }"
            "QPushButton { min-height: 32px; min-width: 100px; padding: 4px 18px; "
            "border: 1px solid %s; border-radius: 6px; background: %s; color: white; font-weight: 600; }"
            "QPushButton:hover { border: 2px solid %s; }"
            % (accent, button_color, button_color, accent)
        )
        outer = qt.QVBoxLayout(dialog)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(10)
        row = qt.QHBoxLayout()
        icon = qt.QLabel("!" if error else "i")
        icon.setAlignment(qt.Qt.AlignCenter)
        icon.setStyleSheet("QLabel { color: white; background: %s; border-radius: 12px; min-width: 24px; max-width: 24px; min-height: 24px; max-height: 24px; font-weight: bold; }" % button_color)
        row.addWidget(icon, 0)
        heading = qt.QLabel(str(title))
        heading.setObjectName("MessageTitle")
        row.addWidget(heading, 1)
        outer.addLayout(row)
        body = qt.QLabel(str(message))
        body.setObjectName("MessageBody")
        body.wordWrap = True
        outer.addWidget(body)
        buttons = qt.QHBoxLayout()
        buttons.setAlignment(qt.Qt.AlignCenter)
        ok = qt.QPushButton("OK")
        buttons.addWidget(ok, 0, qt.Qt.AlignCenter)
        outer.addLayout(buttons)
        ok.connect("clicked()", dialog.accept)
        dialog.exec_()

    def load_ui(self):
        self.loadingText.text = "Loading Gen3D Monitor…"
        self.loading.visible = True
        self.request("/monitor/ui", None, self.install_ui)

    def reload_monitor_ui(self):
        # Reload both the installed extension Python file and the API-owned UI.
        # Defer until the current Qt callback returns so Slicer can safely
        # tear down this widget before constructing the fresh module instance.
        qt.QTimer.singleShot(0, self._reload_module)

    def _reload_module(self):
        try:
            self._remove_label_picker()
            importlib.invalidate_caches()
            slicer.util.reloadScriptedModule("Gen3DMonitor")
            # Selecting after the reload gives Slicer a fresh widget instance;
            # the delayed call avoids re-entering the current Qt callback.
            qt.QTimer.singleShot(150, lambda: slicer.util.selectModule("Gen3DMonitor"))
        except Exception as error:
            print("[Gen3DMonitor] Reload failed: %s" % error)
            if getattr(self, "panel", None) is not None:
                self.panel.actionReload.text = "Reload"
                self.panel.actionReload.enabled = True
            self.loadingText.text = "Could not reload Gen3DMonitor: %s" % self._friendly_network_error(error)
            self.loading.visible = True

    def install_ui(self, success, value):
        if not success:
            print("[Gen3DMonitor] UI request failed: %s" % value)
            self.loadingText.text = "Unable to load Gen3D Monitor UI: %s" % self._friendly_network_error(value)
            return
        namespace = {"__name__": "gen3dmonitor_remote_ui"}
        exec(compile(value, "<Gen3DMonitor API UI>", "exec"), namespace)
        old_panel = getattr(self, "panel", None)
        if old_panel is not None:
            self.contentLayout.removeWidget(old_panel)
            old_panel.deleteLater()
        self.panel = namespace["create_panel"](self)
        self.contentLayout.addWidget(self.panel)
        self.loading.hide()

    def extension_update_info(self):
        """Return local host-file and API UI source timestamps for the footer."""
        def display(path):
            try:
                return datetime.fromtimestamp(Path(path).stat().st_mtime).strftime("%d %b %Y, %I:%M %p")
            except Exception:
                return "—"
        local = display(__file__)
        global_updated = self._api_ui_updated_at
        if global_updated:
            try:
                global_updated = datetime.fromisoformat(global_updated.replace("Z", "+00:00")).astimezone().strftime("%d %b %Y, %I:%M %p")
            except Exception:
                pass
        else:
            global_updated = "—"
        return local, global_updated

    def verify_monitor_token(self, token, callback):
        self._monitor_access_token = str(token or "").strip()
        self.request("/monitor/auth/verify", {"access_token": token}, callback)

    @staticmethod
    def _session_now():
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    def _init_sessions(self):
        # Slicer's Python namespace survives Ctrl+R but not an application restart.
        self._session_dir = Path(slicer.app.settings().fileName()).parent / "Gen3DMonitorSessions"
        self._session_sending = set()
        self._monitor_access_token = str(slicer.app.settings().value("Gen3DMonitor/AccessToken", "") or "")
        self._session = getattr(slicer, "_gen3d_session", None)
        if self._session:
            self._monitor_session_id = self._session["session_id"]
            self._monitor_access_token = slicer._gen3d_session_token
        self._session_timer = qt.QTimer()
        self._session_timer.setInterval(300000)
        self._session_timer.connect("timeout()", self._session_checkpoint)
        self._session_timer.start()
        self._session_checkpoint()

    def _write_session(self, event):
        path = self._session_dir / (event["session_id"] + ".json")
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(event), encoding="utf-8")
        temp.replace(path)

    def _session_lock(self, sid):
        self._session_dir.mkdir(parents=True, exist_ok=True)
        lock = qt.QLockFile(str(self._session_dir / (sid + ".lock")))
        # Never expire a lock based on age. An offline process can still be active.
        lock.setStaleLockTime(0)
        return lock if lock.tryLock(0) else None

    def _session_checkpoint(self):
        try:
            if self._session:
                self._session["last_seen"] = self._session_now()
                self._write_session(self._session)
                if not self._session.get("confirmed"):
                    self._send_session(self._session)
            token = self._monitor_access_token
            if not token:
                return
            for path in self._session_dir.glob("*.json"):
                if path.stem == self._monitor_session_id or path.stem in self._session_sending:
                    continue
                try:
                    lock = self._session_lock(path.stem)
                    if lock is None:
                        continue
                    try:
                        event = json.loads(path.read_text(encoding="utf-8"))
                        if event["session_id"] != path.stem or event["owner"] != hashlib.sha256(token.encode()).hexdigest():
                            continue
                        if not event.get("logout_at"):
                            event.update(logout_at=event["last_seen"], logout_reason="recovered")
                            self._write_session(event)
                        self._send_session(event)
                    finally:
                        lock.unlock()
                except (OSError, ValueError, KeyError) as error:
                    print("[Gen3DMonitor] Session recovery deferred:", error)
        except Exception as error:
            print("[Gen3DMonitor] Session checkpoint deferred:", error)

    def monitor_login(self, token, callback):
        self._monitor_access_token = token
        self._session_checkpoint()
        if self._session:
            return self._monitor_session_id
        sid = str(uuid.uuid4())
        now = self._session_now()
        event = dict(session_id=sid, login_at=now, last_seen=now,
                     owner=hashlib.sha256(token.encode()).hexdigest())
        lock = self._session_lock(sid)
        if lock is None:
            raise RuntimeError("Could not start a local operator session.")
        self._write_session(event)
        slicer._gen3d_session_lock = lock
        slicer._gen3d_session_token = token
        slicer._gen3d_session = self._session = event
        self._monitor_session_id = sid
        self._send_session(event, callback)
        return sid

    def _send_session(self, event, callback=None, synchronous=False):
        sid = event["session_id"]
        closing = bool(event.get("logout_at"))
        if sid in self._session_sending and not closing:
            return
        payload = {k: event[k] for k in ("session_id", "login_at", "logout_at", "logout_reason") if k in event}
        payload["session_id"] = event.get("server_id", sid)
        payload["access_token"] = self._monitor_access_token
        path = "/monitor/auth/logout" if closing else "/monitor/auth/login"
        self._session_sending.add(sid)

        def completed(success, value):
            self._session_sending.discard(sid)
            # Older deployments generate their own ID. Keep it for logout
            # while the local journal and UI continue using the original ID.
            if (not closing and success and isinstance(value, dict) and value.get("recorded")
                    and value.get("session_id") and value["session_id"] != sid):
                event["server_id"] = value["session_id"]
                self._write_session(event)
                value = dict(value, session_id=sid)
                if event.get("logout_at"):
                    self._send_session(event)
            ok = (success and isinstance(value, dict) and value.get("recorded")
                  and value.get("session_id") == payload["session_id"] and (not closing or value.get("logout_at")))
            if ok and closing:
                (self._session_dir / (sid + ".json")).unlink(missing_ok=True)
            elif ok and self._session is event:
                event["confirmed"] = True
            if callback and (closing or self._session is event):
                callback(bool(ok), value)

        try:
            if synchronous:
                request = Request(BASE_URL + path, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
                with build_opener(NoRedirect()).open(request, timeout=4) as response:
                    completed(True, json.loads(response.read(1024 * 1024)))
            else:
                self.request(path, payload, completed)
        except Exception:
            completed(False, None)

    def _finish_session(self, reason, callback=None):
        if not self._session:
            return
        event = self._session
        event.update(logout_at=self._session_now(), logout_reason=reason)
        self._write_session(event)
        self._monitor_session_id = ""
        slicer._gen3d_session = self._session = None
        slicer._gen3d_session_token = ""
        slicer._gen3d_session_lock.unlock()
        slicer._gen3d_session_lock = None
        self._send_session(event, callback, synchronous=reason == "slicer_closed")

    def monitor_logout(self, token, session_id, callback=None):
        if session_id == self._monitor_session_id:
            self._finish_session("manual", callback)

    def monitor_sessions(self, token, callback):
        self.request("/monitor/sessions", {"access_token": token}, callback)

    def sync_monitor_data(self, token, metadata, trigger, callback=None):
        self.request("/monitor/sync", {"access_token": token, "metadata": metadata, "trigger": trigger}, callback or (lambda success, value: None))

    def sync_monitor_data_sync(self, token, metadata, trigger):
        """Best-effort synchronous final snapshot for application shutdown."""
        payload = json.dumps({"access_token": token, "metadata": metadata, "trigger": trigger}, allow_nan=False).encode("utf-8")
        request = Request(BASE_URL + "/monitor/sync", data=payload, headers={"Accept": "application/json", "Content-Type": "application/json"})
        with build_opener(NoRedirect()).open(request, timeout=4) as response:
            response.read(1024 * 1024)

    def check_monitor_status(self, callback):
        self.request("/version", None, lambda success, value: callback(success, value))

    def check_internet_status(self, callback):
        """Check general Internet access without consuming Vercel usage."""
        def work():
            try:
                request = Request(
                    "https://www.gstatic.com/generate_204",
                    headers={"Accept": "*/*", "Cache-Control": "no-cache"},
                )
                with build_opener(NoRedirect()).open(request, timeout=3) as response:
                    code = int(response.getcode() or 0)
                self.results.put((callback, code in (200, 204), {"status": code}))
            except Exception as error:
                self.results.put((callback, False, error))
        threading.Thread(target=work, daemon=True).start()

    def has_scene(self):
        if not self._scene_name().startswith("HN_"):
            return False
        for node in self._scene_data_nodes():
            try:
                if node.IsA("vtkMRMLScalarVolumeNode"):
                    image = node.GetImageData()
                    if image is not None and image.GetNumberOfPoints() > 0:
                        return True
                elif node.IsA("vtkMRMLSegmentationNode"):
                    if node.GetSegmentation().GetNumberOfSegments() > 0:
                        return True
                elif node.IsA("vtkMRMLModelNode"):
                    polydata = node.GetPolyData()
                    if polydata is not None and polydata.GetNumberOfPoints() > 0:
                        return True
            except Exception:
                pass
        return False

    @staticmethod
    def _now_iso():
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    def _metadata_node(self, create=False):
        nodes = slicer.mrmlScene.GetNodesByClass("vtkMRMLScriptedModuleNode")
        for index in range(nodes.GetNumberOfItems()):
            node = nodes.GetItemAsObject(index)
            if node is not None and node.GetAttribute("Gen3DMonitor.Metadata") == "1":
                return node
        if create:
            # Some Slicer Python builds expose neither AddNewNode nor
            # CreateNode on vtkMRMLScene; construct the MRML node directly.
            node = slicer.vtkMRMLScriptedModuleNode()
            node.SetName("Gen3DMonitor_Metadata")
            slicer.mrmlScene.AddNode(node)
            node.SetAttribute("Gen3DMonitor.Metadata", "1")
            return node
        return None

    def _metadata(self):
        node = self._metadata_node(False)
        if node is None:
            return {}, None
        try:
            value = json.loads(str(node.GetAttribute("Gen3DMonitor.MetadataJson") or "{}"))
            return value if isinstance(value, dict) else {}, node
        except Exception:
            return {}, node

    def start_patient_session(self):
        if not self.has_scene():
            return False
        metadata, node = self._metadata()
        now = self._now_iso()
        if not metadata.get("created_at"):
            metadata["created_at"] = now
        if not metadata.get("started_at"):
            metadata["started_at"] = metadata.get("created_at") or now
        metadata.setdefault("schema_version", "1.0")
        metadata.setdefault("patient_id", self._scene_name())
        metadata.setdefault("session", {})
        metadata["session"]["started_at"] = metadata.get("started_at")
        if node is None:
            node = self._metadata_node(True)
        node.SetAttribute("Gen3DMonitor.MetadataJson", json.dumps(metadata, separators=(",", ":")))
        return True

    def patient_session_started(self):
        metadata, _ = self._metadata()
        return bool(metadata.get("created_at") or metadata.get("started_at"))

    def monitor_data(self):
        metadata, _ = self._metadata()
        return metadata if isinstance(metadata, dict) else {}

    def set_monitor_operator(self, operator_name):
        """Persist the verified team member on the current scene metadata."""
        name = str(operator_name or "").strip()
        if not name or not self.has_scene():
            return False
        metadata, node = self._metadata()
        if node is None:
            node = self._metadata_node(True)
        operators = metadata.setdefault("operators", [])
        if not isinstance(operators, list):
            operators = []
            metadata["operators"] = operators
        if name not in operators:
            operators.append(name)
        node.SetAttribute("Gen3DMonitor.MetadataJson", json.dumps(metadata, separators=(",", ":")))
        return True

    def record_monitor_login(self, event):
        if not self.has_scene() or not isinstance(event, dict):
            return False
        metadata, node = self._metadata()
        if node is None:
            node = self._metadata_node(True)
        entries = metadata.setdefault("login_events", [])
        if not isinstance(entries, list):
            entries = []
            metadata["login_events"] = entries
        session_id = str(event.get("session_id") or "")
        if not any(isinstance(item, dict) and item.get("session_id") == session_id for item in entries):
            entries.append({"session_id": session_id, "operator": event.get("user_name", ""), "login_at": event.get("login_at"), "logout_at": None})
        node.SetAttribute("Gen3DMonitor.MetadataJson", json.dumps(metadata, separators=(",", ":")))
        return True

    def record_monitor_logout(self, event):
        if not self.has_scene() or not isinstance(event, dict):
            return False
        metadata, node = self._metadata()
        if node is None:
            return False
        entries = metadata.get("login_events") if isinstance(metadata.get("login_events"), list) else []
        session_id = str(event.get("session_id") or "")
        for item in reversed(entries):
            if isinstance(item, dict) and (not session_id or item.get("session_id") == session_id) and not item.get("logout_at"):
                item["logout_at"] = event.get("logout_at")
                break
        node.SetAttribute("Gen3DMonitor.MetadataJson", json.dumps(metadata, separators=(",", ":")))
        return True

    def end_patient_session(self):
        """Record that work on the current patient was explicitly ended."""
        if not self.has_scene():
            return False
        metadata, node = self._metadata()
        if node is None:
            node = self._metadata_node(True)
        now = self._now_iso()
        metadata["ended_at"] = now
        metadata.setdefault("session", {})["last_ended_at"] = now
        node.SetAttribute("Gen3DMonitor.MetadataJson", json.dumps(metadata, separators=(",", ":")))
        return True

    def touch_editor_updated(self):
        """Update only the correction-interaction timestamp."""
        metadata, node = self._metadata()
        if node is None:
            return False
        metadata["updated_at"] = self._now_iso()
        node.SetAttribute("Gen3DMonitor.MetadataJson", json.dumps(metadata, separators=(",", ":")))
        return True

    def _segmentation_modified(self, caller, event):
        # Only real Paint/Erase edits update the correction timestamp.
        if self._slice_lock_active and self._active_editor_effect in ("Paint", "Erase"):
            # Brush strokes can emit many ModifiedEvents. Coalesce them into
            # one metadata write after the user pauses briefly.
            self._editor_touch_timer.start()

    def _commit_editor_touch(self):
        if self._slice_lock_active and self._active_editor_effect in ("Paint", "Erase"):
            self.touch_editor_updated()

    def _on_application_quit(self):
        """Persist the end time when Slicer exits with a saved scene open."""
        try:
            self._finish_session("slicer_closed")
        except Exception as error:
            print("[Gen3DMonitor] Session close deferred:", error)
        try:
            if self._slice_lock_active:
                self.end_slice_correction(None)
            if not self.has_scene() or not self.end_patient_session():
                return
            filename = str(self._working_scene_path or "")
            if filename:
                filename = str(self._monitoring_scene_path(filename))
            if not filename:
                source = str(self._active_scene_path or slicer.mrmlScene.GetURL() or "")
                if source:
                    filename = str(self._monitoring_scene_path(source))
            if filename:
                slicer.util.saveScene(filename)
            if self._monitor_access_token:
                self.sync_monitor_data_sync(self._monitor_access_token, self.monitor_data(), "application_exit")
        except Exception:
            # Application shutdown must never be blocked by monitoring.
            pass

    def _solidbody_segmentation(self):
        nodes = slicer.mrmlScene.GetNodesByClass("vtkMRMLSegmentationNode")
        for index in range(nodes.GetNumberOfItems()):
            node = nodes.GetItemAsObject(index)
            if node is not None and str(node.GetName() or "").startswith("SolidBody"):
                return node
        return None

    def _source_volume(self):
        nodes = slicer.mrmlScene.GetNodesByClass("vtkMRMLScalarVolumeNode")
        fallback = None
        for index in range(nodes.GetNumberOfItems()):
            node = nodes.GetItemAsObject(index)
            if node is None or node.GetImageData() is None:
                continue
            try:
                if node.GetLabelMap():
                    continue
            except Exception:
                pass
            if fallback is None:
                fallback = node
            name = str(node.GetName() or "").upper()
            if "RTSTRUCT" not in name and "SEGMENT" not in name:
                return node
        return fallback

    @staticmethod
    def _set_editor_node(editor_widget, method_name, node):
        setter = getattr(editor_widget, method_name, None)
        if callable(setter):
            setter(node)
            return True
        setter = getattr(editor_widget, method_name[:1].upper() + method_name[1:], None)
        if callable(setter):
            setter(node)
            return True
        return False

    def _configure_editor_selectors(self, editor_widget):
        try:
            selectors = editor_widget.findChildren(slicer.qMRMLNodeComboBox)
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

    def _lock_solidbody_selectors(self, editor_widget, lock=True):
        try:
            selectors = editor_widget.findChildren(slicer.qMRMLNodeComboBox)
        except Exception:
            selectors = []
        for selector in selectors:
            try:
                selector.setEnabled(not lock)
            except Exception:
                pass
        # PythonQt may not expose qMRMLNodeComboBox as a findChildren type;
        # apply the same lock by class name for those wrappers.
        try:
            for child in editor_widget.findChildren(qt.QWidget):
                class_name = str(child.metaObject().className())
                if "NodeComboBox" in class_name:
                    child.setEnabled(not lock)
        except Exception:
            pass

    def _set_editor_tools_enabled(self, editor_widget, enabled):
        """Enable/disable native effect and action buttons without touching selectors."""
        try:
            children = editor_widget.findChildren(qt.QWidget)
        except Exception:
            children = []
        for child in children:
            try:
                class_name = str(child.metaObject().className())
                if "qMRMLNodeComboBox" in class_name:
                    continue
                if ("Button" in class_name or "Effect" in class_name) and "NodeComboBox" not in class_name:
                    if not enabled:
                        child.setEnabled(False)
                        continue
                    def _value(name):
                        value = getattr(child, name, "")
                        return value() if callable(value) else value
                    descriptor = " ".join((
                        str(_value("toolTip") or ""),
                        str(_value("text") or ""),
                        str(_value("objectName") or ""),
                        class_name,
                    )).lower()
                    allowed = any(token in descriptor for token in (
                        "paint", "point", "erase", "undo", "redo", "mouse", "select", "pointer"
                    ))
                    child.setEnabled(bool(allowed))
            except Exception:
                pass

    def _hide_native_editor_controls(self, editor_widget):
        """Leave the Segment Editor engine, but hide its unrestricted UI."""
        try:
            children = editor_widget.findChildren(qt.QWidget)
        except Exception:
            children = []
        for child in children:
            try:
                class_name = str(child.metaObject().className())
                if "NodeComboBox" in class_name or "EffectButton" in class_name or "SegmentsTable" in class_name:
                    child.hide()
                elif class_name in ("QPushButton", "QToolButton"):
                    descriptor = "%s %s %s" % (str(getattr(child, "toolTip", "") or ""), str(getattr(child, "text", "") or ""), class_name)
                    if not any(token in descriptor.lower() for token in ("undo", "redo")):
                        child.hide()
            except Exception:
                pass

    @staticmethod
    def _editable_segment(segment):
        return segment is not None and str(segment.GetName()).strip().casefold() not in ("body", "support")

    def editor_segment_choices(self):
        segmentation = self._solidbody_segmentation()
        if segmentation is None:
            return []
        ids = vtk.vtkStringArray()
        segmentation.GetSegmentation().GetSegmentIDs(ids)
        choices = []
        for i in range(ids.GetNumberOfValues()):
            segment_id = ids.GetValue(i)
            segment = segmentation.GetSegmentation().GetSegment(segment_id)
            if self._editable_segment(segment):
                choices.append((segment_id, segment.GetName(), segment.GetColor()))
        return choices

    def select_editor_segment(self, segment_id):
        node = self._solidbody_segmentation()
        if node is None or not segment_id or self._editor_parameter_node is None:
            return
        if self._editable_segment(node.GetSegmentation().GetSegment(str(segment_id))):
            self._editor_parameter_node.SetSelectedSegmentID(str(segment_id))

    def set_editor_effect(self, editor_widget, effect_name):
        if effect_name in ("Paint", "Erase"):
            editor = self._editor_parameter_node
            sid = editor.GetSelectedSegmentID() if editor is not None else None
            node = self._solidbody_segmentation()
            if not sid or node is None or not self._editable_segment(node.GetSegmentation().GetSegment(sid)):
                effect_name = None
        self._active_editor_effect = str(effect_name or "")
        try:
            setter = getattr(editor_widget, "setActiveEffectByName", None)
            if callable(setter):
                setter(effect_name or "")
                return
            setter = getattr(editor_widget, "setActiveEffect", None)
            if callable(setter):
                setter(effect_name or "")
        except Exception:
            pass

    def _remove_label_picker(self):
        shortcut = getattr(self, "_label_shortcut", None)
        if shortcut is not None:
            shortcut.setEnabled(False)
            shortcut.deleteLater()
            self._label_shortcut = None

    def cleanup(self):
        self._remove_label_picker()
        panel = getattr(self, "panel", None)
        for owner, names in ((self, ("timer", "_session_timer", "_slice_lock_timer", "_editor_touch_timer")),
                             (panel, ("metadataTimer", "syncTimer", "statusTimer"))):
            for name in names:
                timer = getattr(owner, name, None)
                if timer is not None:
                    timer.stop()
        slicer.app.disconnect("aboutToQuit()", self._on_application_quit)
        if panel is not None:
            panel.deleteLater()
            self.panel = None

    def exit(self):
        self._remove_label_picker()

    def enter(self):
        if getattr(self, "_slice_lock_active", False):
            self._install_label_picker()

    def _install_label_picker(self):
        self._remove_label_picker()
        shortcut = qt.QShortcut(qt.QKeySequence("D"), self.parent)
        shortcut.setAutoRepeat(False)
        shortcut.connect("activated()", self._pick_hovered_label)
        self._label_shortcut = shortcut

    def _pick_hovered_label(self):
        if (not self._slice_lock_active or self._editor_parameter_node is None
                or slicer.util.selectedModule() != NAME):
            return
        try:
            view = self._slice_view().sliceView()
            point = view.mapFromGlobal(qt.QCursor.pos())
            if not view.rect.contains(point):
                return
            # Convert logical Qt pixels to VTK pixels, including high-DPI displays.
            width, height = view.renderWindow().GetSize()
            x = int(point.x() * width / view.width)
            y = height - 1 - int(point.y() * height / view.height)
            self._pick_visible_label((x, y))
        except Exception as error:
            print("[Gen3DMonitor] Hover selection failed: %s" % error)

    def _pick_visible_label(self, position):
        widget = self._slice_view()
        segmentation = self._solidbody_segmentation()
        if widget is None or segmentation is None or segmentation.GetDisplayNode() is None:
            return
        # VTK event coordinates already use the slice's lower-left pixel origin.
        matrix = widget.sliceLogic().GetSliceNode().GetXYToRAS()
        ras = matrix.MultiplyPoint((position[0], position[1], 0, 1))[:3]
        manager = widget.sliceView().displayableManagerByClassName(
            "vtkMRMLSegmentationsDisplayableManager2D")
        ids = vtk.vtkStringArray()
        manager.GetVisibleSegmentsForPosition(ras, segmentation.GetDisplayNode(), ids)
        editable = [ids.GetValue(i) for i in range(ids.GetNumberOfValues())
                    if self._editable_segment(segmentation.GetSegmentation().GetSegment(ids.GetValue(i)))]
        if not editable:
            return
        segment_id = editable[0]
        if len(editable) > 1:
            menu = qt.QMenu(widget)
            try:
                choices = []
                for sid in editable:
                    segment = segmentation.GetSegmentation().GetSegment(sid)
                    choices.append((menu.addAction(segment.GetName()), sid))
                action = menu.exec_(qt.QCursor.pos())
                segment_id = next((sid for item, sid in choices if item == action), None)
            finally:
                menu.deleteLater()
        if not segment_id or not self._slice_lock_active:
            return
        self.select_editor_segment(segment_id)
        callback = getattr(self, "_monitor_segment_selection_callback", None)
        if callback:
            callback(segment_id)

    def clear_editor_effect(self, editor_widget):
        self.set_editor_effect(editor_widget, None)

    def editor_undo(self, editor_widget):
        try:
            editor_widget.undo()
        except Exception:
            pass

    def editor_redo(self, editor_widget):
        try:
            editor_widget.redo()
        except Exception:
            pass

    def node_by_id(self, node_id):
        if not node_id:
            return None
        return slicer.mrmlScene.GetNodeByID(str(node_id))

    def editor_segmentation_choices(self):
        result = []
        nodes = slicer.mrmlScene.GetNodesByClass("vtkMRMLSegmentationNode")
        for index in range(nodes.GetNumberOfItems()):
            node = nodes.GetItemAsObject(index)
            if node is not None:
                result.append((str(node.GetID()), str(node.GetName() or node.GetID())))
        return result

    def editor_volume_choices(self):
        result = []
        nodes = slicer.mrmlScene.GetNodesByClass("vtkMRMLScalarVolumeNode")
        for index in range(nodes.GetNumberOfItems()):
            node = nodes.GetItemAsObject(index)
            if node is not None and node.GetImageData() is not None:
                result.append((str(node.GetID()), str(node.GetName() or node.GetID())))
        return result

    def configure_segment_editor(self, editor_widget, segmentation=None, volume=None):
        """Bind the embedded editor to the existing SolidBody and CT nodes."""
        segmentation = segmentation or self._solidbody_segmentation()
        volume = volume or self._source_volume()
        if segmentation is None or volume is None:
            return False
        editor_widget.setMRMLScene(slicer.mrmlScene)
        if self._editor_parameter_node is None:
            try:
                self._editor_parameter_node = slicer.mrmlScene.AddNewNodeByClass(
                    "vtkMRMLSegmentEditorNode", "Gen3DMonitor Editor"
                )
                self._editor_parameter_node.SetAttribute("Gen3DMonitor.Editor", "true")
            except Exception:
                self._editor_parameter_node = None
        if self._editor_parameter_node is not None and hasattr(editor_widget, "setMRMLSegmentEditorNode"):
            editor_widget.setMRMLSegmentEditorNode(self._editor_parameter_node)
        self._configure_editor_selectors(editor_widget)
        # Explicitly replace any auto-selected RTSTRUCT.  Segmentation must be
        # assigned before the source volume; otherwise Slicer logs
        # "need to set segment editor and segmentation nodes first".
        self._set_editor_node(editor_widget, "setSegmentationNode", segmentation)
        self._set_editor_node(editor_widget, "setSourceVolumeNode", volume)
        # Bind the parameter node as well.  In some Slicer/PythonQt builds
        # the widget dropdowns update visually but the parameter node remains
        # unbound; Paint/Erase then show a brush cursor but commit no voxels.
        if self._editor_parameter_node is not None:
            try:
                self._editor_parameter_node.SetAndObserveSegmentationNode(segmentation)
            except Exception:
                try:
                    self._editor_parameter_node.SetSegmentationNode(segmentation)
                except Exception:
                    pass
            try:
                self._editor_parameter_node.SetAndObserveSourceVolumeNode(volume)
            except Exception:
                try:
                    self._editor_parameter_node.SetSourceVolumeNode(volume)
                except Exception:
                    pass
            # The custom UI does not expose Segment Editor's overlap menu.
            # Force single-label voxel ownership: painting a voxel removes it
            # from other visible segments instead of creating overlaps.
            try:
                overwrite = getattr(slicer.vtkMRMLSegmentEditorNode, "OverwriteAllSegments", None)
                if overwrite is not None:
                    self._editor_parameter_node.SetOverwriteMode(overwrite)
            except Exception:
                pass
        # Keep the entire native editor inactive until Start Slice.
        editor_widget.setEnabled(False)
        self._set_editor_tools_enabled(editor_widget, False)
        # Keep the automatically selected segmentation and CT fixed for this
        # monitoring workflow; users cannot switch either native dropdown.
        self._lock_solidbody_selectors(editor_widget, True)
        self._hide_native_editor_controls(editor_widget)
        try:
            selected_segmentation = editor_widget.segmentationNode()
            selected_volume = editor_widget.sourceVolumeNode()
            return selected_segmentation == segmentation and selected_volume == volume
        except Exception:
            return True

    def _slice_view(self):
        try:
            return slicer.app.layoutManager().sliceWidget("Red")
        except Exception:
            return None

    def _slice_bounds(self):
        widget = self._slice_view()
        if widget is None:
            return 0.0, 1.0
        logic = widget.sliceLogic()
        bounds = [0.0] * 6
        try:
            logic.GetLowestVolumeSliceBounds(bounds)
            low, high = sorted((float(bounds[4]), float(bounds[5])))
            if high > low:
                return low, high
        except Exception:
            pass
        volume = self._source_volume()
        if volume is not None and volume.GetImageData() is not None:
            dims = volume.GetImageData().GetDimensions()
            spacing = abs(float(volume.GetSpacing()[2])) or 1.0
            origin = float(volume.GetOrigin()[2])
            return origin, origin + max(0, dims[2] - 1) * spacing
        return 0.0, 1.0

    def current_slice_index(self):
        widget = self._slice_view()
        volume = self._source_volume()
        if widget is None or volume is None or volume.GetImageData() is None:
            return 0
        low, high = self._slice_bounds()
        spacing = abs(float(volume.GetSpacing()[2])) or 1.0
        index = int(round((float(widget.sliceLogic().GetSliceNode().GetSliceOffset()) - low) / spacing))
        return max(0, min(int(volume.GetImageData().GetDimensions()[2]) - 1, index))

    def set_slice_index(self, index):
        widget = self._slice_view()
        volume = self._source_volume()
        if widget is None or volume is None or volume.GetImageData() is None:
            return False
        if self._slice_lock_active:
            return False
        count = int(volume.GetImageData().GetDimensions()[2])
        index = max(0, min(count - 1, int(index)))
        low, _ = self._slice_bounds()
        spacing = abs(float(volume.GetSpacing()[2])) or 1.0
        widget.sliceLogic().GetSliceNode().SetSliceOffset(low + index * spacing)
        self._update_editor_metadata(touch_updated=False, current_slice=index)
        return True

    def step_slice(self, delta):
        if self._slice_lock_active:
            return False
        # Always step from the slice currently visible in the Red view.  The
        # metadata value can be stale after native scrolling or a module
        # reload, which otherwise makes Next/Previous jump to the wrong slice.
        return self.set_slice_index(self.current_slice_index() + int(delta))

    def editor_state(self):
        metadata, _ = self._metadata()
        editor = metadata.get("editor", {}) if isinstance(metadata, dict) else {}
        # While correction is active, preserve the locked target.  Before
        # Start Slice, report the actual Red-view position so the input and
        # persisted metadata stay aligned with what the user sees.
        guided = self._slice_active_index if self._slice_lock_active else self.current_slice_index()
        if guided is None:
            guided = editor.get("current_slice")
        if guided is None:
            guided = 0
        return {
            "current_slice": int(guided),
            "start_slice": editor.get("start_slice"),
            "end_slice": editor.get("end_slice"),
            "active": bool(self._slice_lock_active),
        }

    def _slice_modified(self, caller, event):
        if self._slice_lock_active and self._slice_lock_offset is not None:
            try:
                node = caller
                if abs(float(node.GetSliceOffset()) - self._slice_lock_offset) > 1e-6:
                    node.SetSliceOffset(self._slice_lock_offset)
            except Exception:
                pass

    def _enforce_slice_lock(self):
        if not self._slice_lock_active or self._slice_lock_offset is None:
            return
        try:
            widget = self._slice_view()
            if widget is None:
                return
            node = widget.sliceLogic().GetSliceNode()
            current = float(node.GetSliceOffset())
            if abs(current - self._slice_lock_offset) > 1e-6:
                node.SetSliceOffset(float(self._slice_lock_offset))
        except Exception:
            pass

    def _enter_single_red_layout(self):
        try:
            layout_manager = slicer.app.layoutManager()
            if self._previous_layout is None:
                previous = getattr(layout_manager, "layout")
                self._previous_layout = int(previous() if callable(previous) else previous)
            try:
                one_up_red = slicer.vtkMRMLLayout.OneUpRedSliceView
            except Exception:
                # Slicer 5.12.4 uses layout id 6 for one-up Red slice view.
                one_up_red = 6
            layout_manager.setLayout(one_up_red)
            layout_manager.sliceWidget("Red").setFocus()
            return True
        except Exception:
            return False

    def _restore_previous_layout(self):
        if self._previous_layout is None:
            return
        try:
            slicer.app.layoutManager().setLayout(int(self._previous_layout))
        except Exception:
            pass
        self._previous_layout = None

    def prepare_free_slice_view(self):
        """Ensure the pre-timing Red view is interactive and not locked."""
        if self._slice_lock_active:
            return False
        try:
            # A module reload can leave the previous wheel blocker attached
            # even though the correction is no longer active. Remove it so
            # normal Red-view scrolling works before Start Slice.
            for target in self._slice_filtered_objects or ([self._slice_view_filtered] if self._slice_view_filtered is not None else []):
                target.removeEventFilter(self._slice_view_filter)
        except Exception:
            pass
        self._slice_view_filtered = None
        self._slice_filtered_objects = []
        self._restore_previous_layout()
        try:
            widget = self._slice_view()
            if widget is not None:
                widget.setEnabled(True)
                widget.sliceView().setEnabled(True)
            return True
        except Exception:
            return False

    def _update_editor_metadata(self, touch_updated=True, **values):
        metadata, node = self._metadata()
        if node is None:
            return
        editor = metadata.setdefault("editor", {})
        editor.update(values)
        if touch_updated:
            metadata["updated_at"] = self._now_iso()
        node.SetAttribute("Gen3DMonitor.MetadataJson", json.dumps(metadata, separators=(",", ":")))

    def start_slice_correction(self, editor_widget=None):
        if self._slice_lock_active or not self.has_scene():
            return False
        widget = self._slice_view()
        if widget is None:
            return False
        metadata, _ = self._metadata()
        editor = metadata.get("editor", {}) if isinstance(metadata, dict) else {}
        # Start at the slice currently visible in Red.  Do not restore a
        # stale metadata index left by scrolling/reloading the module.
        index = self.current_slice_index()
        self.set_slice_index(index)
        self._enter_single_red_layout()
        widget = self._slice_view()
        if widget is None:
            self._restore_previous_layout()
            return False
        node = widget.sliceLogic().GetSliceNode()
        self._slice_lock_offset = float(node.GetSliceOffset())
        self._slice_lock_active = True
        self._slice_start_monotonic = time.monotonic()
        self._slice_active_index = index
        self._slice_observer_tag = node.AddObserver("ModifiedEvent", self._slice_modified)
        self._slice_interaction_observer_tag = node.AddObserver("EndInteractionEvent", self._slice_modified)
        segmentation = self._solidbody_segmentation()
        if segmentation is not None:
            self._segmentation_observer_tag = segmentation.AddObserver("ModifiedEvent", self._segmentation_modified)
        self._slice_lock_timer.start()
        try:
            slice_view = widget.sliceView()
            filter_targets = [slice_view]
            try:
                filter_targets.extend(slice_view.findChildren(qt.QWidget))
            except Exception:
                pass
            for target in filter_targets:
                target.installEventFilter(self._slice_view_filter)
            self._slice_filtered_objects = filter_targets
            # Keep the view enabled so zoom/pan remain available.  Wheel
            # events are filtered and the MRML watchdog prevents slice drift.
            slice_view.setEnabled(True)
            self._slice_view_disabled = None
            widget.setEnabled(True)
            self._slice_widget_disabled = None
            self._slice_view_filtered = slice_view
        except Exception:
            self._slice_view_filtered = None
            self._slice_view_disabled = None
            self._slice_widget_disabled = None
        if editor_widget is not None:
            self._set_editor_tools_enabled(editor_widget, True)
            editor_widget.setEnabled(True)
            self._lock_solidbody_selectors(editor_widget, True)
        # Slicer may have auto-selected Body when binding the editor.
        if self._editor_parameter_node is not None and segmentation is not None:
            selected = self._editor_parameter_node.GetSelectedSegmentID()
            if not selected or not self._editable_segment(segmentation.GetSegmentation().GetSegment(selected)):
                choices = self.editor_segment_choices()
                self._editor_parameter_node.SetSelectedSegmentID(choices[0][0] if choices else "")
        self._install_label_picker()
        self._update_editor_metadata(touch_updated=False, start_slice=index, current_slice=index)
        return True

    def end_slice_correction(self, editor_widget=None):
        self._remove_label_picker()
        if not self._slice_lock_active or self._slice_active_index is None:
            return False
        self._editor_touch_timer.stop()
        self._commit_editor_touch()
        elapsed = max(0.0, time.monotonic() - float(self._slice_start_monotonic or time.monotonic()))
        metadata, node = self._metadata()
        if node is not None:
            editor = metadata.setdefault("editor", {})
            slices = editor.setdefault("slices", {})
            key = str(self._slice_active_index)
            record = slices.setdefault(key, {"duration_seconds": 0.0, "visits": 0})
            record["duration_seconds"] = round(float(record.get("duration_seconds", 0.0)) + elapsed, 3)
            record["visits"] = int(record.get("visits", 0)) + 1
            editor["end_slice"] = self._slice_active_index
            editor["current_slice"] = self._slice_active_index
            node.SetAttribute("Gen3DMonitor.MetadataJson", json.dumps(metadata, separators=(",", ":")))
        widget = self._slice_view()
        if self._slice_widget_disabled is not None:
            try:
                self._slice_widget_disabled.setEnabled(True)
            except Exception:
                pass
            self._slice_widget_disabled = None
        if self._slice_view_disabled is not None:
            try:
                self._slice_view_disabled.setEnabled(True)
            except Exception:
                pass
            self._slice_view_disabled = None
        if self._slice_view_filtered is not None:
            try:
                for target in self._slice_filtered_objects or [self._slice_view_filtered]:
                    target.removeEventFilter(self._slice_view_filter)
            except Exception:
                pass
            self._slice_view_filtered = None
            self._slice_filtered_objects = []
        if widget is not None and self._slice_observer_tag is not None:
            try:
                widget.sliceLogic().GetSliceNode().RemoveObserver(self._slice_observer_tag)
                if self._slice_interaction_observer_tag is not None:
                    widget.sliceLogic().GetSliceNode().RemoveObserver(self._slice_interaction_observer_tag)
            except Exception:
                pass
        segmentation = self._solidbody_segmentation()
        if segmentation is not None and self._segmentation_observer_tag is not None:
            try:
                segmentation.RemoveObserver(self._segmentation_observer_tag)
            except Exception:
                pass
        self._slice_observer_tag = None
        self._slice_interaction_observer_tag = None
        self._segmentation_observer_tag = None
        self._slice_lock_timer.stop()
        self._restore_previous_layout()
        self._slice_lock_active = False
        self._slice_lock_offset = None
        self._slice_start_monotonic = None
        self._slice_active_index = None
        if editor_widget is not None:
            self._set_editor_tools_enabled(editor_widget, False)
            editor_widget.setEnabled(False)
        return True

    def focus_axial_view(self):
        """Put the primary Red slice view on axial and fit the loaded scene."""
        try:
            layout_manager = slicer.app.layoutManager()
            slice_widget = layout_manager.sliceWidget("Red")
            if slice_widget is None:
                return False
            slice_logic = slice_widget.sliceLogic()
            slice_node = slice_logic.GetSliceNode()
            slice_node.SetOrientationToAxial()
            slice_logic.FitSliceToAll()
            slice_widget.setFocus()
            return True
        except Exception:
            return False

    def _scene_data_nodes(self):
        nodes = []
        for class_name in (
            "vtkMRMLScalarVolumeNode",
            "vtkMRMLSegmentationNode",
            "vtkMRMLModelNode",
            "vtkMRMLMarkupsNode",
        ):
            collection = slicer.mrmlScene.GetNodesByClass(class_name)
            for index in range(collection.GetNumberOfItems()):
                node = collection.GetItemAsObject(index)
                if node is not None:
                    nodes.append(node)
        return nodes

    def _scene_name(self):
        url = str(slicer.mrmlScene.GetURL() or "")
        if url:
            stem = Path(url).stem
            while stem.lower().endswith("_monitoring_monitoring"):
                stem = stem[:-11]
            return stem
        data_nodes = self._scene_data_nodes()
        return str(data_nodes[0].GetName() or "") if data_nodes else ""

    def scene_info(self):
        scene = slicer.mrmlScene
        try:
            url = str(scene.GetURL() or "")
        except Exception:
            url = ""
        data_nodes = self._scene_data_nodes()
        name = self._scene_name() or "Untitled scene"
        slice_count = 0
        label_count = 0
        for node in data_nodes:
            try:
                image = node.GetImageData()
                if image is not None and node.IsA("vtkMRMLScalarVolumeNode"):
                    slice_count = max(slice_count, int(image.GetDimensions()[2]))
            except Exception:
                pass
        try:
            segmentations = scene.GetNodesByClass("vtkMRMLSegmentationNode")
            for index in range(segmentations.GetNumberOfItems()):
                node = segmentations.GetItemAsObject(index)
                if node is None or not str(node.GetName() or "").startswith("SolidBody"):
                    continue
                ids = vtk.vtkStringArray()
                node.GetSegmentation().GetSegmentIDs(ids)
                label_count += int(ids.GetNumberOfValues())
        except Exception:
            pass
        metadata, _ = self._metadata()
        started_value = metadata.get("started_at") or metadata.get("created_at")
        updated_value = metadata.get("updated_at")
        ended_value = metadata.get("ended_at") or (metadata.get("session") or {}).get("last_ended_at")
        created = self._relative_time(started_value) if started_value else "Not Started"
        updated = self._relative_time(updated_value) if updated_value else "No Updates"
        ended = self._relative_time(ended_value) if ended_value else "Not Completed"
        return "Name : %s\nStarted : %s\nEnded : %s\nLast Updated : %s\nSlices : %d\nLabels : %d" % (name, created, ended, updated, slice_count, label_count)

    @staticmethod
    def _relative_time(value):
        if not value:
            return "-NA-"
        try:
            timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            seconds = max(0, int((datetime.now(timezone.utc) - timestamp).total_seconds()))
            if seconds < 60:
                return "Just now"
            if seconds < 3600:
                count = max(1, seconds // 60)
                return "%d minute%s ago" % (count, "" if count == 1 else "s")
            if seconds < 86400:
                count = max(1, seconds // 3600)
                return "%d hour%s ago" % (count, "" if count == 1 else "s")
            if seconds < 604800:
                count = max(1, seconds // 86400)
                return "%d day%s ago" % (count, "" if count == 1 else "s")
            if seconds < 2592000:
                count = max(1, seconds // 604800)
                return "%d week%s ago" % (count, "" if count == 1 else "s")
            if seconds < 31536000:
                count = max(1, seconds // 2592000)
                return "%d month%s ago" % (count, "" if count == 1 else "s")
            count = max(1, seconds // 31536000)
            return "%d year%s ago" % (count, "" if count == 1 else "s")
        except Exception:
            return "-NA-"

    def save_scene(self, show_errors=True):
        try:
            metadata, node = self._metadata()
            if node is not None and metadata.get("created_at"):
                now = self._now_iso()
                node.SetAttribute("Gen3DMonitor.MetadataJson", json.dumps(metadata, separators=(",", ":")))
            filename = str(self._working_scene_path or "")
            if filename:
                filename = str(self._monitoring_scene_path(filename))
            if not filename:
                source = str(self._active_scene_path or slicer.mrmlScene.GetURL() or "")
                if source:
                    filename = str(self._monitoring_scene_path(source))
            if not filename:
                self.show_message("Save Scene", "The current scene has no file path. Import an HN_ scene first.", True)
                return
            if not slicer.util.saveScene(filename):
                raise RuntimeError("Slicer could not save the scene to %s" % filename)
            self._working_scene_path = filename
            self._cleanup_monitoring_duplicates(filename)
            try:
                slicer.mrmlScene.SetURL(filename)
            except Exception:
                pass
            return True
        except Exception as error:
            if show_errors:
                self.show_message("Save Scene", "Could not save the current scene: %s" % error, True)
            return False

    def autosave_scene(self):
        """Save the working MRB silently during periodic monitoring sync."""
        return bool(self.save_scene(show_errors=False))

    @staticmethod
    def _cleanup_monitoring_duplicates(canonical_filename):
        """Remove only stale files with repeated ``_monitoring`` suffixes.

        The original HN scene and the single canonical ``*_monitoring.mrb``
        file are deliberately preserved.  Older builds could create names
        such as ``HN_001_monitoring_monitoring.mrb``; those are safe to
        remove because they are unambiguous generated duplicates.
        """
        try:
            canonical = Path(str(canonical_filename))
            if canonical.suffix.lower() != ".mrb":
                return
            stem = canonical.stem
            marker = "_monitoring"
            if not stem.lower().endswith(marker):
                return
            base = stem[:-len(marker)]
            if not base:
                return
            canonical_resolved = canonical.resolve()
            for candidate in canonical.parent.glob(base + "_monitoring*.mrb"):
                try:
                    if candidate.resolve() == canonical_resolved:
                        continue
                    suffix_part = candidate.stem[len(base):].lower()
                    if suffix_part.count(marker) >= 2:
                        candidate.unlink()
                except Exception:
                    # Cleanup is best effort and must never make saving fail.
                    pass
        except Exception:
            pass

    @staticmethod
    def _monitoring_scene_path(source):
        """Return one stable ``*_monitoring.mrb`` path for a scene."""
        source_path = Path(str(source))
        stem = source_path.stem
        suffix = "_monitoring"
        while stem.lower().endswith(suffix):
            stem = stem[:-len(suffix)]
        return source_path.with_name(stem + suffix + ".mrb")

    def import_scene(self):
        try:
            selected = qt.QFileDialog.getOpenFileName(
                slicer.util.mainWindow(),
                "Import Slicer Scene",
                "",
                "Slicer scene (*.mrb)",
            )
            path = selected[0] if isinstance(selected, (tuple, list)) else selected
            if not path:
                return
            if not str(path).lower().endswith(".mrb"):
                self.show_message("Import Scene", "Please select a Slicer scene file (.mrb).", True)
                return
            if not Path(str(path)).stem.startswith("HN_"):
                self.show_message("Import Scene", "Only scene files with the HN_ prefix are allowed.", True)
                return
            progress = qt.QDialog(slicer.util.mainWindow())
            progress.setWindowTitle("Gen3DMonitor")
            progress.setModal(True)
            progress.setMinimumWidth(340)
            progress.setStyleSheet("QDialog { background: #FFFFFF; } QLabel#ImportTitle { color: #16324F; font-size: 16px; font-weight: 600; } QLabel#ImportStatus { color: #64748B; font-size: 12px; }")
            progress_layout = qt.QVBoxLayout(progress)
            progress_layout.setContentsMargins(18, 16, 18, 16)
            progress_layout.setSpacing(7)
            import_brand = qt.QHBoxLayout()
            import_logo = qt.QLabel(progress)
            import_logo.setPixmap(self.monitor_icon.pixmap(42, 42))
            import_brand.addWidget(import_logo, 0)
            import_title = qt.QLabel("Gen3DMonitor", progress)
            import_title.setObjectName("ImportTitle")
            import_brand.addWidget(import_title, 1)
            progress_layout.addLayout(import_brand)
            progress_label = qt.QLabel("Loading scene…", progress)
            progress_label.setObjectName("ImportStatus")
            progress_label.setWordWrap(True)
            progress_layout.addWidget(progress_label)
            progress.show()
            slicer.app.processEvents()
            try:
                if not slicer.util.loadScene(str(path)):
                    self.show_message("Import Scene", "The selected scene could not be loaded.", True)
                else:
                    self._active_scene_path = str(path)
                    # Immediately create/use the separate monitoring copy.
                    # The selected source scene remains untouched; all later
                    # saves operate on this canonical monitoring path.
                    self._working_scene_path = str(self._monitoring_scene_path(self._active_scene_path))
                    progress_label.text = "Creating monitoring scene copy…"
                    if not self.save_scene(show_errors=True):
                        raise RuntimeError("The monitoring scene copy could not be saved.")
                    try:
                        slicer.mrmlScene.SetURL(self._working_scene_path)
                    except Exception:
                        pass
            finally:
                progress.close()
                progress.deleteLater()
                slicer.app.processEvents()
        except Exception as error:
            self.show_message("Import Scene", "Could not open the scene importer: %s" % error, True)

    def close_scene(self):
        try:
            # Finalize an active correction visit before clearing the MRML
            # scene so its duration is not lost on Remove Scene or logout.
            if self._slice_lock_active:
                self.end_slice_correction(None)
            if self._slice_view_filtered is not None:
                for target in self._slice_filtered_objects or [self._slice_view_filtered]:
                    target.removeEventFilter(self._slice_view_filter)
                self._slice_view_filtered = None
                self._slice_filtered_objects = []
            if self._slice_view_disabled is not None:
                self._slice_view_disabled.setEnabled(True)
                self._slice_view_disabled = None
            if self._slice_widget_disabled is not None:
                self._slice_widget_disabled.setEnabled(True)
                self._slice_widget_disabled = None
            widget = self._slice_view()
            if widget is not None and self._slice_observer_tag is not None:
                widget.sliceLogic().GetSliceNode().RemoveObserver(self._slice_observer_tag)
                if self._slice_interaction_observer_tag is not None:
                    widget.sliceLogic().GetSliceNode().RemoveObserver(self._slice_interaction_observer_tag)
            segmentation = self._solidbody_segmentation()
            if segmentation is not None and self._segmentation_observer_tag is not None:
                segmentation.RemoveObserver(self._segmentation_observer_tag)
            self._slice_observer_tag = None
            self._slice_interaction_observer_tag = None
            self._segmentation_observer_tag = None
            self._slice_lock_timer.stop()
            self._slice_lock_active = False
            self._slice_lock_offset = None
            self._slice_start_monotonic = None
            self._slice_active_index = None
            self._restore_previous_layout()
            self._editor_parameter_node = None
            slicer.mrmlScene.Clear(0)
            try:
                slicer.mrmlScene.SetURL("")
            except Exception:
                pass
            self._active_scene_path = ""
            self._working_scene_path = ""
        except Exception as error:
            self.show_message("Remove Scene", "Could not close the current scene: %s" % error, True)

    def poll(self):
        try:
            callback, success, value = self.results.get_nowait()
        except queue.Empty:
            return
        self.pending = False
        try:
            callback(success, value if not success or not isinstance(value, str) else self._decode(value))
        except Exception as error:
            if hasattr(self, "loading"):
                self.loadingText.text = "Gen3D Monitor error: %s" % error

    @staticmethod
    def _decode(value):
        try:
            return json.loads(value)
        except Exception:
            return value
