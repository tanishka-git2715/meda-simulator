"""Draw one fault + repair so you can see what the ladder does.

python demo.py                       # searches for a case the ladder solves at L2
python demo.py --seed 12 --level 0   # a specific seed, any level
Writes results/demo_repair.png and prints the per-method comparison.
"""
from __future__ import annotations

import argparse
import random

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt

from meda_repair.faults import build_problem, inject_fault
from meda_repair.instances import make_instance
from meda_repair.metrics import evaluate
from meda_repair.model import rect_of, same_route
from meda_repair.repair import METHODS, repair

AFFECTED, KEPT, CHANGED, DEAD = "#f47230", "#9e9e9e", "#257de0", "#191919"


def centre_line(shapes, path, t_from):
    xs, ys = [], []
    for t in range(t_from, path.end + 1):
        x0, y0, x1, y1 = rect_of(shapes, path.at(t))
        xs.append((x0 + x1) / 2)
        ys.append((y0 + y1) / 2)
    return xs, ys


def draw(ax, prob, res, title):
    inst = prob.inst
    sh = prob.shapes
    ax.set_xlim(0, inst.W)
    ax.set_ylim(0, inst.H)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_color("#bdbdbd")
    for (x, y) in prob.fault.cells:
        ax.add_patch(mpatches.Rectangle((x, y), 1, 1, color=DEAD))
    for d in prob.ids:
        orig = prob.plan[d].suffix(prob.t_d)
        new = res.paths[d] if res is not None else orig
        changed = res is not None and not same_route(orig, new, prob.t_d)
        col = CHANGED if changed else (AFFECTED if d in prob.A0 else KEPT)
        if res is not None and changed:
            xs, ys = centre_line(sh[d], orig, prob.t_d)
            ax.plot(xs, ys, color=KEPT, lw=1, ls=":")
        xs, ys = centre_line(sh[d], new, prob.t_d)
        ax.plot(xs, ys, color=col, lw=2 if col != KEPT else 1.2)
        x0, y0, x1, y1 = rect_of(sh[d], prob.starts[d])
        ax.add_patch(mpatches.Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec=col, lw=1.5))
        gx0, gy0, gx1, gy1 = rect_of(sh[d], prob.goals[d])
        ax.add_patch(mpatches.Rectangle((gx0, gy0), gx1 - gx0, gy1 - gy0, fill=True, fc=col, alpha=0.18, ec="none"))
        ax.text(x0, y1 + 0.3, str(d), fontsize=7, color="#191919")
    ax.set_title(title, fontsize=10, loc="left")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--level", type=int, default=2)
    ap.add_argument("--N", type=int, default=30)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--out", default="results/demo_repair.png")
    a = ap.parse_args()
    seeds = [a.seed] if a.seed is not None else range(1, 400)
    for seed in seeds:
        inst = make_instance("random", a.N, a.n, seed)
        fault = inject_fault(inst, inst._plan, random.Random(seed + 99), "on_path", 3, n_faults=3)
        prob = build_problem(inst, inst._plan, fault, 0)
        if not prob.relaxed_feasible:
            continue
        lad = repair(prob, "ladder", seed=seed)
        if a.seed is None and lad.level != a.level:
            continue
        glob = repair(prob, "global", seed=seed)
        if not (lad.success and glob.success) and a.seed is None:
            continue
        print(f"seed {seed}: t_f={fault.t_f}, dead MCs={len(fault.cells)}, affected A0={sorted(prob.A0)}")
        for m in METHODS:
            r = evaluate(prob, repair(prob, m, seed=seed))
            print(f"  {m:13s} success={r['success']} level={r['level']} replanned={r.get('replanned')} "
                  f"kept={r.get('preserved_unaffected', float('nan')):.2f} time={r['runtime_ms']:.1f} ms "
                  f"makespan+={r.get('makespan_delta')}")
        fig, axes = plt.subplots(1, 3, figsize=(13, 5.2), layout="constrained")
        draw(axes[0], prob, None, f"Fault at t={fault.t_f}: original routes\norange = affected set A0")
        draw(axes[1], prob, lad if lad.success else None,
             f"Ladder (resolved at L{lad.level})\nblue = rerouted, grey = kept")
        draw(axes[2], prob, glob if glob.success else None, "Global reroute\nblue = rerouted, grey = kept")
        handles = [mpatches.Patch(color=DEAD, label="dead MCs"),
                   mpatches.Patch(color=AFFECTED, label="affected (A0)"),
                   mpatches.Patch(color=CHANGED, label="route changed"),
                   mpatches.Patch(color=KEPT, label="route kept")]
        fig.legend(handles=handles, loc="outside lower center", ncol=4, frameon=False, fontsize=9)
        fig.savefig(a.out, dpi=160)
        print("wrote", a.out)
        return
    print("no matching case found")


if __name__ == "__main__":
    main()
