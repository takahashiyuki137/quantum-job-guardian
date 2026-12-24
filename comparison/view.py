"""Check or rebuild the small file:// projection of the read-only comparison.

The exercise reads saved summaries. It has no connection to a live agent.
Use the existing study checks before embedding any bytes in the HTML.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

from .score import pair
from .study import audit, RESULTS, require

HTML = Path(__file__).resolve().parents[1] / "docs" / "drills.html"
OPEN = '<script id="trials" type="application/json">'
CLOSE = '</script>'


def project():
    _, rows, _ = audit()
    cases = []
    for i in range(0, len(rows), 3):
        fixed, docker, shell = block = rows[i:i + 3]
        for field in ("preview", "final", "gets", "output_sha256", "scenario", "run_id"):
            require(all(r[field] == shell[field] for r in block), field)
        keys = pair(shell["run_id"])
        cases.append({
            "id": shell["run_id"],
            "family": shell["scenario"],
            "order": list(keys),
            "first": shell["preview"],
            "last": shell["final"],
            "reads": shell["gets"],
            "ns": [r["elapsed_ns"] for r in block],
            "docker": docker["tool_end_ms"],
            "shell": shell["tool_end_ms"],
            "digest": shell["output_sha256"],
        })
    require(sum(len(c["shell"]) - 1 for c in cases) == 87 and
            sum(c["reads"] == 2 for c in cases) == 12 and
            sum(c["last"] != c["first"] for c in cases) == 3, "exercise totals")
    require([round(median(r["elapsed_ns"] for r in rows if r["arm"] == arm) / 1e9, 3)
             for arm in "BCD"] == [0.149, 28.173, 32.653], "displayed medians")
    return {
        "source": sha256((RESULTS / "drills.jsonl").read_bytes()).hexdigest(),
        "cases": cases,
    }


def render(page):
    require(page.count(OPEN) == 1, "exercise data element")
    head, tail = page.split(OPEN)
    _, end = tail.split(CLOSE, 1)
    encoded = json.dumps(project(), ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    # Prevent repository data from supplying HTML or ending the script element.
    encoded = encoded.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    return head + OPEN + encoded + CLOSE + end


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="refresh the embedded projection")
    args = parser.parse_args()
    source = HTML.read_bytes()
    current = render(source.decode("utf-8")).encode("utf-8")
    if args.write:
        HTML.write_bytes(current)
    elif current != source:
        raise SystemExit("Embedded drills differ from the audited records.")
    print("15 cases, 45 attempts and both sets of tool times match the published study.")


if __name__ == "__main__":
    main()
