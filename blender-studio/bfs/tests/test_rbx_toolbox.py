"""The RBX Toolbox policy: every operator of the real probe is classified, the run gate refuses what it must, and the
network scan finds the calls it is meant to find. No Blender here; the headless run is checked by hand and recorded in
projects\\_checks\\rbx\\runs."""
import _env  # noqa: F401
import json
import tempfile
import unittest
from pathlib import Path

from bfs import rbx_toolbox as rt

FIXTURE = Path(__file__).parent / "fixtures" / "rbx_probe_v003.json"


def probe():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class PolicyCoverage(unittest.TestCase):
    def test_every_operator_of_the_real_probe_is_classified(self):
        result = rt.validate_probe(probe())
        self.assertEqual(result["unclassified"], [], "classify these in POLICY before any run")
        self.assertEqual(sum(result["counts"].values()), probe()["operator_count"])

    def test_probe_saw_the_add_on_it_was_built_for(self):
        data = probe()
        self.assertEqual(data["addon_version"], [7, 12, 0])
        self.assertTrue(data["blender"].startswith("5.2"))
        self.assertGreaterEqual(data["operator_count"], 50)

    def test_network_at_load_is_recorded_not_hidden(self):
        # The probe found the add-on's own load-time connects (GitHub). They must stay visible in the record.
        attempts = probe()["network_attempts"]
        self.assertTrue(any("140.82.121" in a["address"] for a in attempts))

    def test_every_verdict_is_a_known_one(self):
        for idname, (verdict, reason) in rt.POLICY.items():
            self.assertIn(verdict, rt.VERDICTS, idname)
            self.assertTrue(reason.strip(), idname)

    def test_an_allowed_operator_has_no_network_in_its_module_when_the_add_on_is_present(self):
        addon = rt.ADDON_DEFAULT_PARENT / rt.ADDON_NAME
        if not (addon / "__init__.py").is_file():
            self.skipTest("RBX_Toolbox is not installed here")
        result = rt.validate_probe(probe(), addon)
        self.assertEqual(result["allow_with_network"], [])


class RunGate(unittest.TestCase):
    def test_a_never_operator_is_refused(self):
        ok, reason = rt.check_run("object.button_wear", {})
        self.assertFalse(ok)
        self.assertIn("NEVER", reason)

    def test_upload_and_sign_in_are_refused(self):
        for idname in ("rbx.upload", "rbx.upload_animation", "rbx.oauth2login", "wm.install_update", "rbx.aifill_generate"):
            ok, _ = rt.check_run(idname, {}, allow_review=True)
            self.assertFalse(ok, idname)

    def test_a_gui_operator_is_refused(self):
        ok, reason = rt.check_run("object.rbx_terms_of_use", {})
        self.assertFalse(ok)
        self.assertIn("GUI_ONLY", reason)

    def test_an_unknown_operator_is_refused_by_default(self):
        ok, reason = rt.check_run("object.some_new_button", {})
        self.assertFalse(ok)
        self.assertIn("not classified", reason)

    def test_review_needs_the_flag(self):
        ok, reason = rt.check_run("object.button_cmr", {})
        self.assertFalse(ok)
        self.assertIn("REVIEW", reason)
        ok, _ = rt.check_run("object.button_cmr", {}, allow_review=True)
        self.assertTrue(ok)

    def test_allowed_template_actions_pass(self):
        for action in ("chain_1", "chain_2", "fur_sample"):
            ok, _ = rt.check_run("object.rbx_ugc_template", {"action": action})
            self.assertTrue(ok, action)

    def test_a_template_action_that_needs_a_selection_is_refused(self):
        ok, reason = rt.check_run("object.rbx_ugc_template", {"action": "apply_fur"})
        self.assertFalse(ok)
        self.assertIn("not allowed", reason)

    def test_an_unknown_argument_is_refused(self):
        ok, reason = rt.check_run("object.rbx_ugc_template", {"action": "chain_1", "path": "x"})
        self.assertFalse(ok)
        self.assertIn("'path'", reason)


class NetworkScan(unittest.TestCase):
    def test_requests_and_browser_calls_are_found(self):
        text = "import webbrowser\nr = requests.get(url)\nwebbrowser.open_new('https://x')\n"
        info = rt.scan_module(text)
        self.assertEqual(info["network_hits"], 3)  # the import, requests.get and webbrowser.open_new
        self.assertIn("webbrowser", info["network_terms"])

    def test_plain_code_is_clean(self):
        info = rt.scan_module("import bpy\nobj = bpy.data.objects.new('a', None)\n")
        self.assertEqual(info["network_hits"], 0)

    def test_a_dialog_is_found(self):
        self.assertEqual(rt.scan_module("bpy.ops.export_scene.fbx('INVOKE_DEFAULT')")["dialog_hits"], 1)

    def test_a_planted_network_call_in_an_allowed_module_fails_the_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            addon = Path(tmp) / "RBX_Toolbox"
            (addon / "functions").mkdir(parents=True)
            (addon / "__init__.py").write_text("", encoding="utf-8")
            (addon / "functions" / "ugc_templates.py").write_text("r = requests.get('https://example.invalid')\n", encoding="utf-8")
            result = rt.validate_probe(probe(), addon)
            self.assertEqual(len(result["allow_with_network"]), 1)
            self.assertEqual(result["allow_with_network"][0]["file"], "functions/ugc_templates.py")

    def test_vendored_client_code_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            addon = Path(tmp) / "RBX_Toolbox"
            (addon / "oauth" / "dependencies_private").mkdir(parents=True)
            (addon / "__init__.py").write_text("", encoding="utf-8")
            (addon / "oauth" / "dependencies_private" / "client.py").write_text("requests.get(x)\n", encoding="utf-8")
            self.assertEqual(rt.scan_addon(addon), {})


if __name__ == "__main__":
    unittest.main()
