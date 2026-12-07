"""Source 1 - CryptoBench (file, JSON on OSF, MIT licence).

dataset.json maps each apo PDB id to its list of holo partners; each partner
lists the apo residues that line the cryptic pocket ("B_12", "B_60A", ...).
"""
from __future__ import annotations

import json
from typing import Dict, List, Tuple

from src import config
from src.extract.base import ExtractContext, fetch_to_raw

RAW_PATH = "cryptobench/dataset.json"


def _count_pairs(body: bytes) -> int:
    return sum(len(v) for v in json.loads(body).values())


def extract(ctx: ExtractContext) -> dict:
    body = fetch_to_raw(ctx, source="cryptobench", endpoint="dataset", key="dataset.json",
                        url=config.CRYPTOBENCH_URL, rel_path=RAW_PATH, count=_count_pairs)
    if body is None:
        raise RuntimeError("CryptoBench dataset.json could not be downloaded: nothing to process")
    return json.loads(body)


def select_targets(dataset: dict, n_proteins: int) -> List[Tuple[str, List[str]]]:
    """The apo structures to process, as (pdb_id, [auth chains]).

    Sorted by PDB id so a subset of size n is always the same subset. A pocket
    that spans several chains is written "A-B": it contributes one key per chain.
    """
    ids = sorted(dataset)
    if n_proteins and n_proteins > 0:
        ids = ids[:n_proteins]
    targets = []
    for pdb in ids:
        chains = sorted({c for pair in dataset[pdb] for c in pair["apo_chain"].split("-") if c})
        targets.append((pdb.lower(), chains))
    return targets
