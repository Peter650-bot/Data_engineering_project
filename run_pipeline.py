"""One command for the whole pipeline: extract -> stage -> integrate -> test -> load.

    python run_pipeline.py                     # full run, all 1,107 CryptoBench apo structures
    python run_pipeline.py --n-proteins 60     # the first 60 (sorted by PDB id)
    python run_pipeline.py --skip-extract      # re-use the raw layer already on disk

Every run writes logs/run_<run_id>.log and a row in audit.run_log. Re-running
is safe: raw files are overwritten in place, staging is rewritten, and the
warehouse is rebuilt in one transaction with deterministic keys, so a second
run on the same raw data yields identical tables (compare the fingerprints).
Exit code: 0 on success, 1 if a stop-severity data test failed, 2 on error.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone

import pandas as pd

from src import config
from src.common.logging_setup import setup_logging
from src.common.raw_store import load_manifest
from src.extract.run import run_extraction
from src.load import warehouse
from src.load.model import build_star
from src.quality.framework import DataTestStop, Quarantine, raise_on_stop, run_tests
from src.quality.suite import stage_a_tests, stage_b_tests
from src.transform.integrate import integrate
from src.transform.profile import write_profiles, write_samples
from src.transform.staging import build_staging

log = logging.getLogger("pipeline")


def row_counts_frame(manifest: dict, staging_stats: dict, integrated: dict, star: dict,
                     quarantine: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for source, s in manifest["summary"].items():
        for metric in ("files", "records", "not_found", "failed"):
            rows.append(("1_extract", source, metric, s[metric]))
    for table, s in staging_stats.items():
        if table.startswith("_"):
            continue
        for metric, v in s.items():
            rows.append(("2_staging", table, metric, v))
    for k, v in integrated["rule_stats"].items():
        rows.append(("3_integrate", "business_rules", k, v))
    recon = star["row_reconciliation"].iloc[0]
    rows += [("4_quality", "int_residue", "entered", int(recon["entered"])),
             ("4_quality", "int_residue", "quarantined", int(recon["quarantined"])),
             ("4_quality", "quarantine", "rows_total", len(quarantine))]
    for (src_table, test), n in quarantine.groupby(["source_table", "test_name"]).size().items():
        rows.append(("4_quality", src_table, f"quarantined_by:{test}", int(n)))
    for t in warehouse.STAR_TABLES:
        rows.append(("5_load", t, "rows", len(star[t])))
    return pd.DataFrame(rows, columns=["stage", "object", "metric", "value"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n-proteins", type=int, default=config.DEFAULT_N_PROTEINS,
                    help="number of CryptoBench apo structures (0 = all)")
    ap.add_argument("--skip-extract", action="store_true", help="re-use data/raw instead of downloading")
    args = ap.parse_args(argv)

    started = datetime.now(timezone.utc)
    run_id = started.strftime("%Y%m%dT%H%M%SZ")
    log_path = setup_logging(run_id)
    mode = "skip-extract" if args.skip_extract else "full"
    log.info("run %s started (mode=%s, n_proteins=%s)", run_id, mode, args.n_proteins or "all")
    t0 = time.time()
    run_row = {"run_id": run_id, "started_at_utc": started.replace(tzinfo=None), "finished_at_utc": None,
               "status": "running", "mode": mode, "n_proteins_requested": args.n_proteins, "n_targets": None,
               "residues_entered": None, "residues_loaded": None, "residues_quarantined": None,
               "quarantine_rows": None, "fingerprints": None, "log_file": str(log_path.relative_to(config.ROOT)),
               "error": None}
    con = None
    exit_code = 0
    try:
        # 1. Extract ---------------------------------------------------------
        if not args.skip_extract:
            log.info("== 1/5 extract")
            run_extraction(run_id, args.n_proteins)
        manifest = load_manifest()
        run_row["n_targets"] = len(manifest["params"]["targets"])
        if args.skip_extract and args.n_proteins and args.n_proteins != manifest["params"]["n_proteins_requested"]:
            log.warning("--n-proteins ignored with --skip-extract: the raw layer holds %d targets", run_row["n_targets"])

        # 2. Transform: staging ---------------------------------------------
        log.info("== 2/5 staging")
        tables, staging_stats = build_staging(manifest=manifest)
        write_profiles(tables, config.EVIDENCE_DIR)
        write_samples(tables, config.EVIDENCE_DIR / "samples")

        # 3. Transform: integration (joins + business rules) -----------------
        log.info("== 3/5 integrate")
        integrated = integrate(tables)

        # 4. Data tests (stage A) + quarantine --------------------------------
        log.info("== 4/5 data tests")
        test_tables = {
            "int_residue": integrated["residues"], "int_protein": integrated["proteins"],
            "int_label": integrated["labels"], "int_unmatched_labels": integrated["unmatched_labels"],
            "int_missing_chains": integrated["missing_chains"], "int_family_overlap": integrated["family_overlap"],
            **tables,
        }
        quarantine = Quarantine()
        results_a = run_tests(stage_a_tests(), test_tables, quarantine)
        q = quarantine.frame()
        star = build_star(integrated, q, tables["stg_rcsb_cath_domain"])
        results_b = run_tests(stage_b_tests(), star)
        results = pd.DataFrame([{"stage": "A_integrated", **asdict(r)} for r in results_a]
                               + [{"stage": "B_star_schema", **asdict(r)} for r in results_b])
        results = results.rename(columns={"table": "table_name"})
        counts = row_counts_frame(manifest, staging_stats, integrated, star, q)
        joins = pd.DataFrame(integrated["join_checks"])

        con = warehouse.connect()
        warehouse.write_audit(con, run_id, test_results=results, row_counts=counts, join_checks=joins)
        raise_on_stop(results_a + results_b)

        # 5. Load -------------------------------------------------------------
        log.info("== 5/5 load")
        warehouse.load_star(con, star)
        warehouse.write_audit(con, run_id, quarantine=q)   # in step with the star it explains
        fps = warehouse.fingerprints(con)
        recon = star["row_reconciliation"].iloc[0]
        run_row.update(status="success", residues_entered=int(recon["entered"]),
                       residues_loaded=int(recon["loaded"]), residues_quarantined=int(recon["quarantined"]),
                       quarantine_rows=len(q), fingerprints=fps)
        log.info("ROWS  entered=%d  loaded=%d  quarantined=%d  (quarantine table: %d rows, %d tests)",
                 recon["entered"], recon["loaded"], recon["quarantined"], len(q), q["test_name"].nunique())
        log.info("fingerprints %s", json.dumps(fps, sort_keys=True))
    except DataTestStop as exc:
        log.error("STOPPED: %s; the warehouse keeps its previous version", exc)
        run_row.update(status="stopped", error=str(exc))
        exit_code = 1
    except Exception as exc:
        log.exception("FAILED: %s", exc)
        run_row.update(status="failed", error=f"{type(exc).__name__}: {exc}")
        exit_code = 2
    finally:
        run_row["finished_at_utc"] = datetime.now(timezone.utc).replace(tzinfo=None)
        try:
            con = con or warehouse.connect()
            warehouse.write_run_log(con, run_row)
            con.close()
        except Exception:
            log.exception("could not write audit.run_log")
        summary = {k: (str(v) if isinstance(v, datetime) else v) for k, v in run_row.items()}
        config.EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        (config.EVIDENCE_DIR / "last_run_summary.json").write_text(json.dumps(summary, indent=1, default=str))
        log.info("run %s %s in %.1fs; log: %s", run_id, run_row["status"], time.time() - t0, log_path)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
