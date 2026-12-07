"""The data tests that run on every pipeline run (catalogue in docs/data_tests.md).

Stage A runs on the integrated tables, before the star schema is built; its
'quarantine' tests decide which residues reach the fact table.
Stage B runs on the star schema in memory, before it is loaded; all its tests
are 'stop': a broken model must never replace a good warehouse.
"""
from __future__ import annotations

from typing import Dict, List

import pandas as pd

from src import config
from src.quality.framework import DataTest
from src.transform.integrate import PROTEIN_KEY, RESIDUE_KEY

KNOWN_METHODS = {"X-RAY DIFFRACTION", "SOLUTION NMR", "ELECTRON MICROSCOPY", "SOLID-STATE NMR",
                 "NEUTRON DIFFRACTION", "ELECTRON CRYSTALLOGRAPHY", "FIBER DIFFRACTION"}


def _with_reason(df: pd.DataFrame, reason) -> pd.DataFrame:
    df = df.copy()
    df["reason"] = reason(df) if callable(reason) else reason
    return df


def _residue_cols(df: pd.DataFrame) -> pd.DataFrame:
    keep = RESIDUE_KEY + [c for c in ("resname_observed", "resname", "label_seq_id", "sasa_a2",
                                      "rel_exposure", "conservation_score", "is_cryptic") if c in df]
    return df[keep]


# ------------------------------------------------------------------ stage A checks
def _not_null_key(t):
    r = t["int_residue"]
    bad = r[r[["pdb_id", "auth_chain", "auth_seq_id"]].isna().any(axis=1)]
    return _with_reason(_residue_cols(bad), "residue key has a null part")


def _unique_key(t):
    r = t["int_residue"]
    return _with_reason(_residue_cols(r[r.duplicated(subset=RESIDUE_KEY, keep=False)]), "duplicate residue key")


def _accepted_residue_type(t):
    r = t["int_residue"]
    bad = r[~r["resname"].isin(config.STANDARD_AA)]
    return _with_reason(_residue_cols(bad), lambda d: "residue type '" + d["resname_observed"].astype(str)
                        + "' is not one of the 20 standard amino acids (no parent)")


def _exposure_range(t):
    r = t["int_residue"]
    x = r["rel_exposure"]
    bad = r[x.isna() | (x < config.RSA_MIN) | (x > config.RSA_MAX)]
    return _with_reason(_residue_cols(bad), lambda d: "rel_exposure " + d["rel_exposure"].round(3).astype(str)
                        + f" outside [{config.RSA_MIN}, {config.RSA_MAX}]")


def _conservation_present_and_in_range(t):
    r = t["int_residue"]
    has_any = r.groupby(PROTEIN_KEY)["conservation_score"].transform("count") > 0
    s = r["conservation_score"]
    # Proteins with no conservation at all are handled by the protein gate below.
    bad = r[has_any & (s.isna() | (s < 0) | (s > 9))]
    return _with_reason(_residue_cols(bad), lambda d: d["conservation_score"].map(
        lambda v: "no conservation score at this sequence position" if pd.isna(v)
        else f"conservation score {v} outside [0, 9]"))


def _protein_gate_match_rate(t):
    r = t["int_residue"].merge(t["int_protein"][PROTEIN_KEY + ["label_match_rate"]], on=PROTEIN_KEY, how="left")
    bad = r[r["label_match_rate"].notna() & (r["label_match_rate"] < config.MIN_LABEL_MATCH_RATE)]
    return _with_reason(_residue_cols(bad).assign(_m=bad["label_match_rate"].values), lambda d: (
        "protein " + d["pdb_id"] + " " + d["auth_chain"] + ": only " + (d["_m"] * 100).round(1).astype(str)
        + f" % of its labelled residues match the structure (< {config.MIN_LABEL_MATCH_RATE:.0%})")).drop(columns="_m")


def _protein_gate_conservation(t):
    r = t["int_residue"]
    n = r.groupby(PROTEIN_KEY)["conservation_score"].transform("count")
    bad = r[n == 0]
    return _with_reason(_residue_cols(bad), lambda d: "protein " + d["pdb_id"] + " " + d["auth_chain"]
                        + ": PDBe has no conservation data for its entity")


