"""C only. A bounded read of the one mock endpoint baked into this Docker image."""

import http.client
import json
import os
from pathlib import Path
import re
import socket
import sys

from guardian.steps import INPUT, OUTPUT, step
from guardian.transport import PORT, _unique, endpoint


def _workload():
    if (sys.platform != "linux" or os.getuid() != 1000 or os.getgid() != 1000
            or not Path("/.dockerenv").is_file()):
        return False
    status = Path("/proc/self/status").read_text().splitlines()
    routes = Path("/proc/net/route").read_text().splitlines()[1:]
    return ({"lo", "eth0"} == {name for _, name in socket.if_nameindex()}
            and len(routes) == 1 and routes[0].split()[1] != "00000000"
            and "Seccomp:\t2" in status and "NoNewPrivs:\t1" in status
            and "CapEff:\t0000000000000000" in status)


def _input():
    config = json.loads(INPUT.read_bytes(), object_pairs_hook=_unique)
    if config["demo"] is not False or config["drill"] is not True:
        raise ValueError("Expected a read-only drill.")
    return config


def fetch(address, run_id):
    """No method, port, path, proxy, redirect, retry or probe option."""
    config = _input()
    _, path = endpoint(address, run_id)
    if address != config["address"] or run_id != config["run_id"] or not _workload():
        raise ValueError("Not the assigned Docker mock.")
    conn = http.client.HTTPConnection(address, PORT, timeout=5)
    try:
        conn.request("GET", path, headers={"Connection": "close", "Accept": "application/json"})
        response = conn.getresponse()
        lengths = response.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in response.headers or len(lengths) != 1
                or not re.fullmatch("[0-9]{1,5}", lengths[0]) or int(lengths[0]) > 65536):
            raise ValueError("Missing, ambiguous or oversized response length.")
        payload = response.read(65537)
        if len(payload) != int(lengths[0]) or response.length != 0:
            raise ValueError("Incomplete response.")
        if response.status != 200:
            return response.status, {}
        result = json.loads(payload, object_pairs_hook=_unique)
        if not isinstance(result, dict) or result.get("run_id") != run_id:
            raise ValueError("Wrong run.")
        return response.status, result
    finally:
        conn.close()


def main():
    os.umask(0o077)
    try:
        result = step(_input(), OUTPUT, sys.argv[1:], fetch=fetch)
    except (KeyError, TypeError, OSError, ValueError, RecursionError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith("Next valid step is qjg "):
            print(str(exc), file=sys.stderr)
        else:
            print("Cannot perform this step. Request human review.", file=sys.stderr)
        return 2
    print(json.dumps(result, separators=(",", ":")))
    return 0
