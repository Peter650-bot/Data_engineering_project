"""Staging layer: raw documents -> typed, cleaned tables (one Parquet file each).

Every builder does the same five things, in this order:
  1. flatten the raw JSON / mmCIF into rows (only files listed in the manifest);
  2. rename to snake_case and cast types;
  3. standardise values (lower-case PDB ids, upper-case codes, trimmed text);
  4. turn placeholder values ("", "?", ".", "-", "NA") into missing values;
  5. remove exact duplicates on the table's natural key, counting them.
Rows that cannot be parsed are kept with a `dq_issue` reason instead of being
dropped; the data tests decide what to quarantine.

Staging tables
  stg_cryptobench_pair            one row per apo-holo pair (CryptoBench)
  stg_cryptobench_pocket_residue  one row per pair x pocket residue (CryptoBench)
  stg_rcsb_entry                  one row per PDB entry (RCSB API)
  stg_rcsb_chain                  one row per target chain (RCSB API)
  stg_rcsb_cath_domain            one row per CATH domain segment (RCSB API)
  stg_pdbe_conservation           one row per entity sequence position (PDBe API)
  stg_structure_residue           one row per modelled residue (RCSB mmCIF)
"""
from __future__ import annotations

import json
import logging
import os
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from src import config
from src.common.raw_store import stored_entries
from src.transform.structure import COLUMNS as STRUCTURE_COLUMNS, residues_from_mmcif

log = logging.getLogger(__name__)

PLACEHOLDERS = {"", "?", ".", "-", "NA", "N/A", "null", "None"}
SELECTION_RE = re.compile(r"^(?P<chain>[A-Za-z0-9]+)_(?P<num>-?\d+)(?P<icode>[A-Za-z]?)$")


# ------------------------------------------------------------------ helpers
def clean_text(value) -> Optional[str]:
    """Trim a value and turn placeholders into None."""
    if value is None:
        return None
    s = str(value).strip()
    return None if s in PLACEHOLDERS else s


def parse_selection(token: str) -> Optional[Tuple[str, int, str]]:
    """'B_60A' -> ('B', 60, 'A');  'A_-3' -> ('A', -3, '');  garbage -> None."""
    m = SELECTION_RE.match(str(token).strip())
    if not m:
        return None
    return m["chain"], int(m["num"]), m["icode"].upper()


def dedupe(df: pd.DataFrame, key: List[str], table: str, stats: Dict) -> pd.DataFrame:
    before = len(df)
    df = df.drop_duplicates(subset=key, keep="first").reset_index(drop=True)
    stats[table] = {"rows_in": before, "duplicates_removed": before - len(df), "rows_out": len(df)}
    if before != len(df):
        log.info("%s: removed %d duplicate rows on %s", table, before - len(df), key)
    return df


def _read_json(raw_dir: Path, rel: str) -> dict:
    return json.loads((raw_dir / rel).read_bytes())


