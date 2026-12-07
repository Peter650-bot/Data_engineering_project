"""Source 2 - RCSB PDB (REST API JSON + mmCIF coordinate files, CC0).

For each apo structure:
  entry/{PDB}                       method, resolution, dates, polymer entity ids
  polymer_entity/{PDB}/{entity}     sequence, UniProt, Pfam, auth chain ids
  polymer_entity_instance/{PDB}/{asym}
                                    one chain: CATH domains with residue ranges
  files.rcsb.org/{pdb}.cif.gz       atom coordinates (for solvent exposure)

CryptoBench names chains by their *author* id (auth_asym_id) but the instance
endpoint is keyed by the *label* id (asym_id). They usually coincide, but not
always, so the instance whose auth_asym_id equals the CryptoBench chain is
looked up explicitly instead of assumed.

None of these endpoints is paginated: each is a keyed lookup returning one
document, so the extractor iterates over ids instead of pages.
"""
from __future__ import annotations

import gzip
import json
import logging
from typing import Dict, List, Optional, Tuple

from src import config
from src.extract.base import ExtractContext, fetch_to_raw

log = logging.getLogger(__name__)


def _one(_: bytes) -> int:
    return 1


def _count_atoms(body: bytes) -> int:
    text = gzip.decompress(body).decode("utf-8", errors="replace")
    return sum(1 for line in text.splitlines() if line.startswith(("ATOM", "HETATM")))


def _get_json(ctx: ExtractContext, endpoint: str, key: str, url: str, rel: str) -> Optional[dict]:
    body = fetch_to_raw(ctx, source="rcsb_api", endpoint=endpoint, key=key, url=url,
                        rel_path=rel, count=_one)
    return json.loads(body) if body is not None else None


def extract_structure(ctx: ExtractContext, pdb: str, chains: List[str]) -> Dict[str, str]:
    """Pull the RCSB documents for one apo structure.

    Returns {auth_chain: entity_id} for the chains that were resolved, which is
    what the PDBe extractor needs.
    """
    P = pdb.upper()
    entry = _get_json(ctx, "entry", P, config.RCSB_ENTRY_URL.format(pdb=P), f"rcsb_api/entry/{P}.json")

    # Coordinates are independent of the JSON documents: always fetch them.
    fetch_to_raw(ctx, source="rcsb_mmcif", endpoint="mmcif", key=pdb,
                 url=config.RCSB_MMCIF_URL.format(pdb=pdb), rel_path=f"rcsb_mmcif/{pdb}.cif.gz",
                 count=_count_atoms)
    if entry is None:
        return {}

    entity_ids = entry.get("rcsb_entry_container_identifiers", {}).get("polymer_entity_ids") or []
    entities: Dict[str, dict] = {}
    for eid in entity_ids:
        doc = _get_json(ctx, "polymer_entity", f"{P}_{eid}",
                        config.RCSB_ENTITY_URL.format(pdb=P, entity=eid),
                        f"rcsb_api/polymer_entity/{P}_{eid}.json")
        if doc is not None:
            entities[eid] = doc

    resolved: Dict[str, str] = {}
    seen: Dict[str, Optional[dict]] = {}   # asym_id -> instance doc, so no instance is fetched twice
    for chain in chains:
        hit = _resolve_instance(ctx, P, chain, entities, seen)
        if hit is None:
            log.warning("rcsb %s: auth chain %s not found among polymer instances", P, chain)
            continue
        resolved[chain] = hit
    return resolved


def _resolve_instance(ctx: ExtractContext, P: str, chain: str,
                      entities: Dict[str, dict], seen: Dict[str, Optional[dict]]) -> Optional[str]:
    for eid, ent in sorted(entities.items()):
        ids = ent.get("rcsb_polymer_entity_container_identifiers", {})
        if chain not in (ids.get("auth_asym_ids") or []):
            continue
        asyms = list(ids.get("asym_ids") or [])
        # Try the label id equal to the auth id first: that is the usual case.
        candidates = ([chain] if chain in asyms else []) + [a for a in asyms if a != chain]
        for asym in candidates:
            if asym not in seen:
                seen[asym] = _get_json(ctx, "polymer_entity_instance", f"{P}_{asym}",
                                       config.RCSB_INSTANCE_URL.format(pdb=P, asym=asym),
                                       f"rcsb_api/polymer_entity_instance/{P}_{asym}.json")
            inst = seen[asym]
            if inst is None:
                continue
            auth = inst.get("rcsb_polymer_entity_instance_container_identifiers", {}).get("auth_asym_id")
            if auth == chain:
                return eid
    return None
