"""Parsing, cleaning and target selection."""
import pandas as pd
import pytest

from src.extract.cryptobench import select_targets
from src.transform.staging import clean_text, dedupe, parse_selection, stage_cryptobench


@pytest.mark.parametrize("token, expected", [
    ("B_12", ("B", 12, "")),
    ("B_60A", ("B", 60, "A")),
    ("A_-3", ("A", -3, "")),
    ("AA_7b", ("AA", 7, "B")),
    ("B12", None),
    ("B_", None),
    ("", None),
])
def test_parse_selection(token, expected):
    assert parse_selection(token) == expected


@pytest.mark.parametrize("value, expected", [(" P10807 ", "P10807"), ("", None), ("?", None),
                                             (".", None), ("NA", None), (None, None), (2.5, "2.5")])
def test_clean_text_turns_placeholders_into_missing(value, expected):
    assert clean_text(value) == expected


def test_select_targets_is_sorted_deterministic_and_splits_multichain_pockets():
    dataset = {"2xyz": [{"apo_chain": "A"}], "1abc": [{"apo_chain": "A-B"}, {"apo_chain": "C"}]}
    assert select_targets(dataset, 0) == [("1abc", ["A", "B", "C"]), ("2xyz", ["A"])]
    assert select_targets(dataset, 1) == [("1abc", ["A", "B", "C"])]


def test_dedupe_counts_removed_rows():
    stats = {}
    df = dedupe(pd.DataFrame({"k": [1, 1, 2], "v": ["a", "a", "b"]}), ["k"], "t", stats)
    assert len(df) == 2 and stats["t"] == {"rows_in": 3, "duplicates_removed": 1, "rows_out": 2}


def test_stage_cryptobench_flags_unparseable_and_removes_duplicate_tokens():
    dataset = {"1ABC": [{
        "holo_pdb_id": "2DEF", "holo_chain": "A", "apo_chain": "A", "ligand": "NAD", "ligand_chain": "A",
        "ligand_index": "300", "uniprot_id": "p12345", "pRMSD": 1.5, "is_main_holo_structure": True,
        "apo_pocket_selection": ["A_10", "A_10", "A_11B", "garbage"],
    }]}
    stats = {}
    pairs, res = stage_cryptobench(dataset, {"1abc": ["A"]}, stats)
    assert pairs.loc[0, "apo_pdb_id"] == "1abc" and pairs.loc[0, "uniprot_id"] == "P12345"
    assert len(res) == 3                                     # duplicate A_10 removed
    assert stats["stg_cryptobench_pocket_residue"]["duplicates_removed"] == 1
    assert res["dq_issue"].notna().sum() == 1                # 'garbage' flagged, not dropped
    assert res.loc[res["selection_token"] == "A_11B", "ins_code"].item() == "B"


def test_same_holo_ligand_on_two_apo_chains_is_two_pairs_and_main_flag_survives_dedupe():
    base = {"holo_pdb_id": "2def", "holo_chain": "A", "ligand": "PLP", "ligand_chain": "A",
            "ligand_index": "600", "uniprot_id": "P1", "pRMSD": 3.6}
    dataset = {"1abc": [
        {**base, "apo_chain": "A", "apo_pocket_selection": ["A_67"], "is_main_holo_structure": False},
        {**base, "apo_chain": "B", "apo_pocket_selection": ["B_67"], "is_main_holo_structure": False},
        {**base, "apo_chain": "A", "apo_pocket_selection": ["A_67"], "is_main_holo_structure": True},  # flag conflict
    ]}
    stats = {}
    pairs, res = stage_cryptobench(dataset, {"1abc": ["A", "B"]}, stats)
    assert sorted(pairs["apo_chains"]) == ["A", "B"]          # regression: chain is part of the pair key
    assert pairs.set_index("apo_chains").loc["A", "is_main_holo"]
    assert stats["stg_cryptobench_pair"]["duplicates_removed"] == 1
    assert sorted(res["selection_token"]) == ["A_67", "B_67"]
