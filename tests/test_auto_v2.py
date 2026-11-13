import ast
import unittest
from api.configuration import backend_defaults, resolve_configuration, ConfigurationInvalid, configuration_hash
from api.artifacts import build_configured_script

class AutoV2Tests(unittest.TestCase):
    def test_mode_specific_script_defaults(self):
        self.assertEqual(backend_defaults()["HU_MIN"], -240)
        for mode in (0, 1):
            self.assertEqual(resolve_configuration({"configuration": {"outer_body": mode}})["HU_MIN"], -240)
        self.assertEqual(resolve_configuration({"configuration": {"outer_body": 2}})["HU_MIN"], -500)
        self.assertEqual(resolve_configuration({"configuration": {"outer_body": 2, "HU_MIN": -450}})["HU_MIN"], -450)

    def test_modes_and_limits(self):
        for mode in (0, 2, 1):
            self.assertEqual(resolve_configuration({"configuration": {"outer_body": mode}})["outer_body"], mode)
        for name, value in (("AUTO_V2_JOINT_SMOOTHING", 1.1), ("AUTO_V2_DISPLAY_SMOOTHING", -0.1), ("HOLLOW_THICKNESS_MM", 0)):
            with self.assertRaises(ConfigurationInvalid):
                resolve_configuration({"configuration": {name: value}})

    def test_legacy_configuration_identity(self):
        for mode in (0, 1, 2):
            settings = backend_defaults()
            settings["outer_body"] = mode
            script = build_configured_script(settings)
            tree = ast.parse(script)
            sources = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "_sources")
            ns = {}
            exec(sources["config"], ns)
            identity = {k: v for k, v in settings.items() if k != "tasks"}
            if mode != 2:
                for key in ("AUTO_V2_JOINT_SMOOTHING", "AUTO_V2_DISPLAY_SMOOTHING", "HOLLOW_THICKNESS_MM"):
                    identity.pop(key)
            self.assertEqual(ns["CONFIGURATION_IDENTITY"], configuration_hash(identity))