def _label_rule(t):
    r = t["int_residue"]
    bad = r[(r["is_cryptic"] != (r["n_partners_marking"] >= 1)) | (r["n_partners_marking"] > r["n_holo_partners"])]
    return _with_reason(_residue_cols(bad), "is_cryptic disagrees with the union rule (BR1)")


def _label_parseable(t):
    p = t["stg_cryptobench_pocket_residue"]
    bad = p[p["dq_issue"].notna()][["pair_id", "selection_token"]]
    return _with_reason(bad, lambda d: "cannot parse selection '" + d["selection_token"] + "'")


def _label_found_in_structure(t):
    u = t["int_unmatched_labels"]
    return _with_reason(u, "labelled residue has no modelled residue in the apo structure")


def _label_chain_in_pair(t):
    p = t["stg_cryptobench_pocket_residue"].merge(
        t["stg_cryptobench_pair"][["pair_id", "apo_chains"]], on="pair_id", how="left")
    ok = [c in str(chains).split("-") for c, chains in zip(p["auth_chain"], p["apo_chains"])]
    bad = p[p["dq_issue"].isna() & ~pd.Series(ok, index=p.index)]
    return _with_reason(bad[["pair_id", "selection_token", "apo_chains"]], "pocket residue on a chain not listed as apo_chain")


def _family_overlap(t):
    return _with_reason(t["int_family_overlap"], "residue inside two CATH domains; lowest domain id kept (BR2)")


def _protein_without_cryptic(t):
    p = t["int_protein"]
    return _with_reason(p[p["n_cryptic_residues"] == 0][PROTEIN_KEY], "no cryptic residue matched in this chain")


def _known_method(t):
    p = t["int_protein"]
    return _with_reason(p[~p["method"].isin(KNOWN_METHODS)][PROTEIN_KEY + ["method"]], "unknown experimental method")


def _chain_without_residues(t):
    return _with_reason(t["int_missing_chains"], "CryptoBench chain has no modelled amino-acid residue")


def _pdbe_index_in_sequence(t):
    # PDBe's own "length" counts the scored positions, not the sequence length
    # (profiling finding), so the bound comes from the RCSB entity sequence.
    c = t["stg_pdbe_conservation"]
    seq = t["stg_rcsb_chain"][["pdb_id", "entity_id", "seq_length"]].drop_duplicates(["pdb_id", "entity_id"])
    c = c.merge(seq, on=["pdb_id", "entity_id"], how="left")
    bad = c[(c["seq_index"] < 1) | (c["seq_length"].notna() & (c["seq_index"] > c["seq_length"]))]
    return _with_reason(bad[["pdb_id", "entity_id", "seq_index", "seq_length"]], "sequence index outside 1..RCSB sequence length")


def _row_count_min(t):
    r = t["int_residue"]
    return pd.DataFrame({"reason": ["no residue reached integration"]}) if len(r) == 0 else pd.DataFrame(columns=["reason"])


