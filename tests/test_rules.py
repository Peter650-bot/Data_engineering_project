"""Business rules and join safety."""
import pandas as pd
import pytest

from src import config
from src.transform.integrate import (JoinError, assign_family, build_labels, checked_left_join,
                                     is_cryptic_rule)


def _pocket(rows):
    return pd.DataFrame(rows, columns=["pair_id", "apo_pdb_id", "auth_chain", "auth_seq_id", "ins_code", "dq_issue"])


def test_label_is_the_union_of_holo_partners():
    pocket = _pocket([
        ("p1", "1abc", "A", 10, "", None), ("p1", "1abc", "A", 11, "", None),
        ("p2", "1abc", "A", 11, "", None), ("p2", "1abc", "A", 12, "", None),
        ("p3", "1abc", "A", 99, "", "unparseable residue selection"),
    ])
    pairs = pd.DataFrame({"pair_id": ["p1", "p2", "p3"], "apo_pdb_id": "1abc", "apo_chains": ["A", "A", "A"]})
    labels, partners = build_labels(pocket, pairs)
    got = dict(zip(labels["auth_seq_id"], labels["n_partners_marking"]))
    assert got == {10: 1, 11: 2, 12: 1}                     # 99 was flagged: not a label
    assert partners["n_holo_partners"].item() == 3
    assert is_cryptic_rule(pd.Series([0, 1, 2, None])).tolist() == [False, True, True, False]


def _residues(seq_ids):
    return pd.DataFrame({"pdb_id": "1abc", "auth_chain": "A", "auth_seq_id": seq_ids, "ins_code": "",
                         "label_seq_id": pd.array(seq_ids, dtype="Int64")})


def _domains(rows):
    return pd.DataFrame(rows, columns=["pdb_id", "auth_chain", "domain_id", "segment_no", "superfamily_id",
                                       "beg_seq_id", "end_seq_id"])


def test_family_comes_from_the_domain_range_and_overlaps_keep_lowest_domain():
    res = _residues([5, 50, 150, 300])
    dom = _domains([("1abc", "A", "1abcA02", 1, "2.40.10.10", 100, 200),
                    ("1abc", "A", "1abcA01", 1, "3.40.50.720", 1, 120)])   # 100-120 overlap
    fam, overlaps, stats = assign_family(res, dom)
    got = dict(zip(fam["auth_seq_id"], fam["superfamily_id"]))
    assert got == {5: "3.40.50.720", 50: "3.40.50.720", 150: "2.40.10.10"}   # 300: no domain
    assert stats["residues_in_overlapping_domains"] == 0
    fam2, overlaps2, stats2 = assign_family(_residues([110]), dom)
    assert fam2["domain_id"].item() == "1abcA01" and stats2["residues_in_overlapping_domains"] == 1
    assert overlaps2["domain_ids"].item() == "1abcA01,1abcA02"


def test_checked_left_join_keeps_row_count_and_refuses_to_multiply():
    left = pd.DataFrame({"k": [1, 2, 3]})
    checks = []
    out = checked_left_join(left, pd.DataFrame({"k": [1, 2], "v": ["a", "b"]}), name="ok", left_on=["k"], checks=checks)
    assert len(out) == 3 and checks[0].matched_rows == 2 and checks[0].unmatched_rows == 1
    with pytest.raises(JoinError):
        checked_left_join(left, pd.DataFrame({"k": [1, 1], "v": ["a", "b"]}), name="dup", left_on=["k"], checks=checks)


def test_family_size_rule_constant_is_documented_value():
    assert config.MIN_PROTEINS_PER_FAMILY == 5 and config.MIN_LABEL_MATCH_RATE == 0.80
