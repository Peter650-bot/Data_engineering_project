"""Star-schema building and idempotent loading."""
import pandas as pd
import pytest

from src import config
from src.load import warehouse
from src.load.model import build_star


def _integrated():
    res = pd.DataFrame({
        "pdb_id": ["1abc"] * 4, "auth_chain": ["A"] * 4, "auth_seq_id": [1, 2, 3, 4], "ins_code": [""] * 4,
        "label_seq_id": pd.array([1, 2, 3, 4], dtype="Int64"), "resname_observed": ["ALA", "MSE", "GLY", "UNK"],
        "resname": ["ALA", "MET", "GLY", None], "is_modified": [False, True, False, False],
        "domain_id": ["1abcA01", "1abcA01", None, None],
        "superfamily_id": ["3.40.50.720", "3.40.50.720", config.UNASSIGNED_FAMILY, config.UNASSIGNED_FAMILY],
        "is_cryptic": [True, False, False, False], "n_partners_marking": [2, 0, 0, 0],
        "label_support": [1.0, 0, 0, 0], "sasa_a2": [60.0, 10.0, 104.0, 50.0],
        "rel_exposure": [0.465, 0.045, 1.0, None], "exposure_class": ["exposed", "buried", "exposed", None],
        "conservation_score": [3.0, 1.0, 0.0, 2.0],
    })
    prot = pd.DataFrame({"pdb_id": ["1abc"], "auth_chain": ["A"], "entity_id": ["1"], "asym_id": ["A"],
                         "uniprot_id": ["P1"], "title": ["T"], "organism": ["E. coli"], "method": ["X-RAY DIFFRACTION"],
                         "resolution_a": [1.8], "release_date": [pd.Timestamp("2001-01-01").date()],
                         "pfam_id": [None], "pfam_name": [None], "seq_length": [5], "n_observed_residues": [4],
                         "n_unmodelled_residues": [1], "n_holo_partners": [2], "n_labelled_residues": [1],
                         "label_match_rate": [1.0]})
    return {"residues": res, "proteins": prot}


DOMAINS = pd.DataFrame([{"superfamily_id": "3.40.50.720", "superfamily_name": "Rossmann", "class_id": "3",
                         "class_name": "Alpha Beta", "architecture_id": "3.40", "architecture_name": "3-Layer",
                         "topology_id": "3.40.50", "topology_name": "Rossmann fold"}])
QUARANTINE = pd.DataFrame([{"test_name": "residue_type_accepted", "severity": "quarantine",
                            "source_table": "int_residue", "record_key": "1abc|A|4|", "reason": "UNK", "record": "{}"}])


def test_star_excludes_quarantined_rows_and_reconciles():
    star = build_star(_integrated(), QUARANTINE, DOMAINS)
    f = star["fact_residue"]
    assert f["auth_seq_id"].tolist() == [1, 2, 3]
    assert f["residue_key"].tolist() == [1, 2, 3]
    assert set(star["dim_family"]["superfamily_id"]) == {config.UNASSIGNED_FAMILY, "3.40.50.720"}
    assert star["row_reconciliation"].iloc[0].to_dict() == {"entered": 4, "loaded": 3, "quarantined": 1}
    met = star["dim_residue_type"].set_index("code3").loc["MET", "residue_type_key"]
    assert f.loc[f["auth_seq_id"] == 2, "residue_type_key"].item() == met   # MSE counted as MET (BR4)


def test_loading_twice_gives_identical_tables(tmp_path):
    star = build_star(_integrated(), QUARANTINE, DOMAINS)
    con = warehouse.connect(tmp_path / "wh.duckdb")
    warehouse.load_star(con, star)
    first = warehouse.fingerprints(con)
    warehouse.load_star(con, build_star(_integrated(), QUARANTINE, DOMAINS))
    assert warehouse.fingerprints(con) == first
    assert con.execute("SELECT count(*) FROM fact_residue").fetchone()[0] == 3


def test_failed_load_keeps_previous_version(tmp_path):
    con = warehouse.connect(tmp_path / "wh.duckdb")
    warehouse.load_star(con, build_star(_integrated(), QUARANTINE, DOMAINS))
    before = warehouse.fingerprints(con)
    broken = build_star(_integrated(), QUARANTINE, DOMAINS)
    broken["fact_residue"].loc[0, "protein_key"] = 999            # violates the foreign key
    with pytest.raises(Exception):
        warehouse.load_star(con, broken)
    assert warehouse.fingerprints(con) == before
