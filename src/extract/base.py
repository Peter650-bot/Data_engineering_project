"""What every extractor shares: fetch one URL, store it raw, record it in the manifest."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from src.common.http import PoliteSession
from src.common.raw_store import Manifest, ManifestEntry, store, utc_now

log = logging.getLogger(__name__)


@dataclass
class ExtractContext:
    http: PoliteSession
    manifest: Manifest
    raw_dir: Path


def fetch_to_raw(ctx: ExtractContext, *, source: str, endpoint: str, key: str, url: str,
                 rel_path: str, count: Callable[[bytes], int]) -> Optional[bytes]:
    """GET `url`; on 200 store the body untouched at raw/<rel_path>.

    Returns the body, or None when the source has no such record (404) or the
    request failed after all retries. Either way the outcome is written to the
    manifest, so a missing record is visible, never silent.
    """
    res = ctx.http.get(url)
    entry = ManifestEntry(source=source, endpoint=endpoint, key=key, url=url,
                          fetched_at_utc=utc_now(), http_status=res.status,
                          attempts=res.attempts, error=res.error)
    if res.ok:
        entry.path, entry.bytes, entry.sha256 = store(ctx.raw_dir, rel_path, res.content)
        try:
            entry.n_records = count(res.content)
        except Exception as exc:  # an unparsable body is still kept raw; staging will flag it
            entry.error = f"count failed: {exc}"
        ctx.manifest.add(entry)
        return res.content
    if res.status == 404:
        log.info("%s %s: not found (404)", source, key)
    ctx.manifest.add(entry)
    return None
