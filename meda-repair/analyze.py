"""Summarise experiment CSVs into tables (Markdown + CSV) and figures (PNG).

python analyze.py --res results
"""
from __future__ import annotations

import argparse
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# Categorical palette: fixed order, colour follows the method (never its rank).
COLORS = {
    "ladder": "#257de0", "global": "#f47230", "naive": "#00b894",
    "fixed_window": "#f2a600", "lns": "#ee7fac", "mapf_lns2": "#7b61a8",
    "ladder_no_closure": "#00b894", "ladder_no_window": "#f2a600",
    "ladder_L1_then_global": "#ee7fac", "ladder_centre_detect": "#008a17",
}
LABELS = {
    "ladder": "Ladder (ours)", "global": "Global reroute", "naive": "Naive (A0 only)",
    "fixed_window": "Fixed window", "lns": "LNS-style", "mapf_lns2": "MAPF-LNS2 adapted",
    "ladder_no_closure": "Ladder w/o closure", "ladder_no_window": "Ladder w/o window",
    "ladder_L1_then_global": "L1 then global", "ladder_centre_detect": "Centre-MC detection",
}
METHOD_ORDER = ["ladder", "global", "naive", "fixed_window", "lns"]
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"


def style(ax, title=None, xlabel=None, ylabel=None):
    ax.set_facecolor("white")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bdbdbd")
    ax.tick_params(colors=INK2, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    if title:
        ax.set_title(title, color=INK, fontsize=11, loc="left", fontweight="bold")
    if xlabel:
        ax.set_xlabel(xlabel, color=INK2, fontsize=9)
    if ylabel:
        ax.set_ylabel(ylabel, color=INK2, fontsize=9)


def load(res, name):
    p = os.path.join(res, f"{name}.csv")
    if not os.path.exists(p):
        return None
    df = pd.read_csv(p)
    err = df[df["variant"] == "ERROR"]
    if len(err):
        print(f"  {name}: {len(err)} trials raised errors (excluded)")
    return df[df["variant"] != "ERROR"].copy()


def fmt_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    out = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for _, r in df.iterrows():
        out.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    return "\n".join(out)


def paired(df, keys, variants):
    """Keep only trials where every variant in `variants` succeeded."""
    ok = df[df.variant.isin(variants)].pivot_table(index=keys, columns="variant", values="success")
    ok = ok[(ok[variants] == 1).all(axis=1)].reset_index()[keys]
    return df.merge(ok, on=keys)


def method_summary(df, variants):
    feas = df[df.relaxed_feasible == 1]
    rows = []
    keys = ["kind", "N", "n", "fault", "trial", "latency"]
    pdf = paired(feas, keys, variants)
    for v in variants:
        a = feas[feas.variant == v]
        s = a[a.success == 1]
        p = pdf[pdf.variant == v]
        rows.append({
            "Method": LABELS.get(v, v),
            "Trials": len(a),
            "Success %": f"{100 * a.success.mean():.1f}",
            "Invalid plans": int((s.valid == 0).sum()),
            "Median runtime ms": f"{a.runtime_ms.median():.1f}",
            "p90 runtime ms": f"{a.runtime_ms.quantile(0.9):.1f}",
            "Droplets replanned": f"{s.replanned.mean():.2f}",
            "Unaffected routes kept %": f"{100 * s.preserved_unaffected.mean():.1f}",
            "Makespan +steps (paired)": f"{p.makespan_delta.mean():.2f}",
            "Extra moves (paired)": f"{p.extra_moves.mean():.2f}",
        })
    return pd.DataFrame(rows), len(pdf) // max(1, len(variants))


def line_panel(ax, d, x, y, variants, agg="mean", pct=False, logy=False, label_last=True):
    for v in variants:
        g = d[d.variant == v].groupby(x)[y]
        s = (g.median() if agg == "median" else g.mean())
        if pct:
            s = 100 * s
        ax.plot(s.index, s.values, color=COLORS[v], lw=2, marker="o", ms=5, label=LABELS[v])
    if logy:
        ax.set_yscale("log")


def fig_main(df, out):
    feas = df[df.relaxed_feasible == 1]
    faults = ["single2x2", "multi3x3"]
    titles = {"single2x2": "One 2x2 dead cluster", "multi3x3": "Three 3x3 dead clusters"}
    specs = [
        ("success", "mean", True, False, "Recovery success (%)", "fig1_success_vs_droplets.png", None),
        ("replanned", "mean", False, False, "Droplets whose route changed", "fig2_replanned_vs_droplets.png", "ok"),
        ("runtime_ms", "median", False, True, "Median repair time (ms, log)", "fig3_runtime_vs_droplets.png", None),
        ("preserved_unaffected", "mean", True, False, "Unaffected droplets keeping their route (%)",
         "fig4_preservation_vs_droplets.png", "ok"),
    ]
    for (y, agg, pct, logy, ylabel, fname, subset) in specs:
        fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
        for ax, f in zip(axes, faults):
            d = feas[feas.fault == f]
            if subset == "ok":
                d = d[d.success == 1]
            line_panel(ax, d, "n", y, METHOD_ORDER, agg, pct, logy)
            style(ax, titles[f], "Concurrent droplets", ylabel if ax is axes[0] else None)
        axes[1].legend(frameon=False, fontsize=8.5, loc="best")
        fig.suptitle("All chips (30x30, 60x60), random + assay-like traffic, feasible trials",
                     x=0.01, ha="left", fontsize=9, color=INK2)
        fig.tight_layout()
        fig.savefig(os.path.join(out, fname), dpi=160)
        plt.close(fig)


def fig_levels(df, out):
    d = df[(df.variant == "ladder") & (df.relaxed_feasible == 1)]
    names = {1: "L1 affected set", 2: "L2 conflict closure", 3: "L3 window", 4: "L4 global", 0: "Failed"}
    cols = {1: "#257de0", 2: "#00b894", 3: "#f2a600", 4: "#f47230", 0: "#bdbdbd"}
    fig, ax = plt.subplots(figsize=(7, 3.2))
    groups = [("single2x2", 30), ("single2x2", 60), ("multi3x3", 30), ("multi3x3", 60)]
    labels = [f"{'1x 2x2' if f=='single2x2' else '3x 3x3'}, {N}x{N}" for f, N in groups]
    left = np.zeros(len(groups))
    for lv in [1, 2, 3, 4, 0]:
        vals = []
        for f, N in groups:
            g = d[(d.fault == f) & (d.N == N)]
            vals.append(100 * (g["level"] == lv).mean() if len(g) else 0)
        ax.barh(labels, vals, left=left, color=cols[lv], label=names[lv], height=0.6,
                edgecolor="white", linewidth=2)
        left += np.array(vals)
    style(ax, "Where the ladder resolves the fault", "Share of trials (%)")
    ax.grid(axis="x", color=GRID)
    ax.grid(axis="y", visible=False)
    ax.invert_yaxis()
    ax.legend(frameon=False, fontsize=8, ncol=5, loc="upper center", bbox_to_anchor=(0.5, -0.22))
    fig.tight_layout()
    fig.savefig(os.path.join(out, "fig5_ladder_levels.png"), dpi=160)
    plt.close(fig)


def fig_scaling(df, out):
    feas = df[df.relaxed_feasible == 1]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    vs = ["ladder", "global", "naive"]
    line_panel(axes[0], feas, "N", "runtime_ms", vs, "median", logy=True)
    style(axes[0], "Median repair time vs chip size", "Chip side N (N x N MCs), 8 droplets", "ms (log)")
    line_panel(axes[1], feas, "N", "success", vs, "mean", pct=True)
    style(axes[1], "Recovery success vs chip size", "Chip side N", "%")
    axes[1].legend(frameon=False, fontsize=8.5)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "fig6_scaling.png"), dpi=160)
    plt.close(fig)


