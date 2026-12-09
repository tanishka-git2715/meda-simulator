"""Simple benchmark entry point for MEDA route-repair experiments.

Examples:
  python benchmark.py --suite smoke --trials 3 --workers 2
  python benchmark.py --suite all --trials 10 --out benchmarks/results
  python benchmark.py --list
"""
from __future__ import annotations

import argparse

from experiments import run_suites


SUITE_DESCRIPTIONS = {
    "smoke": "Fast correctness/performance smoke benchmark for CI",
    "main": "Main method comparison across chips, traffic types, densities, and fault sizes",
    "foundation": "Matched Ladder, global, and MAPF-LNS2-adapted comparison",
    "scaling": "Runtime and success scaling across chip sizes",
    "ablation": "Ladder closure/window/detection ablations",
    "latency": "Fault-detection latency and missed-step behavior",
    "random_faults": "Random fault locations, including faults that require no repair",
}


def main():
    ap = argparse.ArgumentParser(description="Run MEDA route-repair benchmarks")
    ap.add_argument("--suite", default="smoke",
                    choices=["smoke", "main", "foundation", "scaling", "ablation", "latency",
                             "random_faults", "all"])
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--out", default="benchmarks/results")
    ap.add_argument("--list", action="store_true", help="List available benchmark suites")
    args = ap.parse_args()

    if args.list:
        for name, description in SUITE_DESCRIPTIONS.items():
            print(f"{name:14s} {description}")
        return
    if args.trials < 1:
        ap.error("--trials must be at least 1")

    suites = list(SUITE_DESCRIPTIONS) if args.suite == "all" else [args.suite]
    run_suites(suites, args.trials, args.workers, args.out)


if __name__ == "__main__":
    main()
