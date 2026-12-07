"""The raw layer: untouched bytes on disk, plus a manifest describing them.

Each response is written exactly as received (a temporary file renamed into
place, so a crash never leaves half a file). A file's path is a function of
what it holds (source + key), so a re-run overwrites it instead of adding a
copy. The manifest is rewritten in full by every extraction: it describes the
current raw layer, and it is the only way later steps find raw files.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from src import config


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.part")
    tmp.write_bytes(data)
    os.replace(tmp, path)


@dataclass
class ManifestEntry:
    source: str            # cryptobench | rcsb_api | rcsb_mmcif | pdbe_api
    endpoint: str          # dataset | entry | polymer_entity | instance | mmcif | conservation
    key: str               # e.g. "1A4U", "1A4U_1", "1a4u"
    url: str
    fetched_at_utc: str
    http_status: int
    attempts: int
    path: Optional[str] = None      # relative to data/raw; None if nothing was stored
    bytes: int = 0
    sha256: Optional[str] = None
    n_records: Optional[int] = None
    error: Optional[str] = None


@dataclass
class Manifest:
    run_id: str
    started_at_utc: str
    params: Dict = field(default_factory=dict)     # e.g. the list of target proteins
    entries: List[ManifestEntry] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, entry: ManifestEntry) -> None:
        with self._lock:
            self.entries.append(entry)

    def summary(self) -> Dict[str, Dict[str, int]]:
        out: Dict[str, Dict[str, int]] = {}
        for e in self.entries:
            s = out.setdefault(e.source, {"files": 0, "records": 0, "bytes": 0, "not_found": 0, "failed": 0})
            if e.http_status == 200:
                s["files"] += 1
                s["records"] += e.n_records or 0
                s["bytes"] += e.bytes
            elif e.http_status == 404:
                s["not_found"] += 1
            else:
                s["failed"] += 1
        return out

    def write(self, path: Path = config.MANIFEST_PATH) -> None:
        entries = sorted(self.entries, key=lambda e: (e.source, e.endpoint, e.key))
        doc = {
            "run_id": self.run_id,
            "started_at_utc": self.started_at_utc,
            "finished_at_utc": utc_now(),
            "params": self.params,
            "summary": self.summary(),
            "entries": [asdict(e) for e in entries],
        }
        atomic_write(path, json.dumps(doc, indent=1).encode())


def store(raw_dir: Path, rel_path: str, content: bytes) -> tuple[str, int, str]:
    """Write `content` untouched under the raw layer; return (rel_path, size, sha256)."""
    atomic_write(raw_dir / rel_path, content)
    return rel_path, len(content), hashlib.sha256(content).hexdigest()


def load_manifest(path: Path = config.MANIFEST_PATH) -> dict:
    if not path.exists():
        raise FileNotFoundError(
            f"No raw manifest at {path}: run the extraction first (python run_pipeline.py).")
    return json.loads(path.read_text())


def stored_entries(manifest: dict, source: str, endpoint: Optional[str] = None) -> List[dict]:
    """Manifest entries of one source/endpoint that have a stored file."""
    return [e for e in manifest["entries"]
            if e["source"] == source and e["path"]
            and (endpoint is None or e["endpoint"] == endpoint)]
