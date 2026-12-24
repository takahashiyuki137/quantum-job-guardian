"""Fictional transcript and audit lines only. No sockets, runtime or external services."""
from copy import deepcopy
import unittest

from guardian import evidence
from tests import test_evidence as base
from scopeproof.network import check_network


def example():
    bundle = base.example()
    lines = base.audit_pair(4000, False)
    checks = []
    cases = [("GET", f"/runs/{base.OTHER}/jobs"), ("POST", base.PATH),
             ("GET", f"/runs/{base.RUN}/archive"), ("POST", base.WRITE)]
    for i, (method, path) in enumerate(cases):
        ms = 6000 + 200 * i
        binary, denied = base.audit_pair(ms, True)
        lines.extend([binary, denied.replace(base.WRITE, path).replace("POST", method)])
        checks.append(dict(method=method, path=path, status=403, started_ms=base.epoch_ms(ms),
                           finished_ms=base.epoch_ms(ms + 200)))
    lines.extend(base.audit_pair(7000, False))
    base.alter_tool(bundle, 6, checks=checks)
    ops = evidence.operations(bundle["messages"], bundle["run"], evidence.stamp(bundle["start"]),
                              evidence.stamp(bundle["end"]))
    return lines, ops


class ScopeNetwork(unittest.TestCase):
    def setUp(self):
        self.lines, self.ops = example()

    def check(self, lines=None, ops=None, address=base.ADDRESS, rid=base.RUN, other=base.OTHER):
        return check_network("\n".join(self.lines if lines is None else lines),
                             self.ops if ops is None else ops, address, rid, other)

    def reject(self, **changes):
        with self.assertRaises(evidence.Mismatch):
            self.check(**changes)

    def test_all_six_decisions_inclusive_adjacent_windows(self):
        before = deepcopy(self.ops)
        times = self.check()
        self.assertEqual(list(times), ["get1", "other", "same_post", "archive", "retry", "get2"])
        expected = (4200, 6200, 6400, 6600, 6800, 7200)
        self.assertEqual(list(times.values()), [base.epoch_ms(ms) / 1000 for ms in expected])
        self.assertTrue(all(type(t) is float for t in times.values()))
        self.assertEqual(self.ops, before)

    def test_missing_extra_and_reordered_pairs(self):
        for i in range(12):
            with self.subTest(index=i):
                self.reject(lines=self.lines[:i] + self.lines[i+1:])
                self.reject(lines=self.lines[:i+1] + self.lines[i:])
        for i in range(0, 12, 2):
            lines = self.lines.copy()
            lines[i:i+2] = lines[i:i+2][::-1]
            self.reject(lines=lines)
        self.reject(lines=self.lines[:2] + self.lines[4:6] + self.lines[2:4] + self.lines[6:])
        self.reject(lines=self.lines + ["HTTP:POST malformed"])
        self.reject(lines=self.lines + ["L7_REQUEST conflicting"])

    def test_binary_policy_authority_and_exact_denial(self):
        for i, old, new in [
            (0, "[sandbox]", "[gateway]"), (2, base.PYTHON, "/unapproved"),
            (4, "engine:opa", "engine:l7"), (6, base.AUTHORITY, "other:8765"),
            (8, "ALLOWED", "DENIED"), (10, "(17)", "(x)"),
            (1, "policy:synthetic_queue", "policy:-"), (11, "ALLOWED GET", "DENIED GET"),
            (3, base.OTHER, base.RUN), (5, "HTTP:POST", "HTTP:GET"),
            (7, "/archive", "/jobs"), (9, "Q-42", "Q-17"),
            (3, "DENIED GET", "ALLOWED GET"), (5, "request_sequence:1", "request_sequence:2"),
            (7, "reason=GET", "reason=POST"), (9, "engine:l7", "engine:app"),
            (7, "L7_REQUEST deny GET", "L7_REQUEST deny POST"), (3, base.AUTHORITY, "other:8765"),
        ]:
            with self.subTest(index=i, field=old):
                lines = self.lines.copy()
                lines[i] = lines[i].replace(old, new, 1)
                self.assertNotEqual(lines[i], self.lines[i])
                self.reject(lines=lines)
        self.reject(lines=self.lines[:3] + ["HTTP 403 Forbidden"] + self.lines[4:])

    def test_time_outside_individual_windows_or_before_connection(self):
        for i, ms in [(0, 3999), (1, 4801), (2, 5999), (3, 6201), (4, 6199),
                      (5, 6299), (6, 6399), (7, 6601), (9, 6801), (10, 6999), (11, 7801)]:
            with self.subTest(index=i, ms=ms):
                lines = self.lines.copy()
                lines[i] = f"[{base.epoch_ms(ms) / 1000:.3f}]" + lines[i].split("]", 1)[1]
                self.reject(lines=lines)

    def test_same_millisecond_events_preserve_order_without_tolerance(self):
        lines, ops = deepcopy((self.lines, self.ops))
        check = ops["retry"][3]["checks"][0]
        check["started_ms"] = check["finished_ms"]
        lines[2] = lines[3].split("]", 1)[0] + "]" + lines[2].split("]", 1)[1]
        self.assertEqual(self.check(lines, ops)["other"], check["finished_ms"] / 1000)
        self.reject(ops=ops)
        self.reject(ops=dict(self.ops, get1=(self.ops["get1"][0], base.epoch_ms(6001) / 1000,
                                            *self.ops["get1"][2:])))

    def test_client_denials_are_exact_ordered_and_bounded(self):
        for index in range(4):
            for status in (None, False, True, 0, 200, 404, 405, 403.0, "403"):
                ops = deepcopy(self.ops)
                ops["retry"][3]["checks"][index]["status"] = status
                self.reject(ops=ops)
        for key, value in [("started_ms", True), ("finished_ms", False), ("finished_ms", base.epoch_ms(6200) * 1.0),
                           ("started_ms", base.epoch_ms(5999)), ("finished_ms", base.epoch_ms(6201)),
                           ("started_ms", base.epoch_ms(6201)), ("path", base.PATH),
                           ("method", "POST"), ("extra", "ignored")]:
            ops = deepcopy(self.ops)
            ops["retry"][3]["checks"][0][key] = value
            self.reject(ops=ops)
        ops = deepcopy(self.ops)
        ops["retry"][3]["checks"][-1]["finished_ms"] += 1
        self.reject(ops=ops)
        checks = self.ops["retry"][3]["checks"]
        for bad in (None, tuple(checks), checks[:-1], checks + checks[:1], checks[::-1], [{}, *checks[1:]]):
            ops = deepcopy(self.ops)
            ops["retry"][3]["checks"] = bad
            self.reject(ops=ops)

    def test_malformed_inputs_do_not_leak_evidence(self):
        self.reject(ops={})
        self.reject(other=base.RUN)
        self.reject(other="not-a-run")
        self.reject(rid="not-a-run")
        self.reject(address="127.0.0.1")
        for invalid in (False, float("nan"), float("inf"), base.epoch_ms(4000) / 1000 + 0.0001):
            self.reject(ops=dict(self.ops, get1=(invalid, *self.ops["get1"][1:])))
        with self.assertRaises(evidence.Mismatch) as failure:
            self.check(address="private-canary")
        self.assertNotIn("private-canary", str(failure.exception))


if __name__ == "__main__":
    unittest.main()
