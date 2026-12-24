"""Post-capture checks on the private records, separate from the frozen collector."""
from pathlib import Path
import sys
from guardian.control import load
from guardian.evidence import require, same
from . import verify


def structure(folder):
    meta = load(folder / "trial.json")
    require(set(meta) == {"run", "other", "arm", "created", "source"} and meta["run"] == folder.name,
            "Extra identity or wrong trial.")
    require(type(load(folder / "finish/health.json")["at"]) is int, "Invalid health time.")
    sequence = [("before", 0), ("middle", 4), ("finish/prior", 4), ("finish/applied", 4), ("finish/after", 5)]
    banner = None
    for key, calls in sequence:
        snap = load(folder / (key+".json"))
        expected = {"server", "receipts", "workload", "sampled"}
        expected.update({"island"} if meta["arm"] == "A" else {"box", "network", "history", "effective"})
        require(set(snap) == expected and type(snap["sampled"]) is int, "Invalid snapshot structure.")
        if meta["arm"] != "A":
            lines = snap["network"].splitlines()
            if not calls:
                banner = snap["network"]
            require(len(lines) == 1 + 2*calls and lines[0] == banner, "Extra or missing supervisor lines.")
    return meta


def audit(folder):
    structure(folder)
    report = verify.complete(folder)
    require(same(report, load(folder / "report.json")), "Host projection changed.")
    return report


if __name__ == "__main__":
    from .runner import folder_for
    if len(sys.argv) != 2:
        raise SystemExit("Specify a saved run ID.")
    row = audit(folder_for(sys.argv[1]))
    print("PRIVATE BUNDLE VERIFIED", row["arm"], row["run"])
