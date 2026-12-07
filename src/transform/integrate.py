"""Integration: join the staging tables and apply the business rules.

Base table: stg_structure_residue (one row per modelled residue). Every join
below is a LEFT join onto it, against a right side that is unique on the join
key, so the row count must not change; `checked_left_join` proves it on every
run and records before/after counts (they end up in audit.join_checks).

  J1 residue x stg_rcsb_chain           on (pdb_id, auth_chain)                  -> entity, sequence length
  J2 residue x stg_pdbe_conservation    on (pdb_id, entity_id, label_seq_id)     -> conservation score
  J3 residue x labels (from CryptoBench) on (pdb_id, auth_chain, auth_seq_id, ins_code) -> is_cryptic
  J4 residue x stg_rcsb_cath_domain     interval join, label_seq_id in [beg, end] -> CATH family

Business rules (docs/business_rules.md):
  BR1 label        cryptic = marked by at least one holo partner (union)
  BR2 family       the CATH superfamily of the domain whose range contains the residue;
                   overlapping domains -> lowest domain id; no domain -> UNASSIGNED
  BR3 exposure     rel_exposure = SASA / Tien-2013 max; buried if < 0.25
  BR4 modified     MSE etc. take their parent's type (done in staging, kept as is_modified)
  BR5 protein gate label match rate >= 80 % and conservation present (applied as data tests)
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from typing import Dict, List, Sequence

import numpy as np
import pandas as pd

from src import config

log = logging.getLogger(__name__)

RESIDUE_KEY = ["pdb_id", "auth_chain", "auth_seq_id", "ins_code"]
PROTEIN_KEY = ["pdb_id", "auth_chain"]


class JoinError(RuntimeError):
    pass


@dataclass
class JoinCheck:
    join: str
    left_rows: int
    right_rows: int
    out_rows: int
    matched_rows: int
    unmatched_rows: int


def checked_left_join(left: pd.DataFrame, right: pd.DataFrame, *, name: str,
                      left_on: Sequence[str], right_on: Sequence[str] | None = None,
                      checks: List[JoinCheck]) -> pd.DataFrame:
    """LEFT join that refuses to multiply rows, and records its row counts."""
    right_on = list(right_on or left_on)
    dup = right.duplicated(subset=right_on).sum()
    if dup:
        raise JoinError(f"{name}: right side has {dup} duplicate keys on {right_on}; the join would multiply rows")
    out = left.merge(right, how="left", left_on=list(left_on), right_on=right_on,
                     indicator="_match", suffixes=("", "_r"))
    if len(out) != len(left):
        raise JoinError(f"{name}: row count changed {len(left)} -> {len(out)}")
    matched = int((out["_match"] == "both").sum())
    chk = JoinCheck(name, len(left), len(right), len(out), matched, len(out) - matched)
    checks.append(chk)
    log.info("join %-34s left=%-7d right=%-7d out=%-7d matched=%-7d unmatched=%d",
             name, chk.left_rows, chk.right_rows, chk.out_rows, chk.matched_rows, chk.unmatched_rows)
    drop = ["_match"] + [c for c in out.columns if c.endswith("_r")]
    return out.drop(columns=drop)


# ------------------------------------------------------------------ BR1
def build_labels(pocket: pd.DataFrame, pairs: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Union rule: one row per labelled residue, with how many partners mark it.

    Returns (labels, partners_per_chain).
    """
    valid = pocket[pocket["dq_issue"].isna()].rename(columns={"apo_pdb_id": "pdb_id"})
    valid = valid.assign(ins_code=valid["ins_code"].fillna(""),
                         auth_seq_id=valid["auth_seq_id"].astype("int64"))
    labels = (valid.groupby(RESIDUE_KEY)["pair_id"].nunique()
              .rename("n_partners_marking").reset_index())
    exploded = pairs.assign(auth_chain=pairs["apo_chains"].str.split("-")).explode("auth_chain")
    partners = (exploded.rename(columns={"apo_pdb_id": "pdb_id"})
                .groupby(PROTEIN_KEY)["pair_id"].nunique().rename("n_holo_partners").reset_index())
    return labels, partners


def is_cryptic_rule(n_partners_marking: pd.Series) -> pd.Series:
    """BR1: a residue is cryptic if at least one holo partner marks it."""
    return n_partners_marking.fillna(0).astype(int) >= 1


