"""The operator creates one policy for one run, outside the agent workspace."""
from .transport import PORT, endpoint

PYTHON = "/usr/local/bin/python3.12"
RULE = "synthetic_queue"


def policy(address: str, run_id: str) -> dict:
    _, read = endpoint(address, run_id)
    return {
        "version": 1,
        "filesystem_policy": {
            "read_only": ["/usr", "/bin", "/etc", "/lib", "/lib64", "/opt"],
            "read_write": ["/sandbox", "/agent", "/tmp"],
        },
        "landlock": {"compatibility": "hard_requirement"},
        "process": {"run_as_user": "sandbox", "run_as_group": "sandbox"},
        "network_policies": {
            RULE: {
                "binaries": [{"path": PYTHON}],
                "endpoints": [{
                    "host": address, "port": PORT,
                    "protocol": "rest", "enforcement": "enforce",
                    "rules": [{"allow": {"method": "GET", "path": read}}],
                }],
            },
        },
    }
