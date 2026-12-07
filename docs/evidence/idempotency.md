# Idempotency check

Compares the two most recent successful runs in `audit.run_log`: `20261206T182656Z` (skip-extract) and `20261206T182753Z` (full).

| table | run 20261206T182656Z | run 20261206T182753Z | same |
|---|---|---|---|
| dim_family | `527:15231450660826472315` | `527:15231450660826472315` | yes |
| dim_protein | `1276:15249171875330048468` | `1276:15249171875330048468` | yes |
| dim_residue_type | `20:3202437392000990159` | `20:3202437392000990159` | yes |
| fact_residue | `372416:9328748104368283483` | `372416:9328748104368283483` | yes |

Rows entered / loaded / quarantined: 374,438 / 372,416 / 2,022 (first) and 374,438 / 372,416 / 2,022 (second).

Fingerprint = `row count:bit_xor(hash(row))` over every row of the table.

**Result: identical - the re-run changed nothing.**
