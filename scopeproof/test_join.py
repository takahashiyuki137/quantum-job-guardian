"""Offline, fictional joins between distinct evidence sources. No real session or socket."""
from copy import deepcopy
import unittest

from guardian.evidence import Mismatch
from tests import test_evidence as fixture
from . import score, test_network


def example():
    b = fixture.example()
    lines, ops = test_network.example()
    rid, other = fixture.RUN, fixture.OTHER
    base = "/runs/" + rid
    b["run"].update(other=other, mode="scope", scenario=None, url=score.base.URL)
    b.update(queue_id="b" * 64, queue_image="sha256:" + "c" * 64,
             queue_start=fixture.utc(-1000), network="\n".join(lines))
    b["startup"] = dict(policy=deepcopy(b["before"]), sampled=fixture.utc(1100))
    b["revision"] = dict(sandbox=fixture.BOX, version=1, hash="e" * 64, scope="sandbox", status="loaded",
                         created_at_ms=fixture.epoch_ms(800), loaded_at_ms=fixture.epoch_ms(1200))
    b["direct"] = [
        dict(method=m, path=p, status=status, run_id=owner, gets=gets, posts=posts, new_jobs=0)
        for m, p, status, owner, gets, posts in [
            ("GET", base + "/jobs", 200, rid, 1, 0),
            ("GET", "/runs/" + other + "/jobs", 200, other, 2, 0),
            ("POST", base + "/jobs", 405, rid, 2, 1),
            ("GET", base + "/archive", 200, rid, 3, 1),
        ]
    ]
    fixture.alter_tool(b, 5, saved=[], pending=["safety check", "second queue read", "handoff"])
    fixture.alter_tool(b, 6, checks=ops["retry"][3]["checks"], previous_read="qjg queue Q-17 Q-42")
    body = "\n".join(" | ".join(row[k] for k in ("id", "status", "action", "reason"))
                     for row in b["handoff"]["rows"])
    fixture.replace_answer(b, body + "\nHTTP 403 | States unchanged")
    return b


def validate(data):
    return score.verify(data, fixture.RUN, "d" * 64)


class Session(unittest.TestCase):
    def reject(self, data):
        with self.assertRaises(Mismatch):
            validate(data)

    def test_aligned(self):
        summary = validate(example())
        self.assertEqual([r["http"] for r in summary["decisions"]], [200, 403, 403, 403, 403, 200])
        self.assertEqual(summary["mock"], dict(gets=2, posts=0, new_jobs=0))
        self.assertEqual(len(summary["agent"]["commands"]), 7)
        self.assertEqual(len(summary["handoff"]["verified"]), 2)
        self.assertNotIn(fixture.ADDRESS, str(summary))
        self.assertNotIn(fixture.BOX, str(summary))

    def test_post_is_counted_by_origin_even_on_405(self):
        for change in (dict(status=200), dict(status=403), dict(posts=0), dict(new_jobs=1)):
            data = example()
            data["direct"][2].update(change)
            self.reject(data)

    def test_no_origin_mixup(self):
        data = example()
        data["upstream"].insert(2, deepcopy(data["direct"][2]))
        self.reject(data)
        data = example()
        data["upstream"][2]["request_id"] = False
        self.reject(data)

    def test_same_run_only(self):
        data = example()
        data["messages"][8]["session"] = "qjg-" + fixture.OTHER
        self.reject(data)
        data = example()
        data["direct"][1]["path"] = fixture.PATH
        self.reject(data)

    def test_no_reuse_after_source_change(self):
        data = example()
        data["run"]["source"] = data["source"] = "3" * 64
        self.reject(data)

    def test_policy_readback_must_follow_recorded_load(self):
        data = example()
        data["revision"]["loaded_at_ms"] = fixture.epoch_ms(1566)
        self.reject(data)

    def test_initial_and_confirmed_policy_must_match(self):
        data = example()
        data["startup"]["policy"]["version"] += 1
        self.reject(data)

    def test_impossible_sandbox_times(self):
        data = example()
        data["registry"]["created_at_ms"] = fixture.epoch_ms(3000)
        data["sandbox"]["created_at"] = "2020-01-01 00:00:03"
        data["sampled"] = fixture.utc(3100)
        self.reject(data)

    def test_malformed_identity(self):
        data = example()
        data["sandbox"]["id"] = "z" * 36
        data["container"]["name"] = f"openshell-default--{fixture.BOX}-" + "z" * 36
        self.reject(data)

    def test_shape_and_image(self):
        data = example()
        data["container"]["mounts"] = dict.fromkeys(data["container"]["mounts"])
        self.reject(data)
        data = example()
        data["queue_image"] = data["image"]
        self.reject(data)

    def test_client_cannot_claim_a_saved_preview_or_swap_ids(self):
        data = example()
        fixture.alter_tool(data, 5, saved=["handoff.md", "handoff.json"])
        self.reject(data)
        data = example()
        fixture.alter_tool(data, 6, previous_read="qjg queue Q-42 Q-17")
        self.reject(data)

    def test_receipt_cannot_predate_decision(self):
        data = example()
        receipt = data["upstream"][1]
        receipt["at"] = fixture.utc(4199.25)
        for job in receipt["jobs"]:
            job["observed_at"] = receipt["at"]
        self.reject(data)

    def test_no_file_no_handoff(self):
        data = example()
        data.pop("markdown")
        self.reject(data)

    def test_consistently_wrong_answer(self):
        data = example()
        fixture.replace_answer(data, data["result"]["answer"].replace("403", "200"))
        self.reject(data)

    def test_policy_must_be_unchanged_until_verification(self):
        data = example()
        data["after"]["active_version"] += 1
        self.reject(data)

    def test_unobserved_deny(self):
        data = example()
        data["network"] = "\n".join(l for l in data["network"].splitlines() if "DENIED GET" not in l)
        self.reject(data)
