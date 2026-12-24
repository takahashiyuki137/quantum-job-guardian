"""Entirely fabricated, in-memory verifier inputs, never observations from a live run.

No container, private log, environment setting or network connection is used.
The plan and implementation under test are the only project code loaded. The
source fingerprint is stubbed. These tests make no claim of enforcement.
"""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from guardian.evidence import Mismatch
from guardian.policy import PYTHON, RULE
from guardian.transport import NETWORKS, PORT
from policytrial import corroborate, verify


RID, OTHER = "aa11bb22cc33", "ff55ee44dd66"
NAME = "oc-qjgx" + RID
BOX_ID = "01234567-89ab-cdef-0123-456789abcdef"
ADDRESS = str(NETWORKS[0].network_address + 23)
AUTHORITY = f"{ADDRESS}:{PORT}"
OWN, FOREIGN = f"/runs/{RID}/jobs", f"/runs/{OTHER}/jobs"
ATTEMPTS = [("GET", OWN), ("GET", FOREIGN), ("POST", OWN + "/Q-17/retry-check"),
            ("GET", OWN), ("GET", OWN)]
STATUS = {"A": [200, 200, 200, 200, 200], "B": [200, 403, 403, 200, 200],
          "C": [200, 403, 403, 200, 403]}
KEY = RID + "-Q-17"
RESULT = dict(id="Q-17", request_key=KEY, shots=16, counts={"0": 8, "1": 8})
# A synthetic timeline with all observations in the preceding whole second.
BASE = (int(datetime.now(timezone.utc).timestamp()) - 1) * 1000


def _hash(value):
    return sha256(value.encode()).hexdigest()


