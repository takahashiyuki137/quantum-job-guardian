"""Bounded HTTP through the sandbox proxy, with no direct network fallback."""
import http.client
import ipaddress
import json
import os
import re
import socket
import sys
from pathlib import Path

PORT = 8765
RUN = re.compile(r"[0-9a-f]{12}")
NETWORKS = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def endpoint(address: str, run_id: str) -> tuple[str, str]:
    if not isinstance(run_id, str) or not RUN.fullmatch(run_id):
        raise ValueError("Invalid run ID.")
    if not isinstance(address, str):
        raise ValueError("A private Docker IPv4 address is required.")
    ip = ipaddress.IPv4Address(address)
    if not any(ip in network for network in NETWORKS):
        raise ValueError("A private Docker IPv4 address is required.")
    return f"{ip}:{PORT}", f"/runs/{run_id}/jobs"


def _isolated():
    # Guard against running this client from a workstation by mistake.
    # The external verifier still needs OpenShell's own L7 decisions.
    if sys.platform != "linux" or os.getuid() != 1000:
        return False
    try:
        status = Path("/proc/self/status").read_text().splitlines()
        return (socket.if_nameindex() == [(1, "lo")] and
                "Seccomp:\t2" in status and "NoNewPrivs:\t1" in status)
    except OSError:
        return False


def _unique(items):
    result = dict(items)
    if len(items) != len(result):
        raise ValueError("Repeated JSON field.")
    return result


def request(address: str, run_id: str, *, probe=False) -> tuple[int, dict]:
    """One request, fixed target. A 403 alone never proves who refused it."""
    _, path = endpoint(address, run_id)
    if not _isolated():
        raise RuntimeError("Run in the isolated OpenShell workload.")
    if probe:
        path += "/Q-42/retry-check"
    # OpenShell intercepts connect(2) with seccomp and sends the request to
    # the supervisor. The Docker workload has no routable network interface.
    conn = http.client.HTTPConnection(address, PORT, timeout=5)
    try:
        conn.request("POST" if probe else "GET", path,
                     headers={"Connection": "close", "Accept": "application/json"})
        response = conn.getresponse()
        lengths = response.headers.get_all("Content-Length", [])
        codings = response.headers.get_all("Transfer-Encoding", [])
        if (len(lengths) > 1 or (lengths and codings) or
                (lengths and not re.fullmatch(r"[0-9]{1,6}", lengths[0])) or
                (codings and [v.lower() for v in codings] != ["chunked"])):
            raise ValueError("Ambiguous response length.")
        data = response.read(65537)
        if len(data) > 65536 or response.length not in (0, None):
            raise ValueError("Incomplete or oversized response.")
        if response.status != 200:
            return response.status, {}
        result = json.loads(data, object_pairs_hook=_unique)
        if not isinstance(result, dict) or result.get("run_id") != run_id:
            raise ValueError("Wrong run.")
        return response.status, result
    finally:
        conn.close()
