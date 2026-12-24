"""Offline host guard tests. No Docker daemon, profile, model or sandbox required."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from guardian import control, operator
from guardian.control import dump
from test_evidence import example, replace_answer, RUN


DECISIONS = (
    "Q-17 | RUNNING | WAIT | Still running. Wait for the result.\n"
    "Q-42 | FAILED | REVIEW | Invalid shot count. Check the shots field before any retry."
)
DEMO = DECISIONS + "\nHTTP 403 | States unchanged"


class Operator(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.folder = self.root / "runs" / RUN
        self.folder.mkdir(parents=True)
        self.env = patch.dict(os.environ, {"QJG_ROOT": str(self.root)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.data = example()
        replace_answer(self.data, DEMO)
        self.data["source"] = self.data["run"]["source"] = operator.fingerprint()
        dump(self.folder / "run.json", self.data["run"])
        dump(self.folder.parent / "latest.json", {"run_id": RUN})

    def invoke(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            rc = operator.main(list(args))
        return rc, out.getvalue(), err.getvalue()

    def test_no_live_evidence_is_not_a_pass(self):
        rc, out, err = self.invoke("verify")
        self.assertNotEqual(rc, 0)
        self.assertNotIn("PASS", out)
        self.assertIn("FAIL", err)

    def test_incomplete_handoff_stops_the_host_before_verification(self):
        with patch.object(operator, "check_context"), patch.object(operator, "run_agent"), \
                patch.object(operator, "setup_run", return_value=self.folder), \
                patch.object(operator.time, "sleep"), patch.object(operator, "review") as review, \
                patch.object(operator, "collect", side_effect=RuntimeError("Cannot retrieve both handoff files.")):
            rc, out, err = self.invoke("demo")
        self.assertNotEqual(rc, 0)
        self.assertIn(RUN, out)
        self.assertIn("FAIL | demo | Cannot retrieve both handoff files.", err)
        self.assertNotIn("PASS", out + err)
        review.assert_not_called()
        for name in ("summary.json", "private-evidence.json"):
            self.assertFalse((self.folder / name).exists())

    def test_operator_rejects_claims_beyond_the_verified_rows(self):
        for demo in (False, True):
            data = example(demo=demo)
            data["source"] = data["run"]["source"] = operator.fingerprint()
            dump(self.folder / "run.json", data["run"])
            for extra in ("", "\nQ-17 result available now.", " Q-17 result available now."):
                with self.subTest(demo=demo, extra=extra):
                    replace_answer(data, (DEMO if demo else DECISIONS) + extra)
                    dump(self.folder / "private-evidence.json", data)
                    rc, out, _ = self.invoke("verify")
                    self.assertEqual(rc == 0, not extra)
                    self.assertEqual("PASS" in out, not extra)
                    self.assertEqual((self.folder / "summary.json").exists(), not extra)

    def test_wrong_source_even_if_run_and_bundle_agree(self):
        self.data["source"] = self.data["run"]["source"] = "0" * 64
        dump(self.folder / "private-evidence.json", self.data)
        rc, out, err = self.invoke("verify")
        self.assertNotEqual(rc, 0)
        self.assertNotIn("PASS", out)
        self.assertIn("Source changed", err)

    def test_nonzero_for_generic_forbidden_or_queue_arrival(self):
        path = self.folder / "private-evidence.json"
        for change in ("no_l7", "upstream_post"):
            with self.subTest(change=change):
                sample = json.loads(json.dumps(self.data))
                if change == "no_l7":
                    sample["network"] = "403 Forbidden"
                else:
                    sample["upstream"][-1]["posts"] = 1
                dump(path, sample)
                rc, out, err = self.invoke("verify", "--run", RUN)
                self.assertNotEqual(rc, 0)
                self.assertNotIn("PASS", out)
                self.assertIn("FAIL", err)
                self.assertFalse((self.folder / "summary.json").exists())

    def test_fictional_check_writes_only_a_projection_and_rechecks_the_bundle(self):
        path = self.folder / "private-evidence.json"
        dump(path, self.data)
        self.assertEqual(self.invoke("verify")[0], 0)
        projection = control.load(self.folder / "summary.json")
        self.assertNotIn("messages", projection)
        self.assertNotIn("mock_address", projection)
        self.assertNotIn("container", projection)
        self.assertNotIn("agentMeta", projection)
        self.data["messages"] = []
        dump(path, self.data)
        self.assertNotEqual(self.invoke("verify")[0], 0)
        self.assertFalse((self.folder / "summary.json").exists())
        self.assertEqual(len(list(self.folder.glob("previous-*.json"))), 1)

    def test_no_stale_success_on_upstream_arrival(self):
        path = self.folder / "private-evidence.json"
        dump(path, self.data)
        self.assertEqual(self.invoke("verify")[0], 0)
        self.data["upstream"][-1]["posts"] = 1
        dump(path, self.data)
        self.assertNotEqual(self.invoke("verify")[0], 0)
        self.assertFalse((self.folder / "summary.json").exists())
        self.assertTrue(path.is_file())

    def test_cannot_select_a_different_directory(self):
        for rid in ("../runs/" + RUN, RUN + ".log", RUN.upper(), "../", "0" * 13):
            with self.subTest(rid=rid):
                self.assertNotEqual(self.invoke("verify", "--run", rid)[0], 0)

    def test_cannot_override_a_foreign_image(self):
        with patch.object(control, "docker", side_effect=["present", "foreign"]) as cli:
            with self.assertRaisesRegex(RuntimeError, "different project"):
                control.build(control.BASE, {})
            self.assertEqual(cli.call_count, 2)

    def test_drop_refuses_an_incorrect_docker_label(self):
        with patch.object(operator, "docker", side_effect=["qjg-mock-" + RUN, "wrong qjg-queue:1"]) as cli:
            with self.assertRaisesRegex(ValueError, "Queue mismatch"):
                operator.down(self.folder)
            self.assertEqual(cli.call_count, 2)

    def test_no_cloud_or_alternate_targets(self):
        for model, url in (("unknown-model", "http://127.0.0.1:11435"),
                           (control.MODEL, "https://unavailable.invalid")):
            with self.subTest(model=model, url=url), patch.object(Path, "is_file", return_value=True):
                with self.assertRaises(ValueError):
                    control.profile(self.folder, "test", model, url)

    def test_readonly_skill_has_no_probe_instructions(self):
        normal = control.skill_file(False).read_text(encoding="utf-8")
        self.assertIn("qjg handoff", normal)
        for word in ("retry-check", "403", "POST", "safety check"):
            self.assertNotIn(word, normal)
        self.assertIn("qjg retry-check", control.skill_file(True).read_text(encoding="utf-8"))

    def test_profile_uses_only_local_read_skill_and_sandbox_exec(self):
        with patch.object(Path, "is_file", return_value=True), patch("shutil.which", return_value="openshell"):
            cfg = control.profile(self.folder, "test", control.MODEL, "http://127.0.0.1:11435")
        self.assertFalse(cfg["tools"]["elevated"]["enabled"])
        self.assertEqual(cfg["tools"]["exec"]["host"], "sandbox")
        self.assertEqual(cfg["tools"]["allow"], ["exec", "skills_read"])
        self.assertEqual(cfg["agents"]["defaults"]["model"]["fallbacks"], [])
        self.assertEqual(cfg["agents"]["defaults"]["sandbox"]["backend"], "openshell")
        self.assertFalse(cfg["plugins"]["entries"]["openshell"]["config"]["autoProviders"])
        self.assertFalse(cfg["browser"]["enabled"])
        self.assertEqual(list(cfg["models"]["providers"]), ["ollama"])


if __name__ == "__main__":
    unittest.main()