def stage_a_tests() -> List[DataTest]:
    R, P = "int_residue", "int_protein"
    return [
        DataTest("residue_key_not_null", "not_null", R, "quarantine", "residue key (pdb, chain, number) not null", _not_null_key, RESIDUE_KEY),
        DataTest("residue_key_unique", "unique", R, "stop", "one row per residue key", _unique_key, RESIDUE_KEY),
        DataTest("residue_type_accepted", "accepted_values", R, "quarantine", "residue type is one of the 20 standard amino acids", _accepted_residue_type, RESIDUE_KEY),
        DataTest("rel_exposure_in_range", "range", R, "quarantine", f"relative exposure in [{config.RSA_MIN}, {config.RSA_MAX}]", _exposure_range, RESIDUE_KEY),
        DataTest("conservation_present_in_range", "range", R, "quarantine", "conservation score present and in [0, 9]", _conservation_present_and_in_range, RESIDUE_KEY),
        DataTest("protein_label_match_rate", "rule", R, "quarantine", f"protein gate: >= {config.MIN_LABEL_MATCH_RATE:.0%} of labels match (BR5)", _protein_gate_match_rate, RESIDUE_KEY),
        DataTest("protein_has_conservation", "rule", R, "quarantine", "protein gate: entity has PDBe conservation (BR5)", _protein_gate_conservation, RESIDUE_KEY),
        DataTest("label_union_rule", "rule", R, "stop", "is_cryptic follows the union rule (BR1)", _label_rule, RESIDUE_KEY),
        DataTest("label_selection_parseable", "accepted_values", "stg_cryptobench_pocket_residue", "quarantine", "pocket selection parses as CHAIN_NUMBER[ICODE]", _label_parseable, ["pair_id", "selection_token"]),
        DataTest("label_found_in_structure", "relationship", "int_label", "quarantine", "every labelled residue exists in the apo structure", _label_found_in_structure, RESIDUE_KEY),
        DataTest("label_chain_in_apo_chains", "relationship", "stg_cryptobench_pocket_residue", "warn", "pocket residue chain is one of the pair's apo chains", _label_chain_in_pair, ["pair_id", "selection_token"]),
        DataTest("one_family_per_residue", "unique", R, "warn", "a residue lies in at most one CATH domain (BR2)", _family_overlap, RESIDUE_KEY),
        DataTest("protein_has_cryptic_residue", "rule", P, "warn", "each chain keeps at least one cryptic residue", _protein_without_cryptic, PROTEIN_KEY),
        DataTest("experimental_method_known", "accepted_values", P, "warn", "experimental method is a known PDB method", _known_method, PROTEIN_KEY),
        DataTest("target_chain_has_residues", "relationship", "int_missing_chains", "warn", "every CryptoBench chain has modelled residues", _chain_without_residues, PROTEIN_KEY),
        DataTest("pdbe_index_within_sequence", "range", "stg_pdbe_conservation", "warn", "PDBe sequence index within 1..RCSB sequence length", _pdbe_index_in_sequence, ["pdb_id", "entity_id", "seq_index"]),
        DataTest("residue_row_count_min", "row_count", R, "stop", "at least one residue reaches integration", _row_count_min, []),
    ]


# ------------------------------------------------------------------ stage B (star schema)
def _fk(fact_col: str, dim: str, dim_col: str):
    def check(t):
        f = t["fact_residue"]
        bad = f[~f[fact_col].isin(t[dim][dim_col])]
        return _with_reason(bad[["residue_key", fact_col]], f"{fact_col} not found in {dim}")
    return check


def _pk(table: str, cols: List[str]):
    def check(t):
        d = t[table]
        return _with_reason(d[d.duplicated(subset=cols, keep=False)][cols], f"duplicate key {cols}")
    return check


def _reconciliation(t):
    c = t["row_reconciliation"].iloc[0]
    if c["entered"] == c["loaded"] + c["quarantined"]:
        return pd.DataFrame(columns=["reason"])
    return pd.DataFrame({"reason": [f"entered {c['entered']} != loaded {c['loaded']} + quarantined {c['quarantined']}"]})


def _not_null_measures(t):
    f = t["fact_residue"]
    bad = f[f[["rel_exposure", "conservation_score", "is_cryptic"]].isna().any(axis=1)]
    return _with_reason(bad[["residue_key"]], "null measure in fact_residue")


def stage_b_tests() -> List[DataTest]:
    F = "fact_residue"
    return [
        DataTest("fact_pk_unique", "unique", F, "stop", "residue_key unique", _pk(F, ["residue_key"]), ["residue_key"]),
        DataTest("fact_grain_unique", "unique", F, "stop", "one row per (protein, auth_seq_id, ins_code)", _pk(F, ["protein_key", "auth_seq_id", "ins_code"]), ["protein_key", "auth_seq_id", "ins_code"]),
        DataTest("fact_measures_not_null", "not_null", F, "stop", "exposure, conservation and label not null", _not_null_measures, ["residue_key"]),
        DataTest("fact_protein_fk", "relationship", F, "stop", "every fact row has its dim_protein row", _fk("protein_key", "dim_protein", "protein_key"), ["residue_key"]),
        DataTest("fact_residue_type_fk", "relationship", F, "stop", "every fact row has its dim_residue_type row", _fk("residue_type_key", "dim_residue_type", "residue_type_key"), ["residue_key"]),
        DataTest("fact_family_fk", "relationship", F, "stop", "every fact row has its dim_family row", _fk("family_key", "dim_family", "family_key"), ["residue_key"]),
        DataTest("dim_protein_nk_unique", "unique", "dim_protein", "stop", "(pdb_id, auth_chain) unique", _pk("dim_protein", ["pdb_id", "auth_chain"]), ["pdb_id", "auth_chain"]),
        DataTest("rows_reconcile", "row_count", "row_reconciliation", "stop", "entered = loaded + quarantined", _reconciliation, []),
    ]
