"""Reproduce the frozen cases, or inspect one timeline in virtual seconds."""

import argparse
import json
from pathlib import Path

from .drills import CASES, plan_for, run
from .watch import HORIZON, LIMIT, MAX_READS, START, WINDOW


def digest():
    data = dict(dataset="Fictional receipts and meter units", clock_utc=START.isoformat(),
                ceiling_s=HORIZON, max_reads=MAX_READS, window_s=WINDOW, limit=LIMIT,
                control=run(0)[0], faults=[run(case)[0] for case in range(1, len(CASES))])
    return (json.dumps(data, indent=2) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=int, choices=range(len(CASES)))
    case = parser.parse_args().trace
    if case is not None:
        report, history = run(case)
        print(json.dumps(dict(plan=plan_for(case), history=history, report=report), indent=2))
        return
    if digest() != Path(__file__).with_name("results.json").read_bytes():
        raise SystemExit("Replay differs from the saved output.")
    print("Reproduced one control and twelve fictional incidents. No provider calls.")
    print("A matching replay includes expected reviews and rejected handoffs.")


if __name__ == "__main__":
    main()
