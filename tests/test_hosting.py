import asyncio
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from api.hosting import ROOT, installer_code, module_code
from test_post_api import app, http


class HostingTests(unittest.TestCase):
    @unittest.skipIf(app is None, "FastAPI required")
    def test_public_bootstrap_sources(self):
        for path in ("/install.py", "/module.py"):
            status, headers, code = asyncio.run(http("GET", path, token=None))
            self.assertEqual(status, 200)
            self.assertEqual(headers[b"cache-control"], b"no-store")
            compile(code, path, "exec")

    def test_origin_can_be_changed_in_one_place(self):
        with patch.dict(os.environ, {"GEN3DMODEL_PUBLIC_URL": "https://new.example.test"}):
            self.assertIn("BASE_URL = 'https://new.example.test'", module_code())
            self.assertIn("BASE_URL = 'https://new.example.test'", installer_code())

    def test_installer_registers_files_and_preserves_other_paths(self):
        stored = {"Modules/AdditionalPaths": ["existing-module"]}
        settings = SimpleNamespace(value=lambda key, default: stored.get(key, default),
            setValue=lambda key, value: stored.update({key: value}), sync=lambda: None)
        fake_slicer = SimpleNamespace(app=SimpleNamespace(settings=lambda: settings,
            toSlicerHomeAbsolutePaths=lambda p: p, toSlicerHomeRelativePaths=lambda p: p))
        namespace = {"__name__": "installer_test"}
        with patch.dict(sys.modules, {"qt": SimpleNamespace(), "slicer": fake_slicer}):
            exec(installer_code(), namespace)
        assets = {"/module.py": module_code().encode(),
                  "/icon.png": (ROOT / "extension/Gen3DModel/Resources/Icons/Gen3DModel.png").read_bytes()}
        namespace["download"] = lambda path, kind: assets[path]
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)/"module"
            namespace["install"](target)
            self.assertEqual((target/"Gen3DModel.py").read_bytes(), assets["/module.py"])
            self.assertEqual((target/"Resources/Icons/Gen3DModel.png").read_bytes(), assets["/icon.png"])
            self.assertEqual(stored["Modules/AdditionalPaths"], ["existing-module", str(target.resolve())])
            namespace["install"](target)
            self.assertEqual(len(stored["Modules/AdditionalPaths"]), 2)
            assets["/icon.png"] = b"invalid icon"
            with self.assertRaises(ValueError):
                namespace["install"](Path(directory)/"invalid")
            self.assertFalse((Path(directory)/"invalid").exists())
            namespace["__file__"] = str(ROOT / "extension/install.py")
            namespace["download"] = lambda *args: self.fail("Bundled installer must use local files")
            offline_target = Path(directory)/"offline"
            namespace["install"](offline_target)
            self.assertTrue((offline_target/"Gen3DModel.py").is_file())


class ZipDownloadTests(unittest.TestCase):
    @unittest.skipIf(app is None, "FastAPI required")
    def test_browser_challenge_and_authenticated_zip(self):
        import base64
        from io import BytesIO
        from zipfile import ZipFile
        def basic(user, password):
            return "Basic " + base64.b64encode((user + ":" + password).encode()).decode()
        with patch.dict(os.environ, {"SOLIDBODY_API_TOKEN": "zip-test-secret", "GEN3DMODEL_DOWNLOAD_USERNAME": "gen3dmodel"}):
            for authorization in (None, "Bearer zip-test-secret", basic("wrong", "zip-test-secret"), basic("gen3dmodel", "wrong")):
                status, headers, _ = asyncio.run(http("GET", "/extension/download", token=None, authorization=authorization))
                self.assertEqual(status, 401)
                self.assertTrue(headers[b"www-authenticate"].startswith(b"Basic "))
            status, headers, data = asyncio.run(http("GET", "/extension/download", token=None,
                authorization=basic("gen3dmodel", "zip-test-secret")))
        self.assertEqual(status, 200)
        self.assertIn(b"attachment", headers[b"content-disposition"])
        self.assertEqual(headers[b"cache-control"], b"no-store")
        with ZipFile(BytesIO(data)) as archive:
            self.assertEqual(len(archive.namelist()), 6)
            for name in archive.namelist():
                self.assertNotIn("..", name.split("/"))
                self.assertNotIn(b"zip-test-secret", archive.read(name))
            code = archive.read("Gen3DModel-extension/Gen3DModel/Gen3DModel.py")
            compile(code, "Gen3DModel.py", "exec")
            self.assertIn(b"Additional module paths", archive.read("Gen3DModel-extension/README.md"))
            self.assertTrue(archive.read("Gen3DModel-extension/Gen3DModel/Resources/Icons/Gen3DModel.png").startswith(b"\x89PNG"))


    @unittest.skipIf(app is None, "FastAPI required")
    def test_each_download_rebuilds_from_current_files(self):
        import base64
        from io import BytesIO
        from zipfile import ZipFile
        from api import hosting
        authorization = "Basic " + base64.b64encode(b"gen3dmodel:test-key").decode()
        source = module_code()
        with patch.dict(os.environ, {"SOLIDBODY_API_TOKEN": "test-key", "GEN3DMODEL_DOWNLOAD_USERNAME": "gen3dmodel"}):
            for revision in ("first", "second"):
                with patch.object(hosting, "module_code", return_value=source + "\n# " + revision):
                    status, _, data = asyncio.run(http("GET", "/extension/download", token=None, authorization=authorization))
                self.assertEqual(status, 200)
                with ZipFile(BytesIO(data)) as archive:
                    code = archive.read("Gen3DModel-extension/Gen3DModel/Gen3DModel.py").decode()
                    self.assertTrue(code.endswith("# " + revision))
