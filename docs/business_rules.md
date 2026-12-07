# Business rules

Every derived field of the warehouse comes from one of these rules. Each rule
names the code that applies it and the test that checks it. Constants live in
`src/config.py`. The rules also answer the points raised in the review of the
revised proposal (noted as *Review n*).

## BR1 – The cryptic label is the union over holo partners (*Review 3*)

One apo chain has several holo partners in CryptoBench (1a4u B has 13, with pockets of 6 to 37 residues),
each listing the apo residues that line its pocket. **A residue is cryptic if at
least one holo partner marks it** (the union). The number of partners that mark
it is kept as `n_partners_marking`, and `label_support = n_partners_marking /
n_holo_partners`, so a stricter rule (for example, a majority) can be applied in
a query without re-running the pipeline.

* Code: `integrate.build_labels`, `integrate.is_cryptic_rule`
* Tests: `label_union_rule` (stop) checks `is_cryptic == (n_partners_marking >= 1)`
  and `n_partners_marking <= n_holo_partners` on every row;
  `label_found_in_structure` (quarantine) sets aside labels that point at no
  modelled residue; `label_selection_parseable` (quarantine).

Residue keys: CryptoBench writes `CHAIN_NUMBER[ICODE]` in author numbering
(`B_60A` has insertion code A). The key used everywhere is
`(pdb_id, auth_chain, auth_seq_id, ins_code)`.

## BR2 – One CATH family per residue, from the domain ranges (*Review 1*)

CATH classifies domains, not chains: a chain with two domains can belong to two
superfamilies. RCSB gives, for each chain, its CATH domains with their residue
ranges (`beg_seq_id`..`end_seq_id`, in entity-sequence numbering). **Each residue
gets the superfamily of the domain whose range contains its `label_seq_id`.**

* A residue inside no domain (linkers, termini, unclassified chains) gets the
  family `UNASSIGNED` (family_key 0).
* A residue inside two overlapping domains keeps the domain with the lowest
  domain id; such residues are counted by the warn test `one_family_per_residue`.
* The fact table's unique grain (`fact_grain_unique`, stop) guarantees that each
  residue carries exactly one family after the join.
* Code: `integrate.assign_family` (interval join J4, row count checked).

## BR3 – Relative solvent exposure (*Review 5*)

* Tool: Shrake–Rupley, implemented in `src/transform/sasa.py` (vectorised with
  SciPy KD-trees; validated against analytic cases in `tests/test_sasa.py`).
* Atoms: heavy atoms of all amino-acid polymer residues of the CryptoBench
  chains of the apo entry, computed together (model 1, alternate conformations
  reduced to the first, hydrogens, waters, ions and ligands removed).
* Radii: Bondi van der Waals radii (C 1.70, N 1.55, O 1.52, S 1.80, Se 1.90 Å;
  other elements 1.80 Å). Probe radius **1.4 Å**. **100** test points per atom
  (golden-spiral sphere).
* Relative exposure = residue SASA / theoretical maximum SASA of its type from
  **Tien et al. (2013)** (ALA 129 … TRP 285 Å²; full table in `src/config.py`,
  also stored in `dim_residue_type.max_asa_a2`).
* `exposure_class` = `buried` if relative exposure < **0.25**, else `exposed`.
* The theoretical maxima are for a residue in a Gly-X-Gly tripeptide, so a
  terminal or isolated residue can exceed 1.0; values up to **1.5** are accepted
  and anything outside [0, 1.5] is quarantined (`rel_exposure_in_range`).

## BR4 – Modified residues take their parent's type

Selenomethionine (MSE) and other modified amino acids are kept under their
parent standard amino acid (MSE → MET), using the parent code in gemmi's
chemical-component table; the observed name stays in `resname_observed` and
`is_modified` is true. A residue with no known parent (UNK) has no type and is
quarantined by `residue_type_accepted`. Its atoms still take part in the SASA
calculation, because they are physically there.

## BR5 – Protein-level gates

A protein (apo chain) is set aside **as a whole** (all its residues go to the
quarantine table with the protein-level reason) if:

* fewer than **80 %** of its labelled residues match a modelled residue
  (`protein_label_match_rate`), because the labels and the coordinates then
  disagree too much to trust either; or
* PDBe has no conservation data for its entity (`protein_has_conservation`).

## BR6 – Minimum family size for the per-family comparison (*Review 2*)

Most CATH superfamilies hold one or two proteins. A family appears in the
per-family comparison only if it has at least **5 proteins** with loaded
residues (`MIN_PROTEINS_PER_FAMILY`; the dashboard slider can change it), and the
number of proteins is shown next to every difference.
The exposure difference is a difference of **medians**; the conservation difference is a
difference of **means**, because the PDBe score is a small integer (0 for 68 % of residues, 0 or 1 for 91 %) and
the median difference is almost always exactly 0 or 1.

## BR7 – Enrichment of a residue type

`enrichment(type) = share of the type among cryptic residues / share of the type
among the other residues`; shown as log2 so that over- and
under-representation are symmetric around 0.

## Residues without coordinates (*Review 4*)

PDBe scores the whole entity sequence, but the structure lacks the residues that
were not modelled. **The fact table holds modelled residues only** (it is built
from the coordinates). Unmodelled positions stay in `stg_pdbe_conservation`, are
counted per chain in `dim_protein.n_unmodelled_residues`, and are reported in
`audit.row_counts` (`pdbe_positions_without_coordinates`,
`unmodelled_residues_total`). The reverse case, a modelled residue with no PDBe
score, is quarantined by `conservation_present_in_range`.
