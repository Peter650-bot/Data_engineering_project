"""The data-test framework: severities and quarantine."""
import json

import pandas as pd
import pytest

from src.quality.framework import DataTest, DataTestStop, Quarantine, raise_on_stop, run_tests


def _negative(t):
    df = t["x"]
    bad = df[df["v"] < 0].copy()
    bad["reason"] = "v is negative: " + bad["v"].astype(str)
    return bad


TABLES = {"x": pd.DataFrame({"id": [1, 2, 3], "v": [5, -1, -2]})}


def test_quarantine_sets_rows_aside_with_reason():
    q = Quarantine()
    res = run_tests([DataTest("v_positive", "range", "x", "quarantine", "v >= 0", _negative, ["id"])], TABLES, q)
    assert res[0].status == "fail" and res[0].rows_failed == 2 and res[0].rows_tested == 3
    f = q.frame()
    assert f["record_key"].tolist() == ["2", "3"]
    assert f.loc[0, "reason"] == "v is negative: -1"
    assert json.loads(f.loc[0, "record"]) == {"id": 2, "v": -1}


def test_warn_does_not_quarantine_and_stop_raises_after_all_tests_ran():
    q = Quarantine()
    tests = [DataTest("w", "range", "x", "warn", "v >= 0", _negative, ["id"]),
             DataTest("s", "range", "x", "stop", "v >= 0", _negative, ["id"]),
             DataTest("after", "row_count", "x", "warn", "rows", lambda t: t["x"].iloc[0:0], [])]
    res = run_tests(tests, TABLES, q)
    assert len(res) == 3 and q.frame().empty
    with pytest.raises(DataTestStop, match="s \\(2 rows\\)"):
        raise_on_stop(res)


def test_unknown_severity_is_rejected():
    with pytest.raises(ValueError):
        DataTest("t", "range", "x", "ignore", "", _negative)
