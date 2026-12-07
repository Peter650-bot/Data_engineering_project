# Data tests

Generated from `src/quality/suite.py` by `scripts/make_test_catalogue.py`. All tests run on every
pipeline run; results are stored in `audit.test_results`, set-aside rows in `audit.quarantine`.

Severity: **stop** = the run fails before loading (the warehouse keeps its previous version); **quarantine** = failing rows are moved to `audit.quarantine` with the reason; **warn** = counted and logged.

## Stage A - integrated tables, before modelling

| # | test | kind | table | severity | what it checks |
|---|---|---|---|---|---|
| 1 | `residue_key_not_null` | not_null | `int_residue` | quarantine | residue key (pdb, chain, number) not null |
| 2 | `residue_key_unique` | unique | `int_residue` | stop | one row per residue key |
| 3 | `residue_type_accepted` | accepted_values | `int_residue` | quarantine | residue type is one of the 20 standard amino acids |
| 4 | `rel_exposure_in_range` | range | `int_residue` | quarantine | relative exposure in [0.0, 1.5] |
| 5 | `conservation_present_in_range` | range | `int_residue` | quarantine | conservation score present and in [0, 9] |
| 6 | `protein_label_match_rate` | rule | `int_residue` | quarantine | protein gate: >= 80% of labels match (BR5) |
| 7 | `protein_has_conservation` | rule | `int_residue` | quarantine | protein gate: entity has PDBe conservation (BR5) |
| 8 | `label_union_rule` | rule | `int_residue` | stop | is_cryptic follows the union rule (BR1) |
| 9 | `label_selection_parseable` | accepted_values | `stg_cryptobench_pocket_residue` | quarantine | pocket selection parses as CHAIN_NUMBER[ICODE] |
| 10 | `label_found_in_structure` | relationship | `int_label` | quarantine | every labelled residue exists in the apo structure |
| 11 | `label_chain_in_apo_chains` | relationship | `stg_cryptobench_pocket_residue` | warn | pocket residue chain is one of the pair's apo chains |
| 12 | `one_family_per_residue` | unique | `int_residue` | warn | a residue lies in at most one CATH domain (BR2) |
| 13 | `protein_has_cryptic_residue` | rule | `int_protein` | warn | each chain keeps at least one cryptic residue |
| 14 | `experimental_method_known` | accepted_values | `int_protein` | warn | experimental method is a known PDB method |
| 15 | `target_chain_has_residues` | relationship | `int_missing_chains` | warn | every CryptoBench chain has modelled residues |
| 16 | `pdbe_index_within_sequence` | range | `stg_pdbe_conservation` | warn | PDBe sequence index within 1..RCSB sequence length |
| 17 | `residue_row_count_min` | row_count | `int_residue` | stop | at least one residue reaches integration |

## Stage B - star schema, before loading

| # | test | kind | table | severity | what it checks |
|---|---|---|---|---|---|
| 1 | `fact_pk_unique` | unique | `fact_residue` | stop | residue_key unique |
| 2 | `fact_grain_unique` | unique | `fact_residue` | stop | one row per (protein, auth_seq_id, ins_code) |
| 3 | `fact_measures_not_null` | not_null | `fact_residue` | stop | exposure, conservation and label not null |
| 4 | `fact_protein_fk` | relationship | `fact_residue` | stop | every fact row has its dim_protein row |
| 5 | `fact_residue_type_fk` | relationship | `fact_residue` | stop | every fact row has its dim_residue_type row |
| 6 | `fact_family_fk` | relationship | `fact_residue` | stop | every fact row has its dim_family row |
| 7 | `dim_protein_nk_unique` | unique | `dim_protein` | stop | (pdb_id, auth_chain) unique |
| 8 | `rows_reconcile` | row_count | `row_reconciliation` | stop | entered = loaded + quarantined |

Total: 25 tests; kinds covered: accepted_values, not_null, range, relationship, row_count, rule, unique.