# ------------------------------------------------------------------ CryptoBench
def stage_cryptobench(dataset: dict, targets: Dict[str, List[str]], stats: Dict
                      ) -> Tuple[pd.DataFrame, pd.DataFrame]:
    pairs, residues = [], []
    for apo, partners in dataset.items():
        pdb = apo.strip().lower()
        if pdb not in targets:
            continue
        for p in partners:
            holo = (clean_text(p.get("holo_pdb_id")) or "").lower() or None
            ligand = clean_text(p.get("ligand"))
            ligand_chain = clean_text(p.get("ligand_chain"))
            ligand_index = clean_text(p.get("ligand_index"))
            apo_chains = [c for c in (clean_text(p.get("apo_chain")) or "").split("-") if c]
            holo_chain = clean_text(p.get("holo_chain"))
            # Natural key of a pair. The same holo ligand can be mapped onto several apo
            # chains (one record each), so the apo and holo chains are part of the key.
            pair_id = f"{pdb}|{'-'.join(apo_chains)}|{holo}|{holo_chain}|{ligand}|{ligand_chain}|{ligand_index}"
            prmsd = pd.to_numeric(clean_text(p.get("pRMSD")), errors="coerce")
            sel = p.get("apo_pocket_selection") or []
            pairs.append({
                "pair_id": pair_id, "apo_pdb_id": pdb, "apo_chains": "-".join(apo_chains),
                "holo_pdb_id": holo, "holo_chain": holo_chain,
                "ligand": ligand, "ligand_chain": ligand_chain, "ligand_index": ligand_index,
                "uniprot_id": (clean_text(p.get("uniprot_id")) or "").upper() or None,
                "prmsd": prmsd, "is_main_holo": bool(p.get("is_main_holo_structure")),
                "n_pocket_residues": len(sel),
            })
            for token in sel:
                parsed = parse_selection(token)
                residues.append({
                    "pair_id": pair_id, "apo_pdb_id": pdb, "selection_token": str(token),
                    "auth_chain": parsed[0] if parsed else None,
                    "auth_seq_id": parsed[1] if parsed else None,
                    "ins_code": parsed[2] if parsed else None,
                    "dq_issue": None if parsed else "unparseable residue selection",
                })
    pair_df = pd.DataFrame(pairs)
    pair_df["prmsd"] = pair_df["prmsd"].astype("float64")
    # Some pairs appear twice and differ only in is_main_holo_structure (profiling
    # finding): keep one row per key, and keep the "main" flag if any copy has it.
    pair_df = pair_df.sort_values(["pair_id", "is_main_holo"], ascending=[True, False], kind="stable")
    pair_df = dedupe(pair_df, ["pair_id"], "stg_cryptobench_pair", stats)
    res_df = pd.DataFrame(residues)
    res_df["auth_seq_id"] = res_df["auth_seq_id"].astype("Int64")
    res_df = dedupe(res_df, ["pair_id", "selection_token"], "stg_cryptobench_pocket_residue", stats)
    return pair_df, res_df


