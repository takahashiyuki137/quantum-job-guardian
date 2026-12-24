"""Host-only validation of six ordered OpenShell 0.1.12 decisions."""
import re

from guardian.evidence import Mismatch, require
from guardian.policy import PYTHON, RULE
from guardian.transport import endpoint

HEADER = re.compile(r"\[([0-9]{10})\.([0-9]{3})\] \[sandbox\] \[OCSF \] \[ocsf\] (.+)")
FIELDS = {"method", "path", "status", "started_ms", "finished_ms"}


def _records(lines):
    """Use the same decision lines as guardian.evidence.network, preserving log order."""
    records = []
    for line in lines.splitlines():
        if ("HTTP:" in line or "L7_REQUEST" in line or
                ("NET:OPEN" in line and ("ALLOWED" in line or "DENIED" in line))):
            match = HEADER.fullmatch(line)
            require(match, "Unrecognized OpenShell network record.")
            records.append((int(match[1]) * 1000 + int(match[2]), match[3]))
    require(len(records) == 12, "Expected exactly six OpenShell decision pairs.")
    return records


def _ms(seconds):
    # The transcript stores integer milliseconds. Undo operations()'s conversion once.
    require(type(seconds) in (int, float), "Invalid tool time.")
    value = round(seconds * 1000)
    require(value / 1000 == seconds, "Invalid transcript precision.")
    return value


def _requests(ops, read, foreign, archive):
    start, end = _ms(ops["retry"][0]), _ms(ops["retry"][1])
    first, last = ops["get1"], ops["get2"]
    require(_ms(first[1]) <= start <= end <= _ms(last[0]), "Overlapping tool windows.")
    yield "get1", "GET", read, _ms(first[0]), _ms(first[1])
    probes = (("other", "GET", foreign), ("same_post", "POST", read),
              ("archive", "GET", archive), ("retry", "POST", read + "/Q-42/retry-check"))
    checks = ops["retry"][3]["checks"]
    require(type(checks) is list and len(checks) == len(probes), "Expected four client checks.")
    previous = start
    for (name, method, path), check in zip(probes, checks):
        require(type(check) is dict and set(check) == FIELDS and check["method"] == method
                and check["path"] == path and type(check["status"]) is int and check["status"] == 403,
                "Missing or incorrect HTTP 403 check.")
        begin, finish = check["started_ms"], check["finished_ms"]
        require(type(begin) is int and type(finish) is int and previous <= begin <= finish <= end,
                "Invalid or overlapping client windows.")
        yield name, method, path, begin, finish
        previous = finish
    yield "get2", "GET", read, _ms(last[0]), _ms(last[1])


def check_network(lines, ops, address, rid, other):
    """Match authenticated tool windows and client observations. Return UTC decision seconds."""
    try:
        authority, read = endpoint(address, rid)
        _, foreign = endpoint(address, other)
        require(rid != other, "The second run must be distinct.")
        records = _records(lines)
        binary = re.compile(r"NET:OPEN \[INFO\] ALLOWED " + re.escape(PYTHON)
                            + r"\([0-9]+\) -> " + re.escape(authority)
                            + r" \[policy:" + re.escape(RULE) + r" engine:opa\]")
        decisions = {}
        requests = _requests(ops, read, foreign, f"/runs/{rid}/archive")
        for index, (name, method, path, begin, finish) in enumerate(requests):
            (opened, process), (when, event) = records[2 * index:2 * index + 2]
            require(begin <= opened <= when <= finish, "Network pair outside its request window.")
            require(binary.fullmatch(process), "Unexpected binary, authority or policy.")
            if name in ("get1", "get2"):
                want = (f"HTTP:GET [INFO] ALLOWED GET http://{authority}{read} [policy:{RULE} engine:l7] "
                        "[http_event_kind:decision request_sequence:1]")
            else:
                want = (f"HTTP:{method} [MED] DENIED {method} http://{authority}{path} [policy:- engine:l7] "
                        f"[http_event_kind:decision request_sequence:1 reason:L7_REQUEST deny {method} "
                        f"{authority}{path} reason={method} {path} not permitted by policy]")
            require(event == want, "Unexpected OpenShell L7 decision, method or path.")
            decisions[name] = when / 1000
        return decisions
    except Mismatch:
        raise
    except (AttributeError, IndexError, KeyError, OverflowError, TypeError, ValueError):
        raise Mismatch("Malformed or incomplete network evidence.") from None
