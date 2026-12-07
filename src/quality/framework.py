"""A small data-test framework: tests with a severity, and a quarantine.

A test looks at a table and returns the failing rows. Its severity says what
happens to them:
  stop        the run fails before anything is loaded (the warehouse keeps the
              previous good version);
  quarantine  the failing rows are moved to the quarantine table with the test
              name and the reason, and do not reach the fact table;
  warn        the failures are counted and logged, the rows stay.
Nothing is ever silently deleted: every row that leaves the flow is in the
quarantine table, and the run checks that entered = loaded + quarantined.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

import pandas as pd

log = logging.getLogger(__name__)

SEVERITIES = ("stop", "quarantine", "warn")


class DataTestStop(RuntimeError):
    """Raised when a test with severity 'stop' fails."""


@dataclass
class DataTest:
    name: str
    kind: str              # not_null | unique | accepted_values | range | relationship | row_count | rule
    table: str             # the table the test reads
    severity: str
    description: str
    check: Callable[[Dict[str, pd.DataFrame]], pd.DataFrame]   # returns failing rows (+ 'reason')
    key: List[str] = field(default_factory=list)                # columns that identify a failing row

    def __post_init__(self):
        if self.severity not in SEVERITIES:
            raise ValueError(f"unknown severity {self.severity!r}")


@dataclass
class TestResult:
    name: str
    kind: str
    table: str
    severity: str
    rows_tested: int
    rows_failed: int
    status: str            # pass | fail
    description: str


class Quarantine:
    """Collects set-aside rows: one row per (record, test), with the reason."""

    COLUMNS = ["test_name", "severity", "source_table", "record_key", "reason", "record"]

    def __init__(self):
        self._rows: List[dict] = []

    def add(self, test: DataTest, failing: pd.DataFrame) -> None:
        for rec in failing.to_dict(orient="records"):
            reason = rec.pop("reason", None) or test.description
            key = "|".join(str(rec.get(k, "")) for k in test.key)
            self._rows.append({
                "test_name": test.name, "severity": test.severity, "source_table": test.table,
                "record_key": key, "reason": reason,
                "record": json.dumps({k: _jsonable(v) for k, v in rec.items()}, sort_keys=True),
            })

    def frame(self) -> pd.DataFrame:
        df = pd.DataFrame(self._rows, columns=self.COLUMNS)
        return df.sort_values(["source_table", "test_name", "record_key"]).reset_index(drop=True)


def _jsonable(v):
    if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NA:
        return None
    if hasattr(v, "item"):
        return v.item()
    return v if isinstance(v, (str, int, float, bool)) else str(v)


def run_tests(tests: List[DataTest], tables: Dict[str, pd.DataFrame],
              quarantine: Optional[Quarantine] = None) -> List[TestResult]:
    """Run every test; quarantine or warn as its severity says.

    A failed 'stop' test does not raise here: all tests run and are recorded
    first, so the log and audit.test_results show everything that is wrong.
    The caller then calls `raise_on_stop`.
    """
    results = []
    for t in tests:
        failing = t.check(tables)
        n_failed = int(len(failing))
        status = "pass" if n_failed == 0 else "fail"
        results.append(TestResult(t.name, t.kind, t.table, t.severity, int(len(tables[t.table])),
                                  n_failed, status, t.description))
        level = logging.INFO if status == "pass" else (logging.ERROR if t.severity == "stop" else logging.WARNING)
        log.log(level, "test %-40s %-10s %-4s failed=%d/%d", t.name, t.severity, status, n_failed, len(tables[t.table]))
        if n_failed and t.severity == "quarantine" and quarantine is not None:
            quarantine.add(t, failing)
    return results


def raise_on_stop(results: List[TestResult]) -> None:
    stops = [f"{r.name} ({r.rows_failed} rows)" for r in results if r.severity == "stop" and r.status == "fail"]
    if stops:
        raise DataTestStop("stop-severity tests failed: " + ", ".join(stops))