# ------------------------------------------------------------------ RCSB API
def stage_rcsb(raw_dir: Path, manifest: dict, targets: Dict[str, List[str]], stats: Dict
               ) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    entries = []
    for e in stored_entries(manifest, "rcsb_api", "entry"):
        doc = _read_json(raw_dir, e["path"])
        acc = doc.get("rcsb_accession_info") or {}
        info = doc.get("rcsb_entry_info") or {}
        res = info.get("resolution_combined") or [None]
        entries.append({
            "pdb_id": doc["rcsb_id"].lower(),
            "title": clean_text((doc.get("struct") or {}).get("title")),
            "method": clean_text(((doc.get("exptl") or [{}])[0]).get("method")),
            "resolution_a": float(res[0]) if res[0] is not None else None,
            "deposit_date": pd.to_datetime(acc.get("deposit_date"), errors="coerce", utc=True),
            "release_date": pd.to_datetime(acc.get("initial_release_date"), errors="coerce", utc=True),
            "n_polymer_entities": len((doc.get("rcsb_entry_container_identifiers") or {}).get("polymer_entity_ids") or []),
        })
    entry_df = pd.DataFrame(entries)
    for c in ("deposit_date", "release_date"):
        entry_df[c] = entry_df[c].dt.tz_localize(None).dt.date
    entry_df = dedupe(entry_df, ["pdb_id"], "stg_rcsb_entry", stats)

    entities = {}
    for e in stored_entries(manifest, "rcsb_api", "polymer_entity"):
        doc = _read_json(raw_dir, e["path"])
        ids = doc.get("rcsb_polymer_entity_container_identifiers") or {}
        pfam = [a for a in doc.get("rcsb_polymer_entity_annotation") or [] if a.get("type") == "Pfam"]
        pfam = sorted(pfam, key=lambda a: a.get("annotation_id") or "")
        org = (doc.get("rcsb_entity_source_organism") or [{}])[0]
        poly = doc.get("entity_poly") or {}
        entities[(ids["entry_id"].lower(), str(ids["entity_id"]))] = {
            "uniprot_id": ((ids.get("uniprot_ids") or [None])[0]),
            "n_uniprot_ids": len(ids.get("uniprot_ids") or []),
            # Rule: an entity with several Pfam families keeps the first by accession.
            "pfam_id": pfam[0]["annotation_id"] if pfam else None,
            "pfam_name": clean_text(pfam[0].get("name")) if pfam else None,
            "organism": clean_text(org.get("ncbi_scientific_name")),
            "seq_length": int(poly["rcsb_sample_sequence_length"]) if poly.get("rcsb_sample_sequence_length") else None,
            "polymer_type": clean_text(poly.get("rcsb_entity_polymer_type")),
        }

    chains, domains = [], []
    for e in stored_entries(manifest, "rcsb_api", "polymer_entity_instance"):
        doc = _read_json(raw_dir, e["path"])
        ids = doc.get("rcsb_polymer_entity_instance_container_identifiers") or {}
        pdb = ids["entry_id"].lower()
        auth = ids.get("auth_asym_id")
        if auth not in targets.get(pdb, []):
            continue  # an instance fetched while resolving auth -> label chain ids
        eid = str(ids["entity_id"])
        chains.append({"pdb_id": pdb, "auth_chain": auth, "asym_id": ids.get("asym_id"),
                       "entity_id": eid, **entities.get((pdb, eid), {})})
        names = {a["annotation_id"]: a for a in doc.get("rcsb_polymer_instance_annotation") or []
                 if a.get("type") == "CATH"}
        for f in doc.get("rcsb_polymer_instance_feature") or []:
            if f.get("type") != "CATH":
                continue
            sf = f.get("feature_id")
            props = {p["name"]: p.get("values") for p in f.get("additional_properties") or []}
            domain_id = ((props.get("CATH_DOMAIN_ID") or [None])[0])
            lineage = {l["depth"]: l for l in (names.get(sf) or {}).get("annotation_lineage") or []}
            for seg_no, pos in enumerate(f.get("feature_positions") or [], start=1):
                domains.append({
                    "pdb_id": pdb, "auth_chain": auth, "domain_id": domain_id, "segment_no": seg_no,
                    "superfamily_id": sf,
                    "superfamily_name": clean_text((names.get(sf) or {}).get("name"))
                                        or clean_text(((props.get("CATH_NAME") or [None])[0])),
                    "class_id": (lineage.get(1) or {}).get("id"),
                    "class_name": (lineage.get(1) or {}).get("name"),
                    "architecture_id": (lineage.get(2) or {}).get("id"),
                    "architecture_name": (lineage.get(2) or {}).get("name"),
                    "topology_id": (lineage.get(3) or {}).get("id"),
                    "topology_name": (lineage.get(3) or {}).get("name"),
                    "beg_seq_id": pos.get("beg_seq_id"), "end_seq_id": pos.get("end_seq_id"),
                })
    chain_df = dedupe(pd.DataFrame(chains), ["pdb_id", "auth_chain"], "stg_rcsb_chain", stats)
    dom_cols = ["pdb_id", "auth_chain", "domain_id", "segment_no", "superfamily_id", "superfamily_name",
                "class_id", "class_name", "architecture_id", "architecture_name", "topology_id",
                "topology_name", "beg_seq_id", "end_seq_id"]
    dom_df = pd.DataFrame(domains, columns=dom_cols)
    for c in ("beg_seq_id", "end_seq_id"):
        dom_df[c] = dom_df[c].astype("Int64")
    dom_df = dedupe(dom_df, ["pdb_id", "auth_chain", "domain_id", "segment_no"], "stg_rcsb_cath_domain", stats)
    return entry_df, chain_df, dom_df


# ------------------------------------------------------------------ PDBe API
def stage_pdbe(raw_dir: Path, manifest: dict, stats: Dict) -> pd.DataFrame:
    frames = []
    for e in stored_entries(manifest, "pdbe_api", "conservation"):
        doc = _read_json(raw_dir, e["path"])
        pdb, eid = e["key"].rsplit("_", 1)
        data = doc.get("data") or {}
        idx, score = data.get("index") or [], data.get("conservation_score") or []
        n = min(len(idx), len(score))
        frames.append(pd.DataFrame({
            "pdb_id": pdb.lower(), "entity_id": str(eid),
            "seq_index": pd.to_numeric(pd.Series(idx[:n], dtype="object"), errors="coerce"),
            "conservation_score": pd.to_numeric(pd.Series(score[:n], dtype="object"), errors="coerce"),
            "reported_length": doc.get("length"),
        }))
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(
        columns=["pdb_id", "entity_id", "seq_index", "conservation_score", "reported_length"])
    df["seq_index"] = df["seq_index"].astype("Int64")
    df["reported_length"] = df["reported_length"].astype("Int64")
    return dedupe(df, ["pdb_id", "entity_id", "seq_index"], "stg_pdbe_conservation", stats)


