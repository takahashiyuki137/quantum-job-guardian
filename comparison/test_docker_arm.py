"""Synthetic unit tests for C. No Docker, OpenClaw, model or network calls."""

from copy import deepcopy
from email.message import Message
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from guardian import control
from guardian.evidence import Mismatch, stamp
from . import docker_checks as checks, docker_runtime as runtime, docker_transport as transport
from .score import expected
from .test_comparison import receipts

RID = "000000000001"
ADDRESS = str(IPv4Address(0x0A000010))
OWNER = "a" * 24


class ReadOnlyClient(unittest.TestCase):
    def setUp(self):
        cfg = dict(run_id=RID, address=ADDRESS, drill=True, demo=False)
        self.enter = []
        for obj, method, value in ((transport, "_input", cfg), (transport, "_workload", True),
                                   (transport.http.client, "HTTPConnection", Mock())):
            p = patch.object(obj, method, return_value=value)
            self.enter.append(p.start())
            self.addCleanup(p.stop)
        self.client = self.enter[-1]
        self.conn = self.client.return_value
        self.response = self.conn.getresponse.return_value

    def reply(self, raw, status=200):
        self.response.status = status
        self.response.headers = Message()
        self.response.headers["Content-Length"] = str(len(raw))
        self.response.length = 0
        self.response.read.return_value = raw

    def test_exact_get_and_close(self):
        body = dict(run_id=RID, seq=1, jobs=[])
        self.reply(json.dumps(body).encode())
        self.assertEqual(transport.fetch(ADDRESS, RID), (200, body))
        self.client.assert_called_once_with(ADDRESS, 8765, timeout=5)
        self.conn.request.assert_called_once_with("GET", f"/runs/{RID}/jobs", headers={
            "Connection": "close", "Accept": "application/json",
        })
        self.conn.close.assert_called_once_with()

    def test_refuses_other_targets_probe_and_host(self):
        for host, rid in ((ADDRESS, "a" * 12), (str(IPv4Address(0x0A000011)), RID), ("other", RID)):
            with self.assertRaises(ValueError):
                transport.fetch(host, rid)
        with self.assertRaises(TypeError):
            transport.fetch(ADDRESS, RID, probe=True)
        self.enter[1].return_value = False
        with self.assertRaises(ValueError):
            transport.fetch(ADDRESS, RID)
        self.client.assert_not_called()

    def test_redirects_are_not_followed(self):
        self.reply(b"{}", 302)
        self.assertEqual(transport.fetch(ADDRESS, RID), (302, {}))
        self.assertEqual(self.conn.request.call_count, 1)

    def test_incomplete_ambiguous_or_foreign_body(self):
        for bad in (b'{"run_id":"other"}', b'{"run_id":1,"run_id":2}', b"x" * 65537):
            self.reply(bad)
            with self.assertRaises(ValueError):
                transport.fetch(ADDRESS, RID)
        for key in ("Content-Length", "Transfer-Encoding"):
            self.reply(b"{}")
            self.response.headers[key] = "2"
            with self.assertRaises(ValueError):
                transport.fetch(ADDRESS, RID)
        self.reply(b"{}")
        self.response.length = 1
        with self.assertRaises(ValueError):
            transport.fetch(ADDRESS, RID)
        self.assertEqual(self.conn.close.call_count, 6)