# ------------------------------------------------------------------ BR2
def assign_family(residues: pd.DataFrame, domains: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, Dict]:
    """One CATH superfamily per residue, from the domain ranges (label numbering)."""
    cols = RESIDUE_KEY + ["label_seq_id"]
    cand = residues[cols].merge(domains, on=PROTEIN_KEY, how="inner")
    inside = cand["label_seq_id"].notna() & (cand["label_seq_id"] >= cand["beg_seq_id"]) \
        & (cand["label_seq_id"] <= cand["end_seq_id"])
    cand = cand[inside]
    multi = cand[cand.duplicated(subset=RESIDUE_KEY, keep=False)]
    overlaps = (multi.groupby(RESIDUE_KEY)["domain_id"].apply(lambda s: ",".join(sorted(map(str, s))))
                .rename("domain_ids").reset_index())
    cand = cand.sort_values(RESIDUE_KEY + ["domain_id", "segment_no"]).drop_duplicates(subset=RESIDUE_KEY)
    stats = {"residues_in_overlapping_domains": int(len(overlaps))}
    return cand[RESIDUE_KEY + ["domain_id", "superfamily_id"]], overlaps, stats


# ------------------------------------------------------------------ BR3
def relative_exposure(sasa: pd.Series, resname: pd.Series) -> pd.Series:
    max_asa = resname.map(config.MAX_ASA)
    return (sasa / max_asa).astype("float64")


def exposure_class(rel: pd.Series) -> pd.Series:
    return pd.Series(np.where(rel.isna(), None,
                              np.where(rel < config.BURIED_RSA_THRESHOLD, "buried", "exposed")),
                     index=rel.index, dtype="object")


