"""Draw docs/diagrams/architecture.png and docs/diagrams/star_schema.png.

    python scripts/make_diagrams.py
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "diagrams"
INK, INK2, LINE = "#191919", "#555555", "#9a9a9a"
LAYER = {"source": "#eaf2fc", "raw": "#fdf0e8", "staging": "#e8f7f2", "wh": "#efeafc", "serve": "#f4f4f4"}
EDGE = {"source": "#257de0", "raw": "#f47230", "staging": "#00a888", "wh": "#6a4ce2", "serve": "#666666"}


def box(ax, x, y, w, h, title, body, kind, title_size=10.5, body_size=8.3):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc=LAYER[kind], ec=EDGE[kind], lw=1.4))
    ax.text(x + 0.12, y + h - 0.14, title, ha="left", va="top", fontsize=title_size, weight="bold", color=INK)
    ax.text(x + 0.12, y + h - 0.48, body, ha="left", va="top", fontsize=body_size, color=INK2, linespacing=1.35,
            family="monospace")


def arrow(ax, x1, y1, x2, y2, label=None):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=12, color=LINE, lw=1.3,
                                 shrinkA=2, shrinkB=2))
    if label:
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.08, label, ha="center", va="bottom", fontsize=7.5, color=INK2)


def architecture():
    fig, ax = plt.subplots(figsize=(15, 7.6))
    ax.set_xlim(0, 20)
    ax.set_ylim(0, 10)
    ax.axis("off")
    cols = [(0.2, "SOURCES"), (4.3, "RAW LAYER  data/raw/"), (8.4, "STAGING  (Parquet)"),
            (12.6, "WAREHOUSE  DuckDB"), (16.8, "SERVE")]
    for x, t in cols:
        ax.text(x, 9.75, t, fontsize=10, weight="bold", color=INK2)
    # sources
    box(ax, 0.2, 7.1, 3.6, 2.3, "CryptoBench (file)", "osf.io dataset.json\nMIT, static (2024)\napo/holo pairs,\npocket residues", "source")
    box(ax, 0.2, 3.9, 3.6, 2.9, "RCSB PDB (API + files)", "data.rcsb.org/rest/v1\n entry, polymer_entity,\n polymer_entity_instance\nfiles.rcsb.org mmCIF\nCC0, weekly", "source")
    box(ax, 0.2, 1.3, 3.6, 2.3, "PDBe API", "sequence_conservation\n/{pdb}/{entity}\nEMBL-EBI terms, weekly", "source")
    # raw
    box(ax, 4.3, 1.3, 3.6, 8.1, "Untouched responses", "cryptobench/\n  dataset.json\nrcsb_api/\n  entry/*.json\n  polymer_entity/*.json\n"
        "  polymer_entity_instance/\nrcsb_mmcif/*.cif.gz\npdbe_api/conservation/\n\nmanifest.json\n  source, URL, time,\n  HTTP status, records,\n  bytes, sha256\n\n"
        "atomic writes; 404s and\nfailures recorded,\nnever cached", "raw")
    for y in (8.2, 5.3, 2.4):
        arrow(ax, 3.85, y, 4.25, y)
    ax.text(2.0, 0.55, "polite HTTP: honest User-Agent, per-host rate limit,\nretries + back-off on 429/5xx, Retry-After",
            ha="center", fontsize=7.8, color=INK2)
    # staging
    box(ax, 8.4, 5.0, 3.7, 4.4, "One table per source table", "stg_cryptobench_pair\nstg_cryptobench_pocket_residue\nstg_rcsb_entry\nstg_rcsb_chain\n"
        "stg_rcsb_cath_domain\nstg_pdbe_conservation\nstg_structure_residue\n  (+ Shrake-Rupley SASA)\n\nrename, cast, standardise,\nplaceholders -> null,\ndedupe, flag invalid", "staging", body_size=7.8)
    box(ax, 8.4, 1.3, 3.7, 3.4, "Integrate + test", "J1..J4 left joins,\nrow counts checked\nBR1 label (union)\nBR2 family (CATH range)\nBR3 exposure  BR5 gates\n\n25 data tests:\nstop / quarantine / warn", "staging", body_size=7.8)
    arrow(ax, 7.95, 6.5, 8.35, 6.5, "profile")
    arrow(ax, 10.25, 4.98, 10.25, 4.72)
    # warehouse
    box(ax, 12.6, 4.6, 3.7, 4.8, "Star schema", "fact_residue\n  grain: one modelled\n  residue of an apo chain\ndim_protein\ndim_residue_type\ndim_family (CATH)\n\n"
        "rebuilt in ONE transaction,\ndeterministic keys\n-> re-run = same tables", "wh", body_size=7.8)
    box(ax, 12.6, 1.3, 3.7, 3.0, "audit schema", "quarantine (+ reason)\ntest_results\nrow_counts\njoin_checks\nrun_log (fingerprints)", "wh", body_size=7.8)
    arrow(ax, 12.15, 3.0, 12.55, 6.5, "load")
    arrow(ax, 12.15, 2.4, 12.55, 2.4, "audit")
    # serve
    box(ax, 16.8, 5.4, 3.0, 4.0, "Dash app", "dashboard/app.py\nKPI tiles\nexposure, conservation\nenrichment by type\nper-family differences\n(min 5 proteins)\nquarantine table", "serve", body_size=7.8)
    box(ax, 16.8, 1.3, 3.0, 3.6, "run_pipeline.py", "one command:\nextract -> stage ->\nintegrate -> test -> load\nlogs/run_<id>.log\n\nCI: GitHub Actions", "serve", body_size=7.8)
    arrow(ax, 16.35, 7.0, 16.75, 7.0, "read-only")
    fig.savefig(OUT / "architecture.png", dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def table(ax, x, y, name, cols, kind, w=4.4):
    h = 0.42 + 0.3 * len(cols)
    ax.add_patch(FancyBboxPatch((x, y - h), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc=LAYER[kind], ec=EDGE[kind], lw=1.4))
    ax.text(x + 0.12, y - 0.1, name, ha="left", va="top", fontsize=10.5, weight="bold", color=INK)
    for i, c in enumerate(cols):
        ax.text(x + 0.14, y - 0.5 - 0.3 * i, c, ha="left", va="top", fontsize=8, family="monospace", color=INK2)
    return h


def star_schema():
    fig, ax = plt.subplots(figsize=(13.5, 6.4))
    ax.set_xlim(0, 17)
    ax.set_ylim(3.3, 11)
    ax.axis("off")
    table(ax, 6.0, 9.4, "fact_residue", [
        "PK residue_key", "FK protein_key", "FK residue_type_key", "FK family_key", "auth_seq_id, ins_code",
        "label_seq_id", "resname_observed, is_modified", "cath_domain_id", "is_cryptic          (BR1)",
        "n_partners_marking, label_support", "sasa_a2", "rel_exposure        (BR3)", "exposure_class",
        "conservation_score"], "wh", w=4.8)
    ax.text(8.4, 4.5, "grain: one modelled amino-acid residue\nof an apo chain annotated in CryptoBench",
            ha="center", va="top", fontsize=9.5, style="italic", color=INK)
    table(ax, 0.2, 10.6, "dim_protein", [
        "PK protein_key", "pdb_id, auth_chain (NK)", "entity_id, asym_id", "uniprot_id, organism, title",
        "method, resolution_a", "release_date, release_year", "pfam_id, pfam_name", "seq_length",
        "n_observed / n_unmodelled", "n_holo_partners", "n_labelled, label_match_rate",
        "n_residues_loaded, n_cryptic_loaded"], "source", w=4.6)
    table(ax, 12.2, 10.6, "dim_residue_type", [
        "PK residue_type_key", "code3 (NK), code1, name", "polarity, charge", "size_class, is_aromatic",
        "kd_hydropathy", "max_asa_a2 (Tien 2013)"], "staging", w=4.6)
    table(ax, 12.2, 5.6, "dim_family", [
        "PK family_key (0 = UNASSIGNED)", "superfamily_id (NK, CATH)", "superfamily_name", "class_id, class_name",
        "architecture_id, _name", "topology_id, _name"], "raw", w=4.6)
    for (x1, y1, x2, y2, lab) in [(6.0, 8.6, 4.8, 8.6, "N : 1"), (10.8, 8.6, 12.2, 8.6, "N : 1"),
                                  (10.8, 5.6, 12.2, 4.6, "N : 1")]:
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=12, color=LINE, lw=1.3))
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.1, lab, ha="center", fontsize=8, color=INK2)
    fig.savefig(OUT / "star_schema.png", dpi=170, bbox_inches="tight", facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    architecture()
    star_schema()
    print("wrote", OUT / "architecture.png", OUT / "star_schema.png")