# ------------------------------------------------------------------ mmCIF
def _code_version() -> str:
    """Hash of the code that turns an mmCIF into residues: a change invalidates the cache."""
    import hashlib
    here = Path(__file__).resolve().parent
    h = hashlib.sha256()
    for name in ("structure.py", "sasa.py"):
        h.update((here / name).read_bytes())
    h.update(repr((config.VDW_RADII, config.DEFAULT_VDW, config.PROBE_RADIUS, config.SPHERE_POINTS)).encode())
    return h.hexdigest()[:12]


def _structure_job(args):
    path, pdb, chains, cache_path = args
    try:
        if cache_path and Path(cache_path).exists():
            return pd.read_parquet(cache_path), None, True
        df = residues_from_mmcif(Path(path), pdb, chains)
        if cache_path:
            tmp = Path(cache_path).with_suffix(f".{os.getpid()}.part")
            df.to_parquet(tmp, index=False)
            os.replace(tmp, cache_path)
        return df, None, False
    except Exception as exc:  # a corrupt file must not stop the other 1,000
        return None, f"{pdb}: {type(exc).__name__}: {exc}", False


def stage_structures(raw_dir: Path, manifest: dict, targets: Dict[str, List[str]], stats: Dict,
                     workers: Optional[int] = None, cache_dir: Optional[Path] = None) -> Tuple[pd.DataFrame, List[str]]:
    """Parse every mmCIF of the manifest. Results are cached per file under
    data/staging/_cache/, keyed by the raw file's SHA-256, the chains and the code
    version, so an unchanged file is never recomputed and a changed one always is."""
    version = _code_version()
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
    jobs = []
    for e in stored_entries(manifest, "rcsb_mmcif", "mmcif"):
        if e["key"] not in targets:
            continue
        chains = targets[e["key"]]
        cache = (str(cache_dir / f"{e['key']}_{'-'.join(chains)}_{e['sha256'][:16]}_{version}.parquet")
                 if cache_dir is not None else None)
        jobs.append((str(raw_dir / e["path"]), e["key"], chains, cache))
    jobs.sort(key=lambda j: j[1])
    workers = workers or max(1, min(8, (os.cpu_count() or 2) - 1))
    frames, errors, hits = [], [], 0
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for df, err, hit in pool.map(_structure_job, jobs, chunksize=4):
            hits += hit
            if err:
                errors.append(err)
                log.error("structure parse failed: %s", err)
            elif df is not None and len(df):
                frames.append(df)
    log.info("structures: %d files, %d from cache (code version %s), %d parse errors",
             len(jobs), hits, version, len(errors))
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=STRUCTURE_COLUMNS)
    df["label_seq_id"] = df["label_seq_id"].astype("Int64")
    df = dedupe(df, ["pdb_id", "auth_chain", "auth_seq_id", "ins_code"], "stg_structure_residue", stats)
    return df, errors


# ------------------------------------------------------------------ driver
def build_staging(raw_dir: Path = config.RAW_DIR, staging_dir: Path = config.STAGING_DIR,
                  manifest: Optional[dict] = None) -> Tuple[Dict[str, pd.DataFrame], Dict]:
    from src.common.raw_store import load_manifest
    manifest = manifest or load_manifest(raw_dir / config.MANIFEST_PATH.name)
    targets = {t["pdb_id"]: t["chains"] for t in manifest["params"]["targets"]}
    stats: Dict = {}

    cb = stored_entries(manifest, "cryptobench", "dataset")
    if not cb:
        raise RuntimeError("the manifest lists no CryptoBench file")
    dataset = _read_json(raw_dir, cb[0]["path"])
    tables: Dict[str, pd.DataFrame] = {}
    tables["stg_cryptobench_pair"], tables["stg_cryptobench_pocket_residue"] = stage_cryptobench(dataset, targets, stats)
    tables["stg_rcsb_entry"], tables["stg_rcsb_chain"], tables["stg_rcsb_cath_domain"] = stage_rcsb(raw_dir, manifest, targets, stats)
    tables["stg_pdbe_conservation"] = stage_pdbe(raw_dir, manifest, stats)
    tables["stg_structure_residue"], errors = stage_structures(raw_dir, manifest, targets, stats,
                                                               cache_dir=staging_dir / "_cache" / "structure")
    stats["_structure_parse_errors"] = errors

    staging_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_parquet(staging_dir / f"{name}.parquet", index=False)
        log.info("staging %-32s %8d rows", name, len(df))
    return tables, stats
