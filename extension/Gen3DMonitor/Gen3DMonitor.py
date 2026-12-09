"""Minimal API-owned clinical monitoring shell for 3D Slicer."""
import json
import queue
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPRedirectHandler

import qt
import slicer
from slicer.ScriptedLoadableModule import ScriptedLoadableModule, ScriptedLoadableModuleWidget

BASE_URL = "https://scripts-iitmed.vercel.app"
NAME = "Gen3DMonitor"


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


class Gen3DMonitorWidget(ScriptedLoadableModuleWidget):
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
        self.pending = False
        self.monitor_icon = qt.QIcon(str(Path(__file__).resolve().parent / "Resources/Icons/Gen3DMonitor.png"))
        self.loading = qt.QLabel("Loading Gen3D Monitor…")
        self.layout.addWidget(self.loading)
        self.content = qt.QWidget()
        self.contentLayout = qt.QVBoxLayout(self.content)
        self.contentLayout.setContentsMargins(0, 0, 0, 0)
        self.layout.addWidget(self.content, 1)
        # PythonQt's QTimer wrapper in Slicer accepts the no-argument form.
        self.timer = qt.QTimer()
        self.timer.setInterval(100)
        self.timer.connect("timeout()", self.poll)
        self.timer.start()
        qt.QTimer.singleShot(0, self.load_ui)

    def request(self, path, payload, callback):
        if self.pending:
            return
        self.pending = True
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        def work():
            try:
                request = Request(BASE_URL + path, data=data, headers=headers)
                with build_opener(NoRedirect()).open(request, timeout=15) as response:
                    raw = response.read(4 * 1024 * 1024 + 1)
                    if len(raw) > 4 * 1024 * 1024:
                        raise ValueError("Monitor API response is too large")
                    value = raw.decode("utf-8")
                self.results.put((callback, True, value))
            except Exception as error:
                self.results.put((callback, False, error))
        threading.Thread(target=work, daemon=True).start()

    def load_ui(self):
        self.loading.text = "Loading Gen3D Monitor…"
        self.loading.show()
        self.request("/monitor/ui", None, self.install_ui)

    def reload_monitor_ui(self):
        # Reload both the installed extension Python file and the API-owned UI.
        # Defer until the current Qt callback returns so Slicer can safely
        # tear down this widget before constructing the fresh module instance.
        qt.QTimer.singleShot(0, self._reload_module)

    def _reload_module(self):
        try:
            slicer.util.reloadScriptedModule("Gen3DMonitor")
            slicer.util.selectModule("Gen3DMonitor")
        except Exception as error:
            self.loading.text = "Could not reload Gen3DMonitor: %s" % error
            self.loading.show()

    def install_ui(self, success, value):
        if not success:
            self.loading.text = "Unable to load Gen3D Monitor UI: %s" % value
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

    def verify_monitor_token(self, token, callback):
        self.request("/monitor/auth/verify", {"access_token": token}, callback)

    def check_monitor_status(self, callback):
        self.request("/version", None, lambda success, value: callback(success, value))

    def has_scene(self):
        return self._scene_name().startswith("HN_")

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
            metadata["started_at"] = now
        metadata["updated_at"] = now
        metadata.setdefault("schema_version", "1.0")
        metadata.setdefault("patient_id", self._scene_name())
        metadata.setdefault("session", {})
        metadata["session"]["started_at"] = metadata.get("started_at")
        metadata["session"]["last_updated_at"] = now
        if node is None:
            node = self._metadata_node(True)
        node.SetAttribute("Gen3DMonitor.MetadataJson", json.dumps(metadata, separators=(",", ":")))
        return True

    def patient_session_started(self):
        metadata, _ = self._metadata()
        return bool(metadata.get("created_at") or metadata.get("started_at"))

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
            return Path(url).stem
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
                if node.IsA("vtkMRMLSegmentationNode") and str(node.GetName() or "").startswith("SolidBody"):
                    label_count += int(node.GetSegmentation().GetNumberOfSegments())
            except Exception:
                pass
        metadata, _ = self._metadata()
        created = metadata.get("created_at", "")
        updated = metadata.get("updated_at", "")
        return "Name : %s\nCreated : %s\nUpdated : %s\nSlices : %d\nLabels : %d" % (name, created, updated, slice_count, label_count)

    def save_scene(self):
        try:
            metadata, node = self._metadata()
            if node is not None and metadata.get("created_at"):
                now = self._now_iso()
                metadata["updated_at"] = now
                metadata.setdefault("session", {})["last_updated_at"] = now
                node.SetAttribute("Gen3DMonitor.MetadataJson", json.dumps(metadata, separators=(",", ":")))
            slicer.util.saveScene()
        except Exception as error:
            slicer.util.errorDisplay("Could not save the current scene: %s" % error)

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
                slicer.util.errorDisplay("Please select a Slicer scene file (.mrb).")
                return
            if not Path(str(path)).stem.startswith("HN_"):
                slicer.util.errorDisplay("Only scene files with the HN_ prefix are allowed.")
                return
            progress = qt.QProgressDialog("Loading scene…", "", 0, 0, slicer.util.mainWindow())
            progress.setWindowTitle("Gen3DMonitor")
            progress.setWindowModality(qt.Qt.ApplicationModal)
            progress.setCancelButton(None)
            progress.show()
            slicer.app.processEvents()
            try:
                if not slicer.util.loadScene(str(path)):
                    slicer.util.errorDisplay("The selected scene could not be loaded.")
            finally:
                progress.close()
                progress.deleteLater()
                slicer.app.processEvents()
        except Exception as error:
            slicer.util.errorDisplay("Could not open the scene importer: %s" % error)

    def close_scene(self):
        try:
            slicer.mrmlScene.Clear(0)
        except Exception as error:
            slicer.util.errorDisplay("Could not close the current scene: %s" % error)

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
                self.loading.text = "Gen3D Monitor error: %s" % error

    @staticmethod
    def _decode(value):
        try:
            return json.loads(value)
        except Exception:
            return value