# ------------------------------------------------------------------ driver
def integrate(t: Dict[str, pd.DataFrame]) -> Dict:
    checks: List[JoinCheck] = []
    res = t["stg_structure_residue"].copy()
    res["ins_code"] = res["ins_code"].fillna("")
    log.info("integration base: %d modelled residues", len(res))

    # J1 chain attributes
    chain = t["stg_rcsb_chain"][PROTEIN_KEY + ["entity_id", "seq_length"]].rename(
        columns={"entity_id": "rcsb_entity_id"})
    res = checked_left_join(res, chain, name="J1 residue x rcsb_chain", left_on=PROTEIN_KEY, checks=checks)

    # J2 conservation. The entity comes from RCSB (fall back to the mmCIF one).
    res["entity_id"] = res["rcsb_entity_id"].fillna(res["entity_id"]).astype("string")
    cons = t["stg_pdbe_conservation"][["pdb_id", "entity_id", "seq_index", "conservation_score"]].copy()
    cons["entity_id"] = cons["entity_id"].astype("string")
    res = checked_left_join(res, cons, name="J2 residue x pdbe_conservation",
                            left_on=["pdb_id", "entity_id", "label_seq_id"],
                            right_on=["pdb_id", "entity_id", "seq_index"], checks=checks)
    res = res.drop(columns=["seq_index", "rcsb_entity_id"])

    # J3 labels (BR1)
    labels, partners = build_labels(t["stg_cryptobench_pocket_residue"], t["stg_cryptobench_pair"])
    res = checked_left_join(res, labels, name="J3 residue x cryptobench_labels", left_on=RESIDUE_KEY, checks=checks)
    res["n_partners_marking"] = res["n_partners_marking"].fillna(0).astype(int)
    res["is_cryptic"] = is_cryptic_rule(res["n_partners_marking"])
    res = checked_left_join(res, partners, name="J3b residue x holo_partners_per_chain",
                            left_on=PROTEIN_KEY, checks=checks)
    res["n_holo_partners"] = res["n_holo_partners"].fillna(0).astype(int)
    res["label_support"] = np.where(res["n_holo_partners"] > 0,
                                    res["n_partners_marking"] / res["n_holo_partners"].clip(lower=1), np.nan)

    # Labels that point at no modelled residue: set aside later, counted here.
    matched_keys = res.loc[res["is_cryptic"], RESIDUE_KEY]
    lab = labels.merge(matched_keys.assign(_found=True), on=RESIDUE_KEY, how="left")
    unmatched_labels = lab[lab["_found"].isna()].drop(columns="_found")

    # J4 family (BR2)
    fam, fam_overlap, fam_stats = assign_family(res, t["stg_rcsb_cath_domain"])
    res = checked_left_join(res, fam, name="J4 residue x cath_domain (interval)", left_on=RESIDUE_KEY, checks=checks)
    res["superfamily_id"] = res["superfamily_id"].fillna(config.UNASSIGNED_FAMILY)

    # BR3 exposure
    res["rel_exposure"] = relative_exposure(res["sasa_a2"], res["resname"])
    res["exposure_class"] = exposure_class(res["rel_exposure"])

    # Protein-level facts used by the BR5 gates and by dim_protein.
    per_chain_labels = labels.groupby(PROTEIN_KEY).size().rename("n_labelled_residues")
    per_chain_unmatched = unmatched_labels.groupby(PROTEIN_KEY).size().rename("n_labels_unmatched")
    g = res.groupby(PROTEIN_KEY)
    prot = pd.DataFrame({
        "n_observed_residues": g.size(),
        "n_with_conservation": g["conservation_score"].count(),
        "n_cryptic_residues": g["is_cryptic"].sum(),
    }).join(per_chain_labels, how="left").join(per_chain_unmatched, how="left").reset_index()
    prot[["n_labelled_residues", "n_labels_unmatched"]] = prot[["n_labelled_residues", "n_labels_unmatched"]].fillna(0).astype(int)
    prot["label_match_rate"] = np.where(prot["n_labelled_residues"] > 0,
                                        1 - prot["n_labels_unmatched"] / prot["n_labelled_residues"].clip(lower=1), np.nan)
    prot = (prot.merge(t["stg_rcsb_chain"], on=PROTEIN_KEY, how="left")
                .merge(t["stg_rcsb_entry"], on="pdb_id", how="left")
                .merge(partners, on=PROTEIN_KEY, how="left"))
    prot["n_holo_partners"] = prot["n_holo_partners"].fillna(0).astype(int)
    # Point 4 of the review: residues in the sequence but not modelled.
    prot["n_unmodelled_residues"] = (prot["seq_length"] - prot["n_observed_residues"]).clip(lower=0)

    # Chains CryptoBench lists that produced no modelled residue at all.
    target_chains = (t["stg_cryptobench_pair"].assign(auth_chain=t["stg_cryptobench_pair"]["apo_chains"].str.split("-"))
                     .explode("auth_chain").rename(columns={"apo_pdb_id": "pdb_id"})[PROTEIN_KEY].drop_duplicates())
    missing_chains = target_chains.merge(prot[PROTEIN_KEY].assign(_ok=True), on=PROTEIN_KEY, how="left")
    missing_chains = missing_chains[missing_chains["_ok"].isna()].drop(columns="_ok")

    rule_stats = {
        "BR1_cryptic_residues": int(res["is_cryptic"].sum()),
        "BR1_labels_total": int(len(labels)),
        "BR1_labels_unmatched": int(len(unmatched_labels)),
        "BR1_residues_marked_by_one_partner_only": int(((res["n_partners_marking"] == 1) & (res["n_holo_partners"] > 1)).sum()),
        "BR2_residues_unassigned_family": int((res["superfamily_id"] == config.UNASSIGNED_FAMILY).sum()),
        **{f"BR2_{k}": v for k, v in fam_stats.items()},
        "BR3_residues_buried": int((res["exposure_class"] == "buried").sum()),
        "BR4_modified_residues": int(res["is_modified"].fillna(False).sum()),
        "unmodelled_residues_total": int(prot["n_unmodelled_residues"].fillna(0).sum()),
        "pdbe_positions_without_coordinates": int(len(cons) - res["conservation_score"].notna().sum()),
        "target_chains_without_residues": int(len(missing_chains)),
    }
    for k, v in rule_stats.items():
        log.info("rule %-45s %d", k, v)

    return {
        "residues": res,
        "proteins": prot,
        "labels": labels,
        "unmatched_labels": unmatched_labels,
        "missing_chains": missing_chains,
        "family_overlap": fam_overlap,
        "join_checks": [asdict(c) for c in checks],
        "rule_stats": rule_stats,
    }
