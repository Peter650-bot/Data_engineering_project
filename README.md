# A residue-level data pipeline for cryptic binding sites

DSC 620 Data Engineering – course project (individual) – Peter Saba

A **cryptic binding site** is a pocket that is closed in the ligand-free (apo)
structure of a protein and opens only when a ligand binds. This pipeline answers:

> **Which residue properties (solvent exposure, conservation, residue type)
> distinguish cryptic-site residues from the others, and does it vary by protein family?**

*Who asks it:* a structural biologist or medicinal chemist deciding which apo
structures are worth screening for hidden pockets.

![Dashboard](docs/figures/dashboard.png)

## Sources

| Source | Type | Access | Key | Updates | Terms |
|---|---|---|---|---|---|
| [CryptoBench](https://osf.io/pz4a9/) `dataset.json` – apo/holo pairs and cryptic residues (the labels) | file (JSON, 8.4 MB) | download | no | static (2024 release) | MIT |
| [RCSB PDB Data API](https://data.rcsb.org) – entry, entity, chain (CATH domains with ranges, Pfam, UniProt) + [mmCIF files](https://files.rcsb.org) – atom coordinates | REST API (JSON) + files | API / download | no | weekly | CC0 1.0 |
| [PDBe API](https://www.ebi.ac.uk/pdbe/api/doc/) `sequence_conservation/{pdb}/{entity}` – conservation per residue | REST API (JSON) | API | no | weekly | EMBL-EBI terms of use |

## Architecture

![Architecture](docs/diagrams/architecture.png)

`data/raw/` (untouched responses + `manifest.json`) → `data/staging/*.parquet`
(one table per source table) → integration (joins with row-count checks, business
rules) → 25 data tests (stop / quarantine / warn) → star schema in DuckDB
(`data/warehouse/cryptic_sites.duckdb`) → Dash dashboard.

Star schema – grain of `fact_residue`: **one modelled amino-acid residue of an apo
chain annotated in CryptoBench**. Dimensions: `dim_protein`, `dim_residue_type`,
`dim_family` (CATH superfamily). See [docs/diagrams/star_schema.png](docs/diagrams/star_schema.png).

## How to run (from a fresh clone)

Requires Python 3.10+ and internet access. No API key is needed.

```bash
git clone https://github.com/Peter650-bot/Data_engineering_project.git cryptic_site_pipeline
cd cryptic_site_pipeline
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # optional settings only (no secrets needed)

python run_pipeline.py --n-proteins 60   # quick run: first 60 apo structures (~2 min)
python run_pipeline.py                   # full run: all 1,107 apo structures (~15-20 min)
python dashboard/app.py                  # open http://127.0.0.1:8050
```

Other commands:

```bash
python run_pipeline.py --skip-extract    # re-run transform/test/load from the raw layer (~1-3 min)
python scripts/check_idempotency.py      # compare the last two runs' table fingerprints
pytest -q                                # unit tests
python scripts/make_figures.py           # report figures from the warehouse
python scripts/make_diagrams.py          # architecture and schema diagrams
python scripts/make_test_catalogue.py    # docs/data_tests.md from the test suite
python scripts/make_report_numbers.py    # docs/report/numbers.tex: every number in the report
scripts/screenshot_dashboard.sh python google-chrome   # docs/figures/dashboard*.png (needs Chrome)
```

### Report and presentation

`docs/report/report.tex` takes every number from the generated
`docs/report/numbers.tex`, so it always matches the last run. To compile it,
build an Overleaf project and upload it (Overleaf > New Project > Upload Project):

```bash
python scripts/make_report_numbers.py    # numbers from the last run
python scripts/make_overleaf_zip.py      # -> dist/overleaf_project.zip (flat layout, paths rewritten)
```

In Overleaf use pdfLaTeX with `report.tex` as the main document.

The presentation is a PowerPoint deck, `docs/slides/cryptic_sites_presentation.pptx`
(with a PDF export beside it), built from the same results with native charts and
speaker notes. To rebuild it after a run (needs Node.js):

```bash
python scripts/make_figures.py           # results.json, including the chart data
cd docs/slides && npm install && node make_slides.js
```

`run_pipeline.py` exits with 0 on success, 1 if a *stop* data test failed (the
warehouse keeps its previous version), 2 on any other error. Each run writes
`logs/run_<run_id>.log`, a row in `audit.run_log`, and refreshes `docs/evidence/`.

## What a run does

1. **Extract** (`src/extract/`) – full pull of every source, through one polite
   HTTP client (`src/common/http.py`: honest User-Agent, per-host rate limit,
   retries with exponential back-off on 429/5xx/network errors, `Retry-After`
   honoured, 404 recorded and not retried). Each response is written untouched
   (atomically) under `data/raw/`; `data/raw/manifest.json` lists source, URL,
   time, HTTP status, record count, size and SHA-256 of every file. Re-running
   overwrites the same paths and rewrites the manifest: nothing is duplicated.
2. **Stage** (`src/transform/staging.py`) – one Parquet table per source table:
   rename, cast, standardise, placeholders → null, de-duplicate, flag invalid rows.
   Relative solvent exposure is computed from the mmCIF coordinates
   (`src/transform/sasa.py`). Every staging table is profiled
   (`docs/evidence/profiling.md`).
3. **Integrate** (`src/transform/integrate.py`) – four left joins whose row counts
   are checked on every run (`audit.join_checks`) and the business rules
   ([docs/business_rules.md](docs/business_rules.md)).
4. **Test** (`src/quality/`) – 25 data tests ([docs/data_tests.md](docs/data_tests.md)):
   unique keys, not-null, accepted values, ranges, relationships, row counts,
   rules. Failing rows go to `audit.quarantine` with the test and the reason;
   the run checks that *entered = loaded + quarantined*.
5. **Load** (`src/load/`) – the star schema is rebuilt in one DuckDB transaction
   with deterministic surrogate keys, so a second run on the same raw data gives
   identical tables (fingerprints in `audit.run_log`,
   [docs/evidence/idempotency.md](docs/evidence/idempotency.md)).

## Repository layout

```
run_pipeline.py          one command: extract, stage, integrate, test, load
src/config.py            paths, URLs, politeness limits, business-rule constants
src/common/              HTTP client, raw layer + manifest, logging
src/extract/             one module per source (cryptobench, rcsb, pdbe) + orchestration
src/transform/           staging, SASA, integration (joins, rules), profiling
src/quality/             data-test framework, the test suite, quarantine
src/load/                star schema model, schema.sql, DuckDB loader
dashboard/app.py         the Dash application
tests/                   unit tests (pytest)
scripts/                 diagrams, figures, report numbers, idempotency check, test catalogue
docs/                    business rules, data tests, diagrams, figures, evidence, report, slides
.github/workflows/ci.yml continuous integration (unit tests + small end-to-end run)
data/, logs/             generated, not committed
```

## Configuration

All settings are optional and read from `.env` (see `.env.example`): a contact
address for the User-Agent, the number of proteins, rate limits and workers, and
the data directory. No secret is required by any source; `.env` is git-ignored.