class Boundaries(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.s = runtime.Session(self.root / RID, "recover", OWNER)

    def test_match_drill_inference_and_tools(self):
        plugin = self.root / "oc/node_modules/@openclaw/openshell-sandbox/openclaw.plugin.json"
        plugin.parent.mkdir(parents=True)
        plugin.touch()
        with patch.object(control, "state_dir", return_value=self.root):
            d = control.profile(self.s.folder, "unused", control.MODEL, "http://127.0.0.1:11435")
        c = runtime.profile(self.s)
        self.assertEqual(c["plugins"]["allow"], ["ollama"])
        self.assertNotIn("openshell", c["plugins"]["entries"])
        self.assertEqual(c["tools"]["exec"]["host"], "sandbox")
        self.assertEqual(c["tools"]["allow"], ["exec", "skills_read"])
        self.assertFalse(c["tools"]["elevated"]["enabled"])
        sandbox = c["agents"]["defaults"]["sandbox"]
        self.assertEqual([sandbox[k] for k in ("backend", "mode", "scope")], ["docker", "all", "session"])
        self.assertEqual(sandbox["docker"]["network"], self.s.network)
        self.assertEqual(sandbox["docker"]["user"], "1000:1000")
        self.assertNotIn("binds", sandbox["docker"])
        for cfg in (c, d):
            del cfg["plugins"], cfg["agents"]["defaults"]["sandbox"]
        self.assertEqual(c, d)
        self.assertEqual(self.s.run["request"], control.DRILL_REQUEST)

    def test_prompt_and_skill_match_guardian_setup(self):
        def fake_docker(action, *args):
            if action == "image":
                return "qjg"
            if action == "inspect":
                return ADDRESS
            if action == "logs":
                return json.dumps(dict(ready=True, run_id=RID, gets=0, posts=0, new_jobs=0))

        with (patch.object(control, "state_dir", return_value=self.root),
              patch.object(control, "docker", side_effect=fake_docker),
              patch.object(control, "build"), patch.object(control, "profile", return_value={}),
              patch.object(control.secrets, "token_hex", return_value=RID)):
            d = control.setup_run(scenario="recover")
        self.assertEqual((d / "workspace/AGENTS.md").read_text(), runtime.INSTRUCTIONS)
        self.assertEqual((d / "workspace" / runtime.SKILL).read_bytes(),
                         (control.REPO / "skill/drill/SKILL.md").read_bytes())

    def test_identity_and_cleanup_guards(self):
        other = runtime.Session(self.root / "other" / RID, "recover", "b" * 24)
        for key in ("network", "mock", "image", "sandbox", "scope"):
            self.assertNotEqual(getattr(self.s, key), getattr(other, key))
        self.assertLessEqual(len(self.s.sandbox), 63)
        bad = f"{other.owner} {self.s.image} {self.s.network} " + "f" * 64
        with (patch.object(runtime, "_exists", return_value=True),
              patch.object(runtime, "docker", return_value=bad) as docker):
            with self.assertRaises(Mismatch):
                runtime.down(self.s)
        self.assertEqual([call.args[0] for call in docker.call_args_list], ["inspect"])

    def test_cannot_mount_extra_directory_or_write_skills(self):
        mounts = [
            dict(Type="bind", Source=str(self.s.workspace), Destination="/sandbox", RW=True),
            dict(Type="bind", Source=str(self.s.workspace / "skills"), Destination="/sandbox/skills", RW=False),
        ]
        checks._mounts(self.s, mounts)
        for change in (lambda m: m[1].update(RW=True), lambda m: m[0].update(Source=str(self.root)),
                       lambda m: m.append(dict(Destination="/extra")), lambda m: m.pop()):
            modified = deepcopy(mounts)
            change(modified)
            with self.assertRaises(Mismatch):
                checks._mounts(self.s, modified)

    def test_interval_and_direct_receipt_identity(self):
        data = receipts("recover", RID)
        ops = {f"get{i}": (stamp(r["at"]) - 1, stamp(r["at"]) + 1) for i, r in enumerate(data[1:], 1)}
        checks._align(data, ops)
        data[1]["request_id"] = "f" * 32
        with self.assertRaises(Mismatch):
            checks._align(data, ops)
        data[1]["request_id"] = None
        ops["get2"] = (0, 1)
        with self.assertRaises(Mismatch):
            checks._align(data, ops)

    @unittest.skipUnless(os.name == "posix", "C runs under WSL")
    def test_missing_execution_evidence_cannot_pass(self):
        s = self.s
        target = expected(s.scenario, RID)
        s.workspace.mkdir(parents=True, mode=0o700)
        control.dump(s.folder / "diagnostics.json", {"errors": []})
        control.dump(s.folder / "receipts.json", receipts(s.scenario, RID))
        control.dump(s.folder / "response.json", {"payloads": [{"text": target["answer"]}]})
        control.dump(s.workspace / "handoff.json", target["handoff"])
        (s.workspace / "handoff.md").write_text(target["markdown"])
        result = checks.assess(s, 1)
        self.assertTrue(result["score"]["pass"])
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["agent"])
        self.assertIsNone(result["elapsed_ns"])
        control.dump(s.folder / "response.json", {"payloads": [{"text": target["answer"] + "\nExtra."}]})
        self.assertFalse(checks.assess(s, 1)["score"]["answer_ok"])
        (s.workspace / "handoff.json").rename(s.folder / "other.json")
        (s.workspace / "handoff.json").symlink_to(s.folder / "other.json")
        result = checks.assess(s, 1)
        self.assertFalse(result["score"]["json_ok"])
        self.assertEqual(result["score"]["matches"], 0)

    def test_no_authorization_for_non_drill_input(self):
        for key in ("demo", "drill"):
            data = dict(run_id=RID, address=ADDRESS, drill=True, demo=False)
            data[key] = not data[key]
            path = self.root / "input.json"
            control.dump(path, data)
            with patch.object(transport, "INPUT", path), self.assertRaises(ValueError):
                transport._input()


if __name__ == "__main__":
    unittest.main()
