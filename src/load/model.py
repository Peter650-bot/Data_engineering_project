"""Build the star schema (in memory) from the integrated, tested residues.

Grain of fact_residue: one row per modelled amino-acid residue of an apo chain
annotated in CryptoBench, that passed every quarantine test.

Surrogate keys are deterministic: rows are sorted by their natural key and
numbered from 1, so the same input always yields the same keys (idempotent
loading does not depend on insertion order or on a database sequence).
"""
from __future__ import annotations

from typing import Dict

import pandas as pd

from src import config
from src.transform.integrate import PROTEIN_KEY, RESIDUE_KEY
from src.transform.reference import residue_type_frame

FAMILY_COLS = ["superfamily_id", "superfamily_name", "class_id", "class_name", "architecture_id",
               "architecture_name", "topology_id", "topology_name"]


def residue_record_key(df: pd.DataFrame) -> pd.Series:
    """Same format as Quarantine.record_key for residue tests."""
    return df[RESIDUE_KEY].astype(str).agg("|".join, axis=1)


def _numbered(df: pd.DataFrame, key_col: str, sort_cols, start: int = 1) -> pd.DataFrame:
    df = df.sort_values(sort_cols).reset_index(drop=True)
    df.insert(0, key_col, range(start, start + len(df)))
    return df


def build_star(integrated: Dict, quarantine: pd.DataFrame, domains: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    res = integrated["residues"].copy()
    res["_rk"] = residue_record_key(res)
    q_keys = set(quarantine.loc[quarantine["source_table"] == "int_residue", "record_key"])
    loaded = res[~res["_rk"].isin(q_keys)].copy()

    # dim_residue_type --------------------------------------------------
    dim_rt = _numbered(residue_type_frame(), "residue_type_key", ["code3"])

    # dim_family ---------------------------------------------------------
    fam = domains[FAMILY_COLS].drop_duplicates(subset=["superfamily_id"])
    fam = fam[fam["superfamily_id"].isin(loaded["superfamily_id"])]
    dim_fam = _numbered(fam, "family_key", ["superfamily_id"])
    unassigned = pd.DataFrame([{"family_key": 0, "superfamily_id": config.UNASSIGNED_FAMILY,
                                "superfamily_name": "No CATH domain covers the residue",
                                **{c: None for c in FAMILY_COLS[2:]}}])
    dim_fam = pd.concat([unassigned, dim_fam], ignore_index=True)

    # dim_protein --------------------------------------------------------
    prot = integrated["proteins"]
    prot = prot.merge(loaded[PROTEIN_KEY].drop_duplicates(), on=PROTEIN_KEY, how="inner")
    agg = loaded.groupby(PROTEIN_KEY).agg(n_residues_loaded=("auth_seq_id", "size"),
                                          n_cryptic_loaded=("is_cryptic", "sum")).reset_index()
    prot = prot.merge(agg, on=PROTEIN_KEY, how="left")
    prot["release_year"] = pd.to_datetime(prot["release_date"], errors="coerce").dt.year.astype("Int64")
    prot_cols = PROTEIN_KEY + ["entity_id", "asym_id", "uniprot_id", "title", "organism", "method",
                               "resolution_a", "release_date", "release_year", "pfam_id", "pfam_name",
                               "seq_length", "n_observed_residues", "n_unmodelled_residues",
                               "n_holo_partners", "n_labelled_residues", "label_match_rate",
                               "n_residues_loaded", "n_cryptic_loaded"]
    dim_prot = _numbered(prot[prot_cols], "protein_key", PROTEIN_KEY)

    # fact_residue -------------------------------------------------------
    f = (loaded.merge(dim_prot[["protein_key"] + PROTEIN_KEY], on=PROTEIN_KEY, how="left")
               .merge(dim_rt[["residue_type_key", "code3"]], left_on="resname", right_on="code3", how="left")
               .merge(dim_fam[["family_key", "superfamily_id"]], on="superfamily_id", how="left"))
    f = f.rename(columns={"domain_id": "cath_domain_id"})
    fact_cols = ["protein_key", "residue_type_key", "family_key", "auth_seq_id", "ins_code", "label_seq_id",
                 "resname_observed", "is_modified", "cath_domain_id", "is_cryptic", "n_partners_marking",
                 "label_support", "sasa_a2", "rel_exposure", "exposure_class", "conservation_score"]
    fact = _numbered(f[fact_cols], "residue_key", ["protein_key", "auth_seq_id", "ins_code"])
    fact["is_modified"] = fact["is_modified"].astype(bool)
    fact["is_cryptic"] = fact["is_cryptic"].astype(bool)
    fact["sasa_a2"] = fact["sasa_a2"].round(3)       # 0.001 A^2 is far below the method's precision
    fact["rel_exposure"] = fact["rel_exposure"].round(5)

    entered = len(res)
    quarantined = int(res["_rk"].isin(q_keys).sum())
    recon = pd.DataFrame([{"entered": entered, "loaded": len(fact), "quarantined": quarantined}])
    return {"dim_protein": dim_prot, "dim_residue_type": dim_rt, "dim_family": dim_fam,
            "fact_residue": fact, "row_reconciliation": recon}
