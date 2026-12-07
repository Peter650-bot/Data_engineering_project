"""Write docs/data_tests.md from the test definitions in src/quality/suite.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.quality.suite import stage_a_tests, stage_b_tests  # noqa: E402

lines = ["# Data tests", "",
         "Generated from `src/quality/suite.py` by `scripts/make_test_catalogue.py`. All tests run on every",
         "pipeline run; results are stored in `audit.test_results`, set-aside rows in `audit.quarantine`.", "",
         "Severity: **stop** = the run fails before loading (the warehouse keeps its previous version); "
         "**quarantine** = failing rows are moved to `audit.quarantine` with the reason; **warn** = counted and logged.", ""]
for stage, tests in (("Stage A - integrated tables, before modelling", stage_a_tests()),
                     ("Stage B - star schema, before loading", stage_b_tests())):
    lines += [f"## {stage}", "", "| # | test | kind | table | severity | what it checks |", "|---|---|---|---|---|---|"]
    for i, t in enumerate(tests, 1):
        lines.append(f"| {i} | `{t.name}` | {t.kind} | `{t.table}` | {t.severity} | {t.description} |")
    lines.append("")
n = len(stage_a_tests()) + len(stage_b_tests())
kinds = sorted({t.kind for t in stage_a_tests() + stage_b_tests()})
lines += [f"Total: {n} tests; kinds covered: {', '.join(kinds)}.", ""]
Path(__file__).resolve().parents[1].joinpath("docs", "data_tests.md").write_text("\n".join(lines))
print("\n".join(lines))
