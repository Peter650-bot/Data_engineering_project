"""Idempotent loading into DuckDB.

The star schema is rebuilt inside ONE transaction: drop, create from
schema.sql, insert in key order, commit. Either the whole new version is
visible or (on any error) the previous one is kept. Because the surrogate
keys are deterministic, two runs on the same raw data produce identical
tables; `fingerprints` proves it (row count + order-independent hash of every
row), and each run stores its fingerprints in audit.run_log.

Audit schema (written on every run):
  audit.quarantine    the rows set aside by the current run (replaced each run)
  audit.test_results  one row per data test per run (history)
  audit.row_counts    entered / staged / joined / loaded counts per run (history)
  audit.join_checks   before/after row counts of every join per run (history)
  audit.run_log       one row per run: start, end, status, rows, fingerprints
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Dict, Optional

import duckdb
import pandas as pd

from src import config

log = logging.getLogger(__name__)

SCHEMA_SQL = Path(__file__).with_name("schema.sql")
STAR_TABLES = ["fact_residue", "dim_protein", "dim_residue_type", "dim_family"]   # drop order
STAR_KEYS = {"fact_residue": "residue_key", "dim_protein": "protein_key",
             "dim_residue_type": "residue_type_key", "dim_family": "family_key"}

AUDIT_DDL = """
CREATE SCHEMA IF NOT EXISTS audit;
CREATE TABLE IF NOT EXISTS audit.quarantine (
    run_id VARCHAR, test_name VARCHAR, severity VARCHAR, source_table VARCHAR,
    record_key VARCHAR, reason VARCHAR, record VARCHAR);
CREATE TABLE IF NOT EXISTS audit.test_results (
    run_id VARCHAR, stage VARCHAR, name VARCHAR, kind VARCHAR, table_name VARCHAR, severity VARCHAR,
    rows_tested BIGINT, rows_failed BIGINT, status VARCHAR, description VARCHAR);
CREATE TABLE IF NOT EXISTS audit.row_counts (
    run_id VARCHAR, stage VARCHAR, object VARCHAR, metric VARCHAR, value BIGINT);
CREATE TABLE IF NOT EXISTS audit.join_checks (
    run_id VARCHAR, "join" VARCHAR, left_rows BIGINT, right_rows BIGINT, out_rows BIGINT,
    matched_rows BIGINT, unmatched_rows BIGINT);
CREATE TABLE IF NOT EXISTS audit.run_log (
    run_id VARCHAR PRIMARY KEY, started_at_utc TIMESTAMP, finished_at_utc TIMESTAMP, status VARCHAR,
    mode VARCHAR, n_proteins_requested INTEGER, n_targets INTEGER,
    residues_entered BIGINT, residues_loaded BIGINT, residues_quarantined BIGINT,
    quarantine_rows BIGINT, fingerprints VARCHAR, log_file VARCHAR, error VARCHAR);
"""


def connect(path: Path = config.WAREHOUSE_PATH, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(path), read_only=read_only)


def _insert(con, table: str, df: pd.DataFrame) -> None:
    cols = [r[0] for r in con.execute(f"SELECT * FROM {table} LIMIT 0").description]
    con.register("_df", df[cols])
    con.execute(f"INSERT INTO {table} SELECT * FROM _df")
    con.unregister("_df")


def load_star(con, star: Dict[str, pd.DataFrame]) -> None:
    con.execute("BEGIN TRANSACTION")
    try:
        for t in STAR_TABLES:
            con.execute(f"DROP TABLE IF EXISTS {t}")
        con.execute(SCHEMA_SQL.read_text())
        for t in reversed(STAR_TABLES):  # dimensions first, then the fact
            _insert(con, t, star[t].sort_values(STAR_KEYS[t]))
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    for t in STAR_TABLES:
        log.info("loaded %-18s %8d rows", t, con.execute(f"SELECT count(*) FROM {t}").fetchone()[0])


def fingerprints(con) -> Dict[str, str]:
    """Row count + order-independent hash of all rows, per star table."""
    out = {}
    for t in sorted(STAR_TABLES):
        n, h = con.execute(f"SELECT count(*), bit_xor(hash(x)) FROM {t} AS x").fetchone()
        out[t] = f"{n}:{h}"
    return out


def write_audit(con, run_id: str, *, quarantine: Optional[pd.DataFrame] = None,
                test_results: Optional[pd.DataFrame] = None, row_counts: Optional[pd.DataFrame] = None,
                join_checks: Optional[pd.DataFrame] = None) -> None:
    con.execute(AUDIT_DDL)
    con.execute("BEGIN TRANSACTION")
    try:
        if quarantine is not None:
            con.execute("DELETE FROM audit.quarantine")      # current state only
            _insert(con, "audit.quarantine", quarantine.assign(run_id=run_id))
        for table, df in (("audit.test_results", test_results), ("audit.row_counts", row_counts),
                          ("audit.join_checks", join_checks)):
            if df is not None:
                con.execute(f"DELETE FROM {table} WHERE run_id = ?", [run_id])
                if len(df):
                    _insert(con, table, df.assign(run_id=run_id))
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def write_run_log(con, row: dict) -> None:
    con.execute(AUDIT_DDL)
    con.execute("DELETE FROM audit.run_log WHERE run_id = ?", [row["run_id"]])
    df = pd.DataFrame([row])
    df["fingerprints"] = df["fingerprints"].map(lambda v: json.dumps(v, sort_keys=True) if v else None)
    _insert(con, "audit.run_log", df)
