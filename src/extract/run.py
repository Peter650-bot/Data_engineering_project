"""Extraction phase: a full pull of every source into data/raw/, plus the manifest."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict

from src import config
from src.common.http import PoliteSession
from src.common.raw_store import Manifest, utc_now
from src.extract import cryptobench, pdbe, rcsb
from src.extract.base import ExtractContext

log = logging.getLogger(__name__)


def run_extraction(run_id: str, n_proteins: int = config.DEFAULT_N_PROTEINS,
                   raw_dir: Path = config.RAW_DIR, http: PoliteSession | None = None) -> Dict:
    raw_dir.mkdir(parents=True, exist_ok=True)
    manifest = Manifest(run_id=run_id, started_at_utc=utc_now())
    ctx = ExtractContext(http=http or PoliteSession(), manifest=manifest, raw_dir=raw_dir)

    log.info("extract cryptobench: %s", config.CRYPTOBENCH_URL)
    dataset = cryptobench.extract(ctx)
    targets = cryptobench.select_targets(dataset, n_proteins)
    manifest.params = {
        "n_proteins_requested": n_proteins,
        "n_apo_structures_in_source": len(dataset),
        "targets": [{"pdb_id": p, "chains": c} for p, c in targets],
    }
    log.info("extract rcsb + pdbe for %d apo structures (%d workers)", len(targets), config.MAX_WORKERS)

    def one(target):
        pdb, chains = target
        chain_entity = rcsb.extract_structure(ctx, pdb, chains)
        for eid in sorted(set(chain_entity.values())):
            pdbe.extract_conservation(ctx, pdb, eid)
        return pdb

    done = 0
    with ThreadPoolExecutor(max_workers=config.MAX_WORKERS) as pool:
        futures = [pool.submit(one, t) for t in targets]
        for fut in as_completed(futures):
            fut.result()  # re-raise programming errors; HTTP errors are already in the manifest
            done += 1
            if done % 50 == 0 or done == len(targets):
                log.info("  %d / %d structures extracted", done, len(targets))

    manifest.write(raw_dir / config.MANIFEST_PATH.name)
    summary = manifest.summary()
    for source, s in sorted(summary.items()):
        log.info("raw %-12s files=%-5d records=%-8d not_found=%-3d failed=%-3d bytes=%d",
                 source, s["files"], s["records"], s["not_found"], s["failed"], s["bytes"])
    log.info("http: %s", ctx.http.stats)
    return {"summary": summary, "http": dict(ctx.http.stats), "n_targets": len(targets)}