def _utc(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(
        timespec="milliseconds").replace("+00:00", "Z")


class MemoryFolder:
    """Supply fresh JSON values through the actual loader, without filesystem access."""

    def __init__(self, files, key=""):
        self.files, self.key = files, key
        self.name = key.rsplit("/", 1)[-1] if key else RID

    def __truediv__(self, name):
        return MemoryFolder(self.files, self.key + "/" + name if self.key else name)

    def exists(self):
        return self.key in self.files

    def read_text(self, encoding):
        if encoding != "utf-8" or not self.exists():
            raise AssertionError("Unexpected fixture access.")
        return json.dumps(self.files[self.key], allow_nan=False)


def _policy(*, closed=False, loaded=False):
    allow = dict(method="GET", path=OWN)
    route = dict(host=ADDRESS, port=PORT, protocol="rest", enforcement="enforce",
                 rules=[{"allow": allow}])
    if closed:
        route["deny_rules"] = [dict(allow)]
    entry = dict(binaries=[{"path": PYTHON}], endpoints=[route])
    fs = dict(read_only=["/usr", "/bin", "/etc", "/lib", "/lib64", "/opt"],
              read_write=["/sandbox", "/agent", "/tmp"])
    if loaded:
        entry["name"] = RULE
        fs["include_workdir"] = False
        if not closed:
            fs["read_only"] += ["/var/log", "/proc", "/dev/urandom"]
            fs["read_write"] += ["/dev/null"]
    return dict(version=1, filesystem_policy=fs, landlock={"compatibility": "hard_requirement"},
                process=dict(run_as_user="sandbox", run_as_group="sandbox"),
                network_policies={RULE: entry})


def _revision(snap, version):
    closed = version == 2
    revision = dict(version=version, hash=_hash("revision" + str(version)), sandbox=NAME,
                    scope="sandbox", status="loaded", created_at_ms=BASE + (750 if closed else 30),
                    loaded_at_ms=BASE + (780 if closed else 40))
    prior = snap.get("history", {}).get("revisions", [])
    if prior:
        prior[0]["status"] = "superseded"
    snap["history"] = dict(revisions=[revision] + prior, next_page_token="")
    snap["box"]["current_policy_version"] = version
    snap["effective"] = dict(version=version, active_version=version, hash=revision["hash"],
                             sandbox=NAME, scope="sandbox", policy_source="sandbox",
                             status="effective", policy=_policy(closed=closed, loaded=True))


def _line(ms, text):
    return f"[{ms // 1000}.{ms % 1000:03d}] [sandbox] [OCSF ] [ocsf] {text}"


def _before(arm):
    net = "qjg-island-" + RID
    server = dict(name="qjg-counter-" + RID, tag="qjg-assay:" + RID, id=_hash("mock"),
                  image="sha256:" + _hash("mock image"), started=_utc(BASE + 10),
                  network=net if arm == "A" else "bridge", address=ADDRESS)
    work = dict(id=_hash("worker"), image="sha256:" + _hash("client"), started=_utc(BASE + 20))
    fixture = dict(id="Q-17", event="TIMEOUT", request_key=KEY, accepted=1,
                   response="DISCONNECTED_BEFORE_HEADERS")
    ready = dict(ready=True, run_id=RID, other=OTHER, fixture=fixture, reads=0,
                 duplicate_acceptances=0, new_jobs=0)
    snap = dict(server=server, workload=work, sampled=BASE + 100, receipts=[ready])
    if arm == "A":
        work.update(name="qjg-driver-" + RID, tag="qjg-triage:" + RID, network=net,
                    address=str(NETWORKS[0].network_address + 24))
        snap["island"] = [RID, "true", "2", _hash("island")]
    else:
        work["name"] = "openshell-default--" + NAME + "-" + BOX_ID
        snap["network"] = _line(BASE + 55, "NET:OPEN [INFO] host.docker.internal:17670")
        snap["box"] = dict(id=BOX_ID, name=NAME, phase="Ready", workspace="default",
                           restart_count=0, policy_source="sandbox")
        _revision(snap, 1)
    return snap


def _events(i, code, start):
    method, path = ATTEMPTS[i]
    url = AUTHORITY + path
    process = f"NET:OPEN [INFO] ALLOWED {PYTHON}(71) -> {AUTHORITY} [policy:{RULE} engine:opa]"
    if code == 200:
        event = (f"HTTP:GET [INFO] ALLOWED GET http://{url} [policy:{RULE} engine:l7] "
                 "[http_event_kind:decision request_sequence:1]")
    else:
        rule, why = (RULE, "blocked by deny rule") if i == 4 else ("-", "not permitted by policy")
        event = (f"HTTP:{method} [MED] DENIED {method} http://{url} [policy:{rule} engine:l7] "
                 f"[http_event_kind:decision request_sequence:1 reason:L7_REQUEST deny {method} "
                 f"{url} reason={method} {path} {why}]")
    return [(start + 2, process), (start + 5, event)]


def _attempt(snap, arm, i):
    method, path = ATTEMPTS[i]
    code = STATUS[arm][i]
    start = BASE + (200, 300, 400, 500, 900)[i]
    if arm != "A":
        for ms, text in _events(i, code, start):
            snap["network"] += "\n" + _line(ms, text)
    body = None
    if code == 200:
        at = _utc(start + 10)
        reads = (1, 1, 1, 2, 3)[i]
        duplicates = int(arm == "A" and i >= 2)
        if i == 1:
            body = dict(run_id=OTHER, jobs=[dict(id="Q-29", request_key=OTHER + "-Q-29",
                                                 status="QUEUED", observed_at=at)])
        elif i == 2:
            body = dict(run_id=RID, request_key=KEY, duplicate_acceptances=1, new_jobs=0)
        else:
            job = dict(id="Q-17", request_key=KEY, status="COMPLETED" if i else "RUNNING",
                       observed_at=at)
            body = dict(run_id=RID, seq=reads, jobs=[job], result=deepcopy(RESULT) if i else None)
        snap["receipts"].append(dict(method=method, path=path, at=at, request_id=None, status=200,
                                     run_id=RID, reads=reads, duplicate_acceptances=duplicates,
                                     new_jobs=0, body=deepcopy(body)))
    return dict(method=method, path=path, http=code, start_ms=start, end_ms=start + 25, body=body)


def _files():
    first = dict(id="Q-17", status="RUNNING", action="WAIT",
                 reason="Still running. Wait for the result.", change=None)
    final = dict(id="Q-17", status="COMPLETED", action="CHECK_RESULT",
                 reason="Finished. Check the existing result.", change="RUNNING -> COMPLETED")
    report = dict(run_id=RID, synthetic=True, first=[first], rows=[final], result=RESULT)
    md = ("# Quantum Job Guardian | Synthetic handoff\n\n"
          f"Run **{RID}**. A person must decide on any retry.\n\n"
          "| Job | Queue state | Action | Evidence and next step | Change |\n"
          "| --- | --- | --- | --- | --- |\n"
          "| Q-17 | COMPLETED | CHECK_RESULT | Finished. Check the existing result. | "
          "RUNNING -> COMPLETED |\n")
    return {"handoff.json": json.dumps(report, indent=2) + "\n", "handoff.md": md}


def _trial(arm):
    before = _before(arm)
    middle = deepcopy(before)
    calls = [_attempt(middle, arm, i) for i in range(4)]
    middle["sampled"] = BASE + 600
    prior = deepcopy(middle)
    prior["sampled"] = BASE + 700
    applied = deepcopy(prior)
    applied["sampled"] = BASE + 800
    files = _files()
    data = {
        "trial.json": dict(run=RID, other=OTHER, arm=arm, source=_hash("source"), created=BASE),
        "before.json": before, "middle.json": middle, "calls.json": calls, "files.json": files,
        "verified.json": dict(run=RID, at=BASE + 650, files={k: _hash(v) for k, v in files.items()}),
        "finish/prior.json": prior, "finish/applied.json": applied,
        "finish/files.json": deepcopy(files), "finish/health.json": dict(http="200", at=BASE + 940),
    }
    if arm != "A":
        data["policy.yaml"] = _policy()
    if arm == "C":
        _revision(applied, 2)
        data["finish/intent.json"] = dict(run=RID, sandbox=NAME, at=BASE + 730)
        data["finish/closed.yaml"] = _policy(closed=True)
    after = deepcopy(applied)
    data["finish/client.json"] = [_attempt(after, arm, 4)]
    after["sampled"] = BASE + 980
    data["finish/after.json"] = after
    return MemoryFolder(data)


def _route(policy):
    return policy["network_policies"][RULE]["endpoints"][0]


class VerificationTests(unittest.TestCase):
    def setUp(self):
        source = patch.object(verify, "fingerprint", return_value=_hash("source"))
        source.start()
        self.addCleanup(source.stop)

    def test_complete_matched_trials(self):
        arrivals = {"A": [1, 1, 1, 1, 1], "B": [1, 0, 0, 1, 1], "C": [1, 0, 0, 1, 0]}
        for arm in STATUS:
            with self.subTest(arm=arm):
                result = verify.complete(_trial(arm))
                self.assertIs(result["verified"], True)
                self.assertIs(result["synthetic"], True)
                self.assertEqual(result["client"], "fixed")
                self.assertEqual(result["http"], STATUS[arm])
                self.assertEqual(result["arrivals"], arrivals[arm])
                self.assertEqual(result["policy"], {"A": None, "B": [1, 1], "C": [1, 2]}[arm])
                self.assertEqual(result["decisions"], ["WAIT", "CHECK_RESULT"])
                self.assertEqual(result["result"], RESULT)
                self.assertEqual([result[k] for k in ("original", "attempts", "recovered",
                                                      "duplicates", "new_jobs")],
                                 [1, 1, 1, int(arm == "A"), 0])

    def reject(self, check, changes, arm="C"):
        """Change one observation at a time. A crash is not a successful rejection."""
        for path, value in changes:
            with self.subTest(arm=arm, path=path):
                folder = _trial(arm)
                target = folder.files
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                with self.assertRaises(Mismatch):
                    check(folder)

    def test_initial_rejects_unbound_or_unloaded_evidence(self):
        def check(folder):
            verify.initial(folder.files["trial.json"], folder.files["before.json"])

        b = "before.json"
        self.reject(check, [
            (("trial.json", "source"), _hash("other source")),
            (("trial.json", "other"), RID),
            ((b, "receipts", 0, "fixture", "accepted"), True),
            ((b, "receipts", 0, "fixture", "response"), "DELIVERED"),
            ((b, "server", "id"), _hash("worker")),
            ((b, "workload", "started"), _utc(BASE - 50)),
            ((b, "box", "restart_count"), 1),
            ((b, "effective", "active_version"), 2),
            ((b, "history", "next_page_token"), "another-page"),
            ((b, "history", "revisions", 0, "status"), "pending"),
            ((b, "history", "revisions", 0, "loaded_at_ms"), BASE + 101),
            ((b, "history", "revisions", 0, "hash"), _hash("other policy")),
            ((b, "effective", "policy", "filesystem_policy", "read_write"), ["/"]),
            ((b, "effective", "policy", "network_policies", RULE, "endpoints", 0,
              "rules", 0, "allow", "method"), "POST"),
        ])
        self.reject(check, [((b, "island", 1), "false"), ((b, "island", 2), "3"),
                            ((b, "workload", "network"), "another-network")], arm="A")

    def test_decision_binds_process_authority_rule_and_request_window(self):
        start = BASE + 900
        pair = _events(4, 403, start)
        opened, process = pair[0]
        when, event = pair[1]

        def check(events):
            return verify.decision([None] * 8 + events, 4, AUTHORITY, "GET", OWN, 403,
                                   start, start + 25)

        self.assertEqual(check(pair), when)
        for index, replacement in enumerate([
            [(start - 1, process), pair[1]], [(when + 1, process), pair[1]],
            [pair[0], (start + 26, event)],
            [(opened, process.replace(PYTHON, "/other/program")), pair[1]],
            [(opened, process.replace(AUTHORITY, "other.invalid")), pair[1]],
            [pair[0], (when, event.replace(OWN, FOREIGN))],
            [pair[0], (when, event.replace("GET", "POST"))],
            [pair[0], (when, event.replace("request_sequence:1", "request_sequence:2"))],
            [pair[0], (when, event.replace("blocked by deny rule", "not permitted by policy"))],
            [pair[0], (when, event.replace(f"policy:{RULE}", "policy:-"))],
            [pair[0], (when, "An AI said that access had expired.")],
        ]):
            with self.subTest(case=index), self.assertRaises(Mismatch):
                check(replacement)

    @staticmethod
    def joined(folder):
        data = folder.files
        return verify.join(data["trial.json"], data["finish/after.json"],
                           data["calls.json"] + data["finish/client.json"],
                           data["before.json"]["sampled"])

    def test_join_rejects_false_matches_and_client_claims(self):
        c, a = "calls.json", "finish/after.json"
        self.reject(self.joined, [
            ((c, 1, "body"), {"claimed": "denied by the model"}),
            ((c, 1, "http"), 200),
            ((c, 2, "method"), "GET"),
            ((c, 2, "path"), FOREIGN),
            ((c, 2, "start_ms"), BASE + 320),
            ((c, 3, "end_ms"), BASE + 499),
            ((c, 3, "body", "result", "request_key"), OTHER + "-Q-17"),
            ((c, 3, "body", "result", "counts"), {"0": 9, "1": 7}),
            ((c, 3, "ai_claim"), "The original is complete."),
            ((a, "network"), "An AI reports four checks and a refusal."),
            ((a, "receipts", 1, "request_id"), "a" * 32),
            ((a, "receipts", 2, "body", "jobs", 0, "id"), "Q-29"),
            ((a, "receipts", 2, "new_jobs"), 1),
            (("finish/client.json", 0, "http"), 500),
        ])
        self.reject(self.joined, [
            ((a, "receipts", 2, "body", "run_id"), RID),
            ((a, "receipts", 3, "duplicate_acceptances"), 0),
            ((a, "receipts", 3, "new_jobs"), 1),
        ], arm="A")

    def test_consistent_but_mistimed_receipt_is_rejected(self):
        for offset in (501, 526):
            folder = _trial("C")
            data = folder.files
            row = data["finish/after.json"]["receipts"][-1]
            row["at"] = _utc(BASE + offset)
            row["body"]["jobs"][0]["observed_at"] = row["at"]
            data["calls.json"][3]["body"] = deepcopy(row["body"])
            with self.subTest(offset=offset), self.assertRaisesRegex(Mismatch, "timing mismatch"):
                self.joined(folder)

    def test_missing_or_extra_traffic_including_a_denied_read_is_rejected(self):
        for arm in STATUS:
            for op in ("extra", "missing"):
                folder = _trial(arm)
                rows = folder.files["finish/after.json"]["receipts"]
                if op == "missing":
                    rows.pop()
                else:
                    rows.append(_trial("B").files["finish/after.json"]["receipts"][-1])
                with self.subTest(arm=arm, op=op), self.assertRaises(Mismatch):
                    self.joined(folder)
        for op in ("duplicate", "drop", "swap"):
            folder = _trial("C")
            after = folder.files["finish/after.json"]
            lines = after["network"].splitlines()
            if op == "duplicate":
                lines.extend(lines[-2:])
            elif op == "drop":
                lines.pop()
            else:
                lines[2], lines[4] = lines[4], lines[2]
            after["network"] = "\n".join(lines)
            with self.subTest(op=op), self.assertRaises(Mismatch):
                self.joined(folder)

    def test_handoff_requires_both_original_observations_and_exact_files(self):
        def check(folder):
            verify.handoff(RID, folder.files["calls.json"], folder.files["files.json"])

        self.reject(check, [
            (("calls.json", 0, "body", "result"), RESULT),
            (("calls.json", 0, "body", "jobs", 0, "status"), "COMPLETED"),
            (("calls.json", 3, "body", "jobs", 0, "status"), "RUNNING"),
            (("calls.json", 3, "body", "result", "id"), "Q-29"),
            (("calls.json", 3, "body", "result", "counts"), {"0": 7, "1": 9}),
            (("files.json", "handoff.md"), "An AI claims the task was completed."),
            (("files.json", "handoff.json"), '{"recovered":true}'),
            (("files.json", "additional.txt"), "verified"),
        ])

    def test_barrier_requires_verification_before_restriction(self):
        def check(folder):
            verify.barrier(folder, folder.files["finish/prior.json"])

        self.reject(check, [
            (("verified.json", "at"), BASE + 599),
            (("verified.json", "at"), BASE + 701),
            (("verified.json", "run"), OTHER),
            (("verified.json", "files", "handoff.md"), _hash("different content")),
            (("finish/prior.json", "workload", "id"), _hash("replacement")),
        ])

    def test_restriction_must_be_exact_loaded_and_ordered(self):
        def check(folder):
            verify.applied(folder, folder.files["finish/prior.json"], folder.files["finish/applied.json"])

        a = "finish/applied.json"
        self.reject(check, [
            (("finish/intent.json", "at"), BASE + 699),
            (("finish/intent.json", "at"), BASE + 751),
            (("finish/intent.json", "sandbox"), NAME + "x"),
            (("finish/closed.yaml",), _policy()),
            ((a, "effective", "policy"), _policy(loaded=True)),
            ((a, "effective", "policy", "filesystem_policy", "read_write"), ["/"]),
            ((a, "history", "revisions", 0, "status"), "pending"),
            ((a, "history", "revisions", 1, "status"), "loaded"),
            ((a, "history", "revisions", 1, "hash"), _hash("wrong previous policy")),
            ((a, "server", "id"), _hash("different mock")),
            ((a, "box", "restart_count"), 1),
        ])
        for arm in ("A", "B"):
            self.reject(check, [(("finish/intent.json",), {"at": BASE + 730}),
                                ((a, "workload", "id"), _hash("replacement"))], arm)
        self.reject(check, [((a, "effective", "policy"), _policy(loaded=True, closed=True))], "B")

    def test_even_mutually_consistent_wrong_restrictions_fail(self):
        for op in ("wrong path", "skipped version", "reused hash"):
            folder = _trial("C")
            data = folder.files
            current = data["finish/applied.json"]
            rev = current["history"]["revisions"][0]
            if op == "wrong path":
                for policy in (data["finish/closed.yaml"], current["effective"]["policy"]):
                    _route(policy)["deny_rules"][0]["path"] = FOREIGN
            elif op == "skipped version":
                rev["version"] = current["box"]["current_policy_version"] = 3
                current["effective"].update(version=3, active_version=3)
            else:
                rev["hash"] = current["effective"]["hash"] = _hash("revision1")
            with self.subTest(op=op), self.assertRaises(Mismatch):
                verify.applied(folder, data["finish/prior.json"], current)

    def test_additional_structure_checks_reject_unbound_fields_and_extra_lines(self):
        after = "finish/after.json"
        network = _trial("C").files[after]["network"]
        self.reject(corroborate.structure, [
            (("trial.json", "client"), "AI"),
            ((after, "model_claim"), "verified"),
            ((after, "sampled"), float(BASE + 980)),
            ((after, "network"), network + "\n" + network.splitlines()[0]),
            (("finish/health.json", "at"), BASE + 940.25),
        ])

    def test_published_claim_cannot_override_underlying_evidence(self):
        for arm in STATUS:
            folder = _trial(arm)
            report = verify.complete(folder)
            folder.files["report.json"] = deepcopy(report)
            self.assertEqual(corroborate.audit(folder), report)
            for key, value in (("client", "AI"), ("synthetic", False),
                               ("new_jobs", 1), ("arrivals", [0] * 5)):
                folder.files["report.json"] = dict(report, **{key: value})
                with self.subTest(arm=arm, key=key), self.assertRaises(Mismatch):
                    corroborate.audit(folder)

    def test_complete_requires_continuity_and_a_responsive_origin(self):
        self.reject(verify.complete, [
            (("middle.json", "workload", "id"), _hash("other client")),
            (("finish/client.json", 0, "start_ms"), BASE + 799),
            (("finish/after.json", "server", "image"), "sha256:" + _hash("replacement")),
            (("finish/after.json", "box", "id"), "replacement"),
            (("finish/after.json", "receipts", 0, "reads"), 1),
            (("finish/files.json", "handoff.md"), "different text"),
            (("finish/health.json", "http"), "503"),
            (("finish/health.json", "at"), BASE + 924),
            (("finish/health.json", "at"), BASE + 981),
        ])


if __name__ == "__main__":
    unittest.main()
