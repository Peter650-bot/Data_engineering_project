"""Report figures (docs/figures/*.png) and headline numbers (docs/evidence/results.json).

Reads only the warehouse, with the same queries and rules as the dashboard.

    python scripts/make_figures.py
"""
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from scipy.stats import mannwhitneyu  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dashboard.app import CRYPTIC, NEG, OTHER, POS, enrichment, family_table, load_data  # noqa: E402
from src import config  # noqa: E402
from src.load.warehouse import connect  # noqa: E402

FIG = ROOT / "docs" / "figures"
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": TEXT2, "xtick.color": TEXT2,
                     "ytick.color": TEXT2, "axes.titlesize": 10, "axes.titleweight": "bold",
                     "axes.titlelocation": "left", "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "axes.axisbelow": True})


def save(fig, name):
    fig.savefig(FIG / name, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    df, quarantine, last_run = load_data()
    c, o = df[df["is_cryptic"]], df[~df["is_cryptic"]]
    out = {"proteins": int(df["protein_key"].nunique()), "residues": int(len(df)),
           "cryptic_residues": int(len(c)), "pct_cryptic": round(100 * len(c) / len(df), 2)}
    for m in ("rel_exposure", "conservation_score"):
        u = mannwhitneyu(c[m], o[m])
        out[m] = {"median_cryptic": round(float(c[m].median()), 3), "median_other": round(float(o[m].median()), 3),
                  "mean_cryptic": round(float(c[m].mean()), 3), "mean_other": round(float(o[m].mean()), 3),
                  "mannwhitney_p": float(u.pvalue),
                  "auc_like": round(float(u.statistic / (len(c) * len(o))), 3)}
    def share(d, lo, hi):
        return round(100 * ((d["rel_exposure"] >= lo) & (d["rel_exposure"] < hi)).mean(), 1)
    out["exposure_bands"] = {"core_lt_0.05": {"cryptic": share(c, 0, 0.05), "other": share(o, 0, 0.05)},
                             "partial_0.05_0.30": {"cryptic": share(c, 0.05, 0.30), "other": share(o, 0.05, 0.30)},
                             "exposed_ge_0.40": {"cryptic": share(c, 0.40, 9), "other": share(o, 0.40, 9)}}
    # distributions as data (used by the PowerPoint charts in docs/slides/make_slides.js)
    edges = [round(x, 2) for x in np.arange(0, 0.85, 0.05)] + [np.inf]
    labels = [f"{a:.2f}" for a in edges[:-2]] + ["0.80+"]
    out["exposure_hist"] = {"labels": labels, **{
        g: [round(100 * ((d["rel_exposure"] >= a) & (d["rel_exposure"] < b)).mean(), 2)
            for a, b in zip(edges[:-1], edges[1:])] for g, d in (("cryptic", c), ("other", o))}}
    sc = [0, 1, 2, 3, 4]
    out["conservation_dist"] = {"labels": [str(v) for v in sc] + ["5+"], **{
        g: [round(100 * (d["conservation_score"].round() == v).mean(), 2) for v in sc]
           + [round(100 * (d["conservation_score"].round() >= 5).mean(), 2)]
        for g, d in (("cryptic", c), ("other", o))}}
    out["pct_buried"] = {"cryptic": round(100 * (c["exposure_class"] == "buried").mean(), 1),
                         "other": round(100 * (o["exposure_class"] == "buried").mean(), 1)}

    # 1 exposure
    fig, ax = plt.subplots(figsize=(6.2, 3.2))
    bins = np.arange(0, 1.55, 0.05)
    for grp, col, d in (("Cryptic", CRYPTIC, c), ("Other", OTHER, o)):
        w = np.full(len(d), 100 / max(len(d), 1))
        ax.hist(d["rel_exposure"], bins=bins, weights=w, histtype="step", lw=2, color=col,
                label=f"{grp} (median {d['rel_exposure'].median():.2f}, n={len(d):,})")
        ax.axvline(d["rel_exposure"].median(), color=col, ls=":", lw=1.5)
    ax.axvline(config.BURIED_RSA_THRESHOLD, color=TEXT2, lw=0.8)
    ax.set(xlabel="relative solvent exposure", ylabel="% of residues in group",
           title="Relative solvent exposure: cryptic vs other residues")
    ax.legend(frameon=False)
    save(fig, "exposure.png")

    # 2 conservation
    fig, ax = plt.subplots(figsize=(6.2, 3.0))
    s = np.arange(10)
    for i, (grp, col, d) in enumerate((("Cryptic", CRYPTIC, c), ("Other", OTHER, o))):
        pct = 100 * d["conservation_score"].round().value_counts().reindex(s, fill_value=0) / len(d)
        ax.bar(s + (i - 0.5) * 0.4, pct, width=0.38, color=col,
               label=f"{grp} (mean {d['conservation_score'].mean():.2f})")
    ax.set(xticks=s, xlabel="PDBe conservation score (0 variable – 9 conserved)", ylabel="% of residues in group",
           title="Conservation: cryptic vs other residues")
    ax.legend(frameon=False)
    save(fig, "conservation.png")

    # 3 enrichment
    e = enrichment(df)
    out["enrichment"] = e[["code3", "n_cryptic", "n_other", "ratio"]].round(3).to_dict("records")
    fig, ax = plt.subplots(figsize=(5.2, 4.6))
    ax.barh(e["code3"], e["log2_ratio"], color=[POS if v >= 0 else NEG for v in e["log2_ratio"]], height=0.7)
    ax.axvline(0, color=TEXT2, lw=0.8)
    ax.grid(axis="y", visible=False)
    ax.set(xlabel="log2(share among cryptic / share among other)", title="Residue-type enrichment in cryptic sites")
    save(fig, "enrichment.png")

    # 4 families
    ft = family_table(df, config.MIN_PROTEINS_PER_FAMILY).sort_values("d_exposure")
    out["families"] = {"n_families_total": int(df.loc[df["superfamily_id"] != config.UNASSIGNED_FAMILY, "superfamily_id"].nunique()),
                       "n_families_min_size": int(len(ft)),
                       "min_proteins": config.MIN_PROTEINS_PER_FAMILY,
                       "table": ft.to_dict("records")}
    if len(ft):
        h = 0.17 * len(ft) + 1.0
        fig, axes = plt.subplots(1, 2, figsize=(9.5, h), sharey=True, gridspec_kw={"wspace": 0.06})
        names = [f"{str(n)[:34]} ({sf}) n={p}" for n, sf, p in
                 zip(ft["superfamily_name"], ft["superfamily_id"], ft["n_proteins"])]
        for ax, col, lab in ((axes[0], "d_exposure", "Δ median rel. exposure"),
                             (axes[1], "d_conservation", "Δ mean conservation")):
            ax.scatter(ft[col], names, s=22, c=[POS if v >= 0 else NEG for v in ft[col]], edgecolors="white",
                       linewidths=0.8, zorder=3)
            ax.axvline(0, color=TEXT2, lw=0.8)
            ax.set(xlabel=lab)
            ax.grid(axis="y", visible=False)
            ax.tick_params(axis="y", labelsize=6.5)
            ax.set_ylim(-0.8, len(ft) - 0.2)
        fig.suptitle(f"Per-family difference, cryptic − other ({len(ft)} CATH superfamilies with "
                     f"≥ {config.MIN_PROTEINS_PER_FAMILY} proteins; n = proteins)",
                     x=0.01, y=1 - 0.05 / h, ha="left", va="top", fontweight="bold", fontsize=9.5)
        fig.subplots_adjust(top=1 - 0.45 / h)
        save(fig, "families.png")

        # 4b compact summary: one point per family (report and slides)
        fig, ax = plt.subplots(figsize=(6.2, 3.6))
        ax.axvline(0, color=TEXT2, lw=0.8)
        ax.axhline(0, color=TEXT2, lw=0.8)
        ax.scatter(ft["d_exposure"], ft["d_conservation"], s=12 + 2.2 * ft["n_proteins"], color=CRYPTIC,
                   alpha=0.75, edgecolors="white", linewidths=1.0, zorder=3)
        q = {"cons_up": int((ft["d_conservation"] > 0).sum()), "exp_down": int((ft["d_exposure"] < 0).sum())}
        ax.set(xlabel="Δ median relative exposure (cryptic − other)",
               ylabel="Δ mean conservation\n(cryptic − other)",
               title=f"{len(ft)} superfamilies: conservation higher in {q['cons_up']}, "
                     f"exposure lower in {q['exp_down']}")
        ax.text(0.99, 0.02, "point size = proteins in family", transform=ax.transAxes, ha="right",
                fontsize=7, color=TEXT2)
        save(fig, "families_summary.png")

    # 5 row flow
    con = connect(read_only=True)
    out["last_run"] = con.execute("""SELECT run_id, residues_entered, residues_loaded, residues_quarantined,
                                     quarantine_rows FROM audit.run_log WHERE status='success'
                                     ORDER BY started_at_utc DESC LIMIT 1""").df().to_dict("records")[0]
    out["quarantine_by_test"] = quarantine[["test_name", "source_table", "rows"]].to_dict("records")
    out["join_checks"] = con.execute("""SELECT "join", left_rows, right_rows, out_rows, matched_rows, unmatched_rows
                                       FROM audit.join_checks WHERE run_id = ? ORDER BY "join" """,
                                     [out["last_run"]["run_id"]]).df().to_dict("records")
    out["dim_counts"] = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                         for t in ("fact_residue", "dim_protein", "dim_residue_type", "dim_family")}
    con.close()
    (ROOT / "docs" / "evidence" / "results.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps({k: v for k, v in out.items() if k not in ("enrichment", "families", "join_checks")},
                     indent=1, default=str))


if __name__ == "__main__":
    main()