def fig_latency(df, out):
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    vs = ["ladder", "global"]
    feas = df[df.relaxed_feasible == 1]
    line_panel(axes[0], feas, "latency", "success", vs, "mean", pct=True)
    style(axes[0], "Success vs detection latency", "Detection latency (cycles)", "%")
    lad = df[df.variant == "ladder"].groupby("latency")
    axes[1].bar(lad.n_stuck.mean().index, lad.n_stuck.mean().values, color="#257de0", width=0.35,
                label="Stuck droplets / trial")
    axes[1].bar(lad.latency_violations.mean().index + 0.38, lad.latency_violations.mean().values,
                color="#f47230", width=0.35, label="Spacing violations before detection / trial")
    style(axes[1], "What happens before the fault is detected", "Detection latency (cycles)", "mean per trial")
    axes[0].legend(frameon=False, fontsize=8.5)
    axes[1].legend(frameon=False, fontsize=8.5)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "fig7_latency.png"), dpi=160)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", default="results")
    a = ap.parse_args()
    out = a.res
    md = ["# Results summary", "",
          "All numbers are from `experiments.py`; feasible = every droplet can still reach its goal "
          "when alone (no method can succeed otherwise). Paired columns use only trials where every "
          "listed method succeeded.",
          "The project-specific controls are internal heuristics. The separate foundation suite "
          "compares Ladder Repair and global replanning with a MAPF-LNS2-adapted method on matched "
          "synthetic MEDA fault scenarios. This is a domain adaptation, not a reproduction of the "
          "paper's Moving AI benchmark experiments; its published percentages are not transferred. "
          "Elfar et al.'s trained DRL policy and assay instances are not included, and CBS is not "
          "implemented.", ""]

    main_df = load(out, "main")
    if main_df is not None:
        n_trials = main_df.drop_duplicates(["kind", "N", "n", "fault", "trial"]).shape[0]
        n_feas = main_df[main_df.relaxed_feasible == 1].drop_duplicates(["kind", "N", "n", "fault", "trial"]).shape[0]
        md += ["## Main comparison", "",
               f"{n_trials} fault scenarios ({n_feas} feasible); chips 30x30 and 60x60; 4-12 droplets; "
               "random and assay-like traffic; faults injected mid-route on a droplet's future path.", ""]
        for f in ["single2x2", "multi3x3"]:
            tab, npair = method_summary(main_df[main_df.fault == f], METHOD_ORDER)
            md += [f"### Fault: {'one 2x2 cluster' if f=='single2x2' else 'three 3x3 clusters'} "
                   f"(paired columns over {npair} trials)", "", fmt_table(tab), ""]
            tab.to_csv(os.path.join(out, f"table_main_{f}.csv"), index=False)
        # per droplet-count table for ladder vs global
        feas = main_df[main_df.relaxed_feasible == 1]
        g = feas[feas.variant.isin(["ladder", "global", "naive"])].groupby(["fault", "n", "variant"]).agg(
            success=("success", "mean"), runtime=("runtime_ms", "median")).reset_index()
        piv = g.pivot_table(index=["fault", "n"], columns="variant", values=["success", "runtime"])
        rows = []
        for (f, n), r in piv.iterrows():
            rows.append({"Fault": f, "Droplets": n,
                         "Success ladder %": f"{100*r[('success','ladder')]:.0f}",
                         "Success global %": f"{100*r[('success','global')]:.0f}",
                         "Success naive %": f"{100*r[('success','naive')]:.0f}",
                         "Median ms ladder": f"{r[('runtime','ladder')]:.1f}",
                         "Median ms global": f"{r[('runtime','global')]:.1f}"})
        t2 = pd.DataFrame(rows)
        md += ["### By number of droplets", "", fmt_table(t2), ""]
        lv = feas[feas.variant == "ladder"].groupby("fault")["level"].value_counts(normalize=True).unstack().fillna(0)
        lv = (100 * lv).round(1)
        lv.columns = [{0: "failed", 1: "L1", 2: "L2", 3: "L3", 4: "L4"}[c] for c in lv.columns]
        md += ["### Ladder level that resolved the fault (% of feasible trials)", "",
               fmt_table(lv.reset_index()), ""]
        fig_main(main_df, out)
        fig_levels(main_df, out)

    foundation_df = load(out, "foundation")
    if foundation_df is not None:
        variants = ["ladder", "global", "mapf_lns2"]
        scenarios = foundation_df.drop_duplicates(
            ["kind", "N", "n", "fault", "trial"]
        ).shape[0]
        feasible = foundation_df[
            foundation_df.relaxed_feasible == 1
        ].drop_duplicates(["kind", "N", "n", "fault", "trial"]).shape[0]
        md += ["## Foundation-paper baseline: MAPF-LNS2 adaptation", "",
               f"{scenarios} matched fault scenarios ({feasible} feasible), using the same seeds, "
               "initial plans, fault locations, and MEDA validator for all methods.",
               "The adapter uses conflict-focused large-neighborhood replanning followed by "
               "sum-of-costs improvement with prioritized planning. It is not the paper's original "
               "MAPF benchmark implementation.", ""]
        for fault in ["single2x2", "multi3x3"]:
            tab, paired_count = method_summary(
                foundation_df[foundation_df.fault == fault], variants,
            )
            label = "one 2x2 cluster" if fault == "single2x2" else "three 3x3 clusters"
            md += [f"### {label} (paired successful trials: {paired_count})", "", fmt_table(tab), ""]
            tab.to_csv(os.path.join(out, f"table_foundation_{fault}.csv"), index=False)

    sc = load(out, "scaling")
    if sc is not None:
        feas = sc[sc.relaxed_feasible == 1]
        g = feas.groupby(["N", "variant"]).agg(success=("success", "mean"), ms=("runtime_ms", "median"),
                                              rp=("replanned", "mean")).reset_index()
        g["success"] = (100 * g.success).round(1)
        g["ms"] = g.ms.round(1)
        g["rp"] = g.rp.round(2)
        g.columns = ["N", "Method", "Success %", "Median ms", "Droplets replanned"]
        md += ["## Scaling with chip size (8 droplets)", "", fmt_table(g), ""]
        fig_scaling(sc, out)

    ab = load(out, "ablation")
    if ab is not None:
        vs = ["ladder", "ladder_no_closure", "ladder_no_window", "ladder_L1_then_global",
              "ladder_centre_detect", "global"]
        tab, npair = method_summary(ab, vs)
        md += [f"## Ablation (three 3x3 clusters; 30x30/10 and 60x60/12 droplets; paired over {npair})", "",
               fmt_table(tab), "",
               "Centre-MC detection misses droplets that only clip the fault with their edge; those "
               "droplets keep a route over a dead MC, which the validator then rejects (Invalid plans).", ""]

    la = load(out, "latency")
    if la is not None:
        feas = la[la.relaxed_feasible == 1]
        g = feas.groupby(["latency", "variant"]).agg(
            success=("success", "mean"), stuck=("n_stuck", "mean"), viol=("latency_violations", "mean"),
            merged=("merged_during_latency", "mean"), rp=("replanned", "mean")).reset_index()
        g["success"] = (100 * g.success).round(1)
        for c in ["stuck", "viol", "merged", "rp"]:
            g[c] = g[c].round(2)
        g.columns = ["Latency", "Method", "Success %", "Stuck droplets", "Spacing violations",
                     "Merge rate", "Droplets replanned"]
        md += ["## Detection latency (60x60, 10 droplets, one 2x2 cluster)", "", fmt_table(g), ""]
        fig_latency(la, out)

    rf = load(out, "random_faults")
    if rf is not None:
        lad = rf[rf.variant == "ladder"]
        g = lad.groupby("N").agg(trials=("trial", "count"), no_repair=("n_affected", lambda s: (s == 0).mean()),
                                affected=("n_affected", "mean")).reset_index()
        g["no_repair"] = (100 * g.no_repair).round(1)
        g["affected"] = g.affected.round(2)
        g.columns = ["N", "Trials", "Faults needing no repair %", "Mean affected droplets"]
        md += ["## Faults at random locations (three 3x3 clusters)", "",
               "How often a random-location fault touches no planned route at all. Local repair then "
               "does nothing, whereas a reroute-on-every-fault policy would replan the whole chip.", "", fmt_table(g), ""]

    with open(os.path.join(out, "summary.md"), "w") as f:
        f.write("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
