"""Reproduce a frozen synthetic run or inspect the complete virtual timeline."""

import argparse
import json
from pathlib import Path

from .study import DEFAULT_PERCENT, run


def render(summary):
    return (json.dumps(summary, indent=2) + "\n").encode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", action="store_true", help="Print every virtual read")
    parser.add_argument("--hour-percent", type=int, default=DEFAULT_PERCENT,
                        help="Rolling hour trigger as a percentage of 100 fictional units")
    args = parser.parse_args()
    if not 1 <= args.hour_percent <= 100:
        parser.error("Choose an hourly percentage from 1 through 100.")
    summary, history = run(args.hour_percent)
    if args.hour_percent == DEFAULT_PERCENT:
        if render(summary) != Path(__file__).with_name("results.json").read_bytes():
            raise SystemExit("Replay differs from the frozen evidence.")
    if args.trace:
        print(json.dumps(dict(summary=summary, history=history), indent=2))
    elif args.hour_percent != DEFAULT_PERCENT:
        print(json.dumps(summary, indent=2))
    else:
        print("Reproduced 14 virtual days and 62 reads. New work stayed on hold.")
        print("Original result saved. Series under review. False success rejected.")


if __name__ == "__main__":
    main()
