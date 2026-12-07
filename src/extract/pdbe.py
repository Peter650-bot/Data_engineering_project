"""Source 3 - PDBe API, per-residue sequence conservation (EMBL-EBI terms of use).

One document per (PDB id, entity id). Scores are indexed by the position in
the entity sequence (label_seq_id), not by the author residue number.
A 404 means PDBe has no conservation for that entity: it is recorded in the
manifest and the protein is later quarantined (no silent gap).
"""
from __future__ import annotations

import json

from src import config
from src.extract.base import ExtractContext, fetch_to_raw


def _count_scores(body: bytes) -> int:
    return len(json.loads(body)["data"]["index"])


def extract_conservation(ctx: ExtractContext, pdb: str, entity_id: str) -> bool:
    body = fetch_to_raw(ctx, source="pdbe_api", endpoint="conservation", key=f"{pdb}_{entity_id}",
                        url=config.PDBE_CONSERVATION_URL.format(pdb=pdb, entity=entity_id),
                        rel_path=f"pdbe_api/conservation/{pdb}_{entity_id}.json",
                        count=_count_scores)
    return body is not None
