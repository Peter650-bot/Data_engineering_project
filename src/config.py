"""Central configuration: paths, source URLs, politeness limits and business-rule constants.

Everything a maintainer may want to change lives here (or in `.env`), so no
magic number is buried in the code. Every business-rule constant is referenced
by name in docs/business_rules.md.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")  # optional: the pipeline needs no secret, see .env.example

# ------------------------------------------------------------------ layers
DATA_DIR = Path(os.getenv("PIPELINE_DATA_DIR", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"            # untouched responses + manifest
STAGING_DIR = DATA_DIR / "staging"    # one Parquet table per source table
WAREHOUSE_PATH = DATA_DIR / "warehouse" / "cryptic_sites.duckdb"
LOG_DIR = ROOT / "logs"
EVIDENCE_DIR = ROOT / "docs" / "evidence"   # small, committed outputs of a run

MANIFEST_PATH = RAW_DIR / "manifest.json"

# ------------------------------------------------------------------ sources
CRYPTOBENCH_URL = "https://osf.io/download/ta2ju/"   # CryptoBench dataset.json (OSF project pz4a9)
RCSB_ENTRY_URL = "https://data.rcsb.org/rest/v1/core/entry/{pdb}"
RCSB_ENTITY_URL = "https://data.rcsb.org/rest/v1/core/polymer_entity/{pdb}/{entity}"
RCSB_INSTANCE_URL = "https://data.rcsb.org/rest/v1/core/polymer_entity_instance/{pdb}/{asym}"
RCSB_MMCIF_URL = "https://files.rcsb.org/download/{pdb}.cif.gz"
PDBE_CONSERVATION_URL = "https://www.ebi.ac.uk/pdbe/api/v2/pdb/sequence_conservation/{pdb}/{entity}"

# How many CryptoBench apo structures to process (sorted by PDB id, so the
# subset is deterministic). 0 means all of them (1,107).
DEFAULT_N_PROTEINS = int(os.getenv("PIPELINE_N_PROTEINS", "0"))

# ------------------------------------------------------------------ politeness
# An honest User-Agent: who we are and where to find the code. A contact
# address can be added in .env (never committed).
_CONTACT = os.getenv("PIPELINE_CONTACT", "").strip()
USER_AGENT = (
    "DSC620-cryptic-site-pipeline/1.0 (university course project; "
    "python-requests" + (f"; contact: {_CONTACT}" if _CONTACT else "") + ")"
)
# Requests per second, per host. Neither RCSB nor EBI publishes a hard limit
# for these endpoints; these values stay well below what their docs call
# "reasonable use" and are shared by every worker thread.
RATE_LIMITS = {
    "osf.io": 1.0,
    "data.rcsb.org": float(os.getenv("PIPELINE_RCSB_RPS", "8")),
    "files.rcsb.org": float(os.getenv("PIPELINE_RCSB_RPS", "8")),
    "www.ebi.ac.uk": float(os.getenv("PIPELINE_PDBE_RPS", "5")),
}
DEFAULT_RATE = 2.0
MAX_WORKERS = int(os.getenv("PIPELINE_MAX_WORKERS", "6"))
HTTP_TIMEOUT = 60          # seconds
HTTP_MAX_RETRIES = 5       # on 429, 5xx and connection errors
HTTP_BACKOFF_BASE = 1.0    # seconds; doubled after each failed attempt (+ jitter)

# ------------------------------------------------------------------ chemistry
# Tien et al. (2013), "Maximum allowed solvent accessibilities of residues in
# proteins", theoretical values (A^2). Used to turn SASA into relative exposure.
MAX_ASA = {
    "ALA": 129.0, "ARG": 274.0, "ASN": 195.0, "ASP": 193.0, "CYS": 167.0,
    "GLN": 225.0, "GLU": 223.0, "GLY": 104.0, "HIS": 224.0, "ILE": 197.0,
    "LEU": 201.0, "LYS": 236.0, "MET": 224.0, "PHE": 240.0, "PRO": 159.0,
    "SER": 155.0, "THR": 172.0, "TRP": 285.0, "TYR": 263.0, "VAL": 174.0,
}
STANDARD_AA = tuple(sorted(MAX_ASA))

# Bondi (1964) van der Waals radii (A) for Shrake-Rupley.
VDW_RADII = {"C": 1.70, "N": 1.55, "O": 1.52, "S": 1.80, "SE": 1.90, "P": 1.80}
DEFAULT_VDW = 1.80
PROBE_RADIUS = 1.4         # water probe (A)
SPHERE_POINTS = 100        # test points per atom

# ------------------------------------------------------------------ business rules
MIN_LABEL_MATCH_RATE = 0.80   # BR5: below this, a protein is quarantined as a whole
RSA_MIN, RSA_MAX = 0.0, 1.5   # test range for relative exposure (see docs)
BURIED_RSA_THRESHOLD = 0.25   # BR3: rel. exposure < 0.25 => "buried" (Rost & Sander 1994)
MIN_PROTEINS_PER_FAMILY = 5   # BR6: smallest family shown in the per-family comparison
UNASSIGNED_FAMILY = "UNASSIGNED"
