"""Run the experiment suites and write one CSV row per (trial, method).

Usage examples
--------------
python experiments.py --suite main --trials 25 --workers 2
python experiments.py --suite foundation --trials 30 --workers 4
python experiments.py --suite scaling --trials 15
python experiments.py --suite ablation --trials 40
python experiments.py --suite latency --trials 30
python experiments.py --suite random_faults --trials 40
python experiments.py --suite all --trials 10          # quick look at every analysis suite
python experiments.py --suite smoke --trials 3          # CI-friendly benchmark smoke test
"""
from __future__ import annotations

import argparse
import csv
import itertools
import os
import random
import sys
import time
import traceback
from dataclasses import replace
from multiprocessing import Pool

from meda_repair.faults import build_problem, inject_fault
from meda_repair.instances import make_instance
from meda_repair.metrics import evaluate
from meda_repair.model import makespan
from meda_repair.repair import RepairConfig, repair

FAULTS = {"single2x2": (2, 1), "multi3x3": (3, 3)}

VARIANTS = {
    # name: (method, config overrides)
    "ladder": ("ladder", {}),
    "global": ("global", {}),
    "naive": ("naive", {}),
    "fixed_window": ("fixed_window", {}),
    "lns": ("lns", {}),
    "mapf_lns2": ("mapf_lns2", {}),
    "ladder_no_closure": ("ladder", {"use_closure": False}),
    "ladder_no_window": ("ladder", {"use_window": False}),
    "ladder_L1_then_global": ("ladder", {"use_closure": False, "use_window": False}),
    "ladder_centre_detect": ("ladder", {"footprint_detection": False}),
}
INTERNAL_METHODS = ["ladder", "global", "naive", "fixed_window", "lns"]


def suite_configs(suite: str):
    """Yield dicts describing one configuration each."""
    if suite == "smoke":
        for kind, N, n, fault in [
            ("random", 30, 6, "single2x2"),
            ("random", 60, 10, "multi3x3"),
        ]:
            yield dict(suite=suite, kind=kind, N=N, n=n, fault=fault, latency=0, mode="on_path",
                       variants=["ladder", "global", "naive", "mapf_lns2"])
    elif suite == "main":
        for kind, N, n, fault in itertools.product(["random", "assay"], [30, 60], [4, 6, 8, 10, 12],
                                                   FAULTS):
            if kind == "assay" and N == 30 and n > 10:
                continue
            yield dict(suite=suite, kind=kind, N=N, n=n, fault=fault, latency=0, mode="on_path",
                       variants=INTERNAL_METHODS)
    elif suite == "foundation":
        for cfg in suite_configs("main"):
            cfg["suite"] = suite
            cfg["variants"] = ["ladder", "global", "mapf_lns2"]
            yield cfg
    elif suite == "scaling":
        for N, fault in itertools.product([30, 60, 90, 120], FAULTS):
            yield dict(suite=suite, kind="random", N=N, n=8, fault=fault, latency=0, mode="on_path",
                       variants=["ladder", "global", "naive"])
    elif suite == "ablation":
        for (N, n) in [(30, 10), (60, 12)]:
            yield dict(suite=suite, kind="random", N=N, n=n, fault="multi3x3", latency=0, mode="on_path",
                       variants=["ladder", "ladder_no_closure", "ladder_no_window",
                                 "ladder_L1_then_global", "ladder_centre_detect", "global"])
    elif suite == "latency":
        for L in [0, 1, 2, 3]:
            yield dict(suite=suite, kind="random", N=60, n=10, fault="single2x2", latency=L,
                       mode="on_path", variants=["ladder", "global"])
    elif suite == "random_faults":
        for N, n in [(30, 8), (60, 10)]:
            yield dict(suite=suite, kind="random", N=N, n=n, fault="multi3x3", latency=0, mode="random",
                       variants=["ladder", "global"])
    else:
        raise ValueError(suite)


def run_trial(args):
    cfg, trial = args
    seed = 1_000_003 * trial + 7919 * cfg["N"] + 104_729 * cfg["n"] + (0 if cfg["kind"] == "random" else 17)
    rows = []
    try:
        inst = make_instance(cfg["kind"], cfg["N"], cfg["n"], seed)
        plan = inst._plan
        size, nf = FAULTS[cfg["fault"]]
        rng = random.Random(seed + 99)
        fault = inject_fault(inst, plan, rng, cfg["mode"], size, n_faults=nf)
        prob = build_problem(inst, plan, fault, cfg["latency"])
        base = dict(suite=cfg["suite"], kind=cfg["kind"], N=cfg["N"], n=cfg["n"], fault=cfg["fault"],
                    latency=cfg["latency"], mode=cfg["mode"], trial=trial, seed=seed, t_f=fault.t_f,
                    t_d=prob.t_d, makespan_orig=makespan(plan), n_dead_cells=len(fault.cells))
        for v in cfg["variants"]:
            method, over = VARIANTS[v]
            rc = replace(RepairConfig(), **over)
            res = repair(prob, method, rc, seed=seed)
            row = dict(base)
            row["variant"] = v
            row.update(evaluate(prob, res))
            rows.append(row)
    except Exception as e:  # keep the sweep going; record the failure
        rows.append(dict(suite=cfg["suite"], kind=cfg["kind"], N=cfg["N"], n=cfg["n"], fault=cfg["fault"],
                         latency=cfg["latency"], trial=trial, seed=seed, variant="ERROR",
                         first_error=f"{type(e).__name__}: {e}"))
    return rows


def run_suites(suites, trials, workers, out):
    os.makedirs(out, exist_ok=True)
    for suite in suites:
        jobs = [(c, t) for c in suite_configs(suite) for t in range(trials)]
        path = os.path.join(out, f"{suite}.csv")
        t0 = time.time()
        rows = []
        with Pool(workers) as pool:
            for i, rs in enumerate(pool.imap_unordered(run_trial, jobs, chunksize=1)):
                rows.extend(rs)
                if (i + 1) % 20 == 0 or i + 1 == len(jobs):
                    print(f"[{suite}] {i+1}/{len(jobs)} trials, {time.time()-t0:.0f}s", flush=True)
        keys = []
        for r in rows:
            for k in r:
                if k not in keys:
                    keys.append(k)
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {path} ({len(rows)} rows) in {time.time()-t0:.0f}s", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", default="main",
                    choices=["smoke", "main", "foundation", "scaling", "ablation", "latency",
                             "random_faults", "all"])
    ap.add_argument("--trials", type=int, default=20)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2)))
    ap.add_argument("--out", default="results")
    a = ap.parse_args()
    suites = ["main", "foundation", "scaling", "ablation", "latency", "random_faults"] \
        if a.suite == "all" else [a.suite]
    run_suites(suites, a.trials, a.workers, a.out)


if __name__ == "__main__":
    main()
