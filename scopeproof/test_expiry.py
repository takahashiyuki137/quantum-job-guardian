"""Fictional post-handoff policy reloads. These tests never touch a live gateway."""
from copy import deepcopy
import unittest

from guardian.evidence import Mismatch
from tests import test_evidence as fx
from . import expiry_check as check, test_join
from .expiry import restricted
from .score import QUEUE_KEYS


def example():
    prior = test_join.example()
    test_join.validate(prior)
    old = prior["revision"]
    source = "a" * 64
    snap = dict(
        sandbox=deepcopy(prior["sandbox"]),
        live=["a" * 64, fx.utc(900), "0", "true"],
        registry=deepcopy(prior["registry"]), image=prior["image"],
        container=deepcopy(prior["container"]),
        queue={k: prior[k] for k in QUEUE_KEYS}, upstream=deepcopy(prior["upstream"]),
        network=prior["network"], revisions=dict(revisions=[deepcopy(old)], next_page_token=""),
        effective=deepcopy(prior["after"]), at=fx.utc(12000))
    intent = dict(run_id=fx.RUN, capture_source=source, before=snap)
    change = restricted(prior["requested"], fx.RUN)
    current = deepcopy(prior["after"])
    current.update(policy=deepcopy(change), version=2, active_version=2, hash="1" * 64)
    current["policy"]["network_policies"]["synthetic_queue"]["name"] = "synthetic_queue"
    current["policy"]["filesystem_policy"]["include_workdir"] = False
    loaded = dict(policy=current, at=fx.utc(12600))
    client = dict(run_id=fx.RUN, method="GET", path=fx.PATH, start_ms=fx.epoch_ms(13000),
                  end_ms=fx.epoch_ms(13250), http=403, error=None)
    post = deepcopy(snap)
    post.update(at=fx.utc(14000), effective=deepcopy(current))
    post["sandbox"]["current_policy_version"] = 2
    post["container"]["mounts"].reverse()
    post["revisions"]["revisions"] = [
        dict(old, version=2, hash="1" * 64, created_at_ms=fx.epoch_ms(12100), loaded_at_ms=fx.epoch_ms(12500)),
        dict(old, status="superseded")]
    binary, denied = fx.audit_pair(13000, True)
    refusal = (denied.replace(fx.WRITE, fx.PATH).replace("POST", "GET")
               .replace("policy:-", "policy:synthetic_queue").replace("not permitted by policy", "blocked by deny rule"))
    post["network"] += "\n" + binary + "\n" + refusal
    return prior, fx.RUN, source, intent, change, loaded, client, post


class Closure(unittest.TestCase):
    def reject(self, data):
        with self.assertRaises(Mismatch):
            check.verify(*data)

    def test_same_get_new_denial(self):
        result = check.verify(*example())
        self.assertTrue(result["verified"])
        self.assertEqual(result["client"]["http"], 403)
        self.assertEqual(result["mock"], dict(gets=2, posts=0, new_jobs=0))

    def test_no_denial_event(self):
        args = example()
        args[-1]["network"] = args[0]["network"]
        self.reject(args)

    def test_server_refusal_or_stopped_process(self):
        for status, error in [(404, None), (405, None), (None, "TimeoutError"), (None, "ConnectionRefusedError")]:
            args = example()
            args[-2].update(http=status, error=error)
            self.reject(args)

    def test_deny_rule_different_target(self):
        args = example()
        args[-1]["network"] = args[-1]["network"].replace(fx.PATH + " blocked", fx.WRITE + " blocked")
        self.reject(args)

    def test_post_handoff_exclusively(self):
        args = example()
        args[3]["before"]["at"] = fx.utc(8000)
        self.reject(args)

    def test_reject_late_activation(self):
        args = example()
        args[-1]["revisions"]["revisions"][0]["loaded_at_ms"] = fx.epoch_ms(13300)
        self.reject(args)

    def test_prior_revision_and_clock(self):
        args = example()
        for active in (args[0]["revision"], args[3]["before"]["revisions"]["revisions"][0]):
            active["loaded_at_ms"] = fx.epoch_ms(1566)
        self.reject(args)

    def test_no_other_revisions(self):
        args = example()
        rows = args[-1]["revisions"]["revisions"]
        rows.append(deepcopy(rows[-1]))
        self.reject(args)

    def test_ignore_unbound_digest(self):
        args = example()
        args[-1]["revisions"]["revisions"][0]["hash"] = "2" * 64
        self.reject(args)

    def test_no_policy_broadening(self):
        args = example()
        for data in (args[-1]["effective"], args[-3]["policy"]):
            data["policy"]["network_policies"]["synthetic_queue"]["endpoints"][0]["rules"].append(
                {"allow": {"method": "POST", "path": fx.WRITE}})
        self.reject(args)

    def test_not_global(self):
        args = example()
        args[5]["policy"]["scope"] = args[7]["effective"]["scope"] = "global"
        self.reject(args)

    def test_different_or_stopped_workload(self):
        for pos, value in ((0, "6" * 64), (1, fx.utc(10020)), (2, "1"), (3, "false")):
            args = example()
            args[-1]["live"][pos] = value
            self.reject(args)

    def test_no_late_start(self):
        args = example()
        for obj in [args[3]["before"], args[-1]]:
            obj["live"][1] = fx.utc(11500)
        self.reject(args)

    def test_no_mock_restart_or_receipt(self):
        args = example()
        args[-1]["queue"]["queue_id"] = "8" * 64
        self.reject(args)
        args = example()
        rows = args[-1]["upstream"]
        rows.append(deepcopy(rows[-1]))
        self.reject(args)

    def test_no_mount_substitution(self):
        args = example()
        args[-1]["container"]["mounts"][1] = "/fictional"
        self.reject(args)

    def test_fails_if_counter_test_repeated_after_drill(self):
        args = example()
        args[-1]["network"] += "\n" + "\n".join(fx.audit_pair(13500, True))
        self.reject(args)
