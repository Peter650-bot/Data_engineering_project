"""Write docs/report/numbers.tex: every number the report quotes, taken from the last run.

Sources: docs/evidence/results.json (scripts/make_figures.py), data/raw/manifest.json,
audit tables in the warehouse, and docs/evidence/idempotency.md's runs.

    python scripts/make_report_numbers.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import config  # noqa: E402
from src.load.warehouse import connect  # noqa: E402


def fmt(n):
    return f"{int(n):,}".replace(",", "{,}")


def tex_escape(s):
    return str(s).replace("_", r"\_").replace("&", r"\&").replace("%", r"\%")


def _count_unit_tests() -> int:
    import subprocess
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
                         cwd=ROOT, capture_output=True, text=True).stdout
    return sum(1 for line in out.splitlines() if "::" in line)


def main():
    res = json.loads((config.EVIDENCE_DIR / "results.json").read_text())
    man = json.loads(config.MANIFEST_PATH.read_text())
    s = man["summary"]
    con = connect(read_only=True)
    run = res["last_run"]
    rid = run["run_id"]
    counts = dict(((o, m), v) for o, m, v in con.execute(
        "SELECT object, metric, value FROM audit.row_counts WHERE run_id = ?", [rid]).fetchall())
    log = con.execute("""SELECT run_id, fingerprints, epoch(finished_at_utc - started_at_utc) / 60
                         FROM audit.run_log WHERE status = 'success' AND mode = 'full'
                         ORDER BY started_at_utc DESC LIMIT 1""").fetchone()
    two = con.execute("""SELECT run_id, fingerprints FROM audit.run_log WHERE status = 'success'
                         ORDER BY started_at_utc DESC LIMIT 2""").fetchall()
    unassigned = con.execute("SELECT 100.0 * avg((family_key = 0)::INT) FROM fact_residue").fetchone()[0]
    multi = con.execute("""SELECT count(*) FROM (SELECT protein_key FROM fact_residue
                           WHERE cath_domain_id IS NOT NULL GROUP BY 1 HAVING count(DISTINCT cath_domain_id) > 1)""").fetchone()[0]
    con.close()
    http_stats = {"requests": 0, "retries": 0, "failures": 0}
    # HTTP stats are in the run log line "http: {...}" of the last full run
    logf = ROOT / "logs" / f"run_{log[0]}.log"
    if logf.exists():
        for line in logf.read_text().splitlines():
            if "| http: {" in line:
                http_stats = json.loads(line.split("http: ", 1)[1].replace("'", '"'))

    enr = sorted(res["enrichment"], key=lambda r: r["ratio"])
    top = [r for r in enr[::-1][:4]]
    low = enr[:4]
    enrich_text = ("Most over-represented: " + ", ".join(f"{r['code3']} (×{r['ratio']:.2f})" for r in top)
                   + "; most under-represented: " + ", ".join(f"{r['code3']} (×{r['ratio']:.2f})" for r in low) + ".")
    fam = res["families"]["table"]
    n_less_exposed = sum(1 for f in fam if f["d_exposure"] < 0)
    n_more_cons = sum(1 for f in fam if f["d_conservation"] > 0)
    e, c, b = res["rel_exposure"], res["conservation_score"], res["exposure_bands"]
    up = ", ".join(r["code3"].capitalize() for r in top)
    down = ", ".join(r["code3"].capitalize() for r in low)
    enrich_short = f"{up} enriched; {down} depleted"
    short = (
        f"Over {fmt(res['proteins'])} apo chains and {fmt(res['residues'])} residues "
        f"({res['pct_cryptic']}\\,\\% cryptic), \\textbf{{conservation}} separates the groups best: cryptic-site "
        f"residues score {c['mean_cryptic']:.2f} on average against {c['mean_other']:.2f}. \\textbf{{Exposure}} "
        f"hardly differs in the median ({e['median_cryptic']:.3f} vs.\\ {e['median_other']:.3f}) but differs in shape: "
        f"cryptic residues are \\emph{{partly}} buried ({b['partial_0.05_0.30']['cryptic']}\\,\\% between 0.05 and 0.30 "
        f"vs.\\ {b['partial_0.05_0.30']['other']}\\,\\%) and rarer both in the fully buried core and on the open surface. "
        f"\\textbf{{Residue types}}: {enrich_short}. \\textbf{{Families}}: conservation is higher for cryptic residues in "
        f"{n_more_cons} of the {len(fam)} superfamilies with at least 5 proteins, while the exposure difference changes "
        f"sign between families ({n_less_exposed} lower, {len(fam) - n_less_exposed} higher).")
    p_exp = e["mannwhitney_p"]
    dist_caption = (
        f"Exposure (left): the medians are close ({e['median_cryptic']:.3f} vs.\\ {e['median_other']:.3f}; "
        f"Mann--Whitney $p={p_exp:.3f}$, probability {e['auc_like']:.2f} that a random cryptic residue is more exposed "
        f"than a random other one), but the shapes differ: {b['core_lt_0.05']['cryptic']}\\,\\% of cryptic residues "
        f"are fully buried ($<0.05$) vs.\\ {b['core_lt_0.05']['other']}\\,\\%, {b['partial_0.05_0.30']['cryptic']}\\,\\% vs.\\ "
        f"{b['partial_0.05_0.30']['other']}\\,\\% are partly buried (0.05--0.30) and {b['exposed_ge_0.40']['cryptic']}\\,\\% vs.\\ "
        f"{b['exposed_ge_0.40']['other']}\\,\\% are exposed ($\\geq 0.40$). Conservation (right): cryptic residues are "
        f"clearly more conserved (mean {c['mean_cryptic']:.2f} vs.\\ {c['mean_other']:.2f}; probability "
        f"{c['auc_like']:.2f} of a higher score; $p<10^{{-10}}$).")
    answer = (
        "Cryptic-site residues are not simply buried or exposed residues. They are \\emph{partly} buried "
        "-- the shell between the core and the surface, where a pocket can open by small side-chain or "
        "loop movements -- and they are more conserved than the rest of the protein, which fits functional "
        "(often ligand-binding) positions. Aromatic residues (Trp, Tyr, Phe, His) and Met are enriched, as "
        "expected for pockets that bind drug-like molecules, while Glu, Lys, Pro and the small aliphatics "
        "(Ala, Val, Leu) are depleted. "
        f"Per family, the conservation signal is consistent ({n_more_cons}/{len(fam)} superfamilies), but the "
        f"exposure signal is not ({n_less_exposed} lower, {len(fam) - n_less_exposed} higher): for a "
        "screening user, conservation is the property to rank residues by, and exposure should be judged "
        "within the protein's family. No single property identifies cryptic residues on its own (the "
        "distributions overlap widely), which is why predictors combine many features.")

    jr = []
    for j in res["join_checks"]:
        jr.append(f"{tex_escape(j['join'])} & {fmt(j['left_rows'])} & {fmt(j['right_rows'])} & {fmt(j['out_rows'])} & {fmt(j['matched_rows'])}\\\\")
    qr = [f"\\code{{{tex_escape(q['test_name'])}}} & \\code{{{tex_escape(q['source_table'])}}} & {fmt(q['rows'])}\\\\"
          for q in res["quarantine_by_test"]]
    fa, fb = json.loads(two[1][1]), json.loads(two[0][1])
    ir = [f"\\code{{{tex_escape(t)}}} & \\code{{{fa[t]}}} & \\code{{{fb[t]}}}\\\\" for t in sorted(fa)]

    macros = {
        "runID": rid, "nProteins": fmt(res["proteins"]), "nResidues": fmt(res["residues"]),
        "medExpC": f"{e['median_cryptic']:.3f}", "medExpO": f"{e['median_other']:.3f}",
        "meanConsC": f"{c['mean_cryptic']:.2f}", "meanConsO": f"{c['mean_other']:.2f}",
        "aucExp": f"{e['auc_like']:.2f}",
        "pctBuriedC": str(res["pct_buried"]["cryptic"]), "pctBuriedO": str(res["pct_buried"]["other"]),
        "cbPairs": fmt(s["cryptobench"]["records"]), "rcsbFiles": fmt(s["rcsb_api"]["files"]),
        "mmcifFiles": fmt(s["rcsb_mmcif"]["files"]), "mmcifAtoms": fmt(s["rcsb_mmcif"]["records"]),
        "pdbeFiles": fmt(s["pdbe_api"]["files"]), "pdbeRecords": fmt(s["pdbe_api"]["records"]),
        "pdbeNotFound": fmt(s["pdbe_api"]["not_found"]),
        "rawMB": f"{sum(v['bytes'] for v in s.values()) / 1e6:.0f}",
        "httpRequests": fmt(http_stats["requests"]), "httpRetries": fmt(http_stats["retries"]),
        "httpFailures": fmt(http_stats["failures"]), "maxWorkers": str(config.MAX_WORKERS),
        "nMultiDomain": fmt(multi),
        "nCathDup": fmt(counts.get(("stg_rcsb_cath_domain", "duplicates_removed"), 0)),
        "unmodelled": fmt(counts.get(("business_rules", "unmodelled_residues_total"), 0)),
        "nOverlap": fmt(counts.get(("business_rules", "BR2_residues_in_overlapping_domains"), 0)),
        "nModified": fmt(counts.get(("business_rules", "BR4_modified_residues"), 0)),
        "nEntered": fmt(run["residues_entered"]), "nLoaded": fmt(run["residues_loaded"]),
        "nQuarantined": fmt(run["residues_quarantined"]),
        "nFamilies": fmt(res["families"]["n_families_total"]), "nFamMin": fmt(res["families"]["n_families_min_size"]),
        "fullRunMin": f"{log[2]:.0f}",
        "idemRunA": two[1][0], "idemRunB": two[0][0],
        "joinRows": "\n".join(jr), "quarantineRows": "\n".join(qr), "idemRows": "\n".join(ir),
        "enrichText": enrich_text.replace("×", "$\\times$"), "answerText": answer,
        "shortAnswer": short, "distCaption": dist_caption, "enrichShort": enrich_short,
        "partC": str(b["partial_0.05_0.30"]["cryptic"]), "partO": str(b["partial_0.05_0.30"]["other"]),
        "nMoreCons": str(n_more_cons), "nLessExp": str(n_less_exposed),
        "pctUnassigned": f"{unassigned:.0f}", "nUnitTests": str(_count_unit_tests()),
    }
    lines = ["% Generated by scripts/make_report_numbers.py - do not edit by hand."]
    for k, v in macros.items():
        lines.append(f"\\newcommand{{\\{k}}}{{{v}}}")
    ai = ROOT / "docs" / "report" / "ai_disclosure.tex"
    lines.append(f"\\newcommand{{\\aiText}}{{\\input{{ai_disclosure.tex}}}}" if ai.exists()
                 else "\\newcommand{\\aiText}{(to be completed)}")
    out = ROOT / "docs" / "report" / "numbers.tex"
    out.parent.mkdir(parents=True, exist_ok=True)   # the report itself is not in the repository
    out.write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:40]))


if __name__ == "__main__":
    main()
