"""Proof that a re-run changes nothing: compare the last two successful runs.

Reads audit.run_log, compares the per-table fingerprints (row count + hash of
every row) of the two most recent successful runs on the same targets, writes
docs/evidence/idempotency.md, and exits 1 if any table differs.

    python scripts/check_idempotency.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import config  # noqa: E402
from src.load.warehouse import connect  # noqa: E402


def main() -> int:
    con = connect(read_only=True)
    runs = con.execute("""
        SELECT run_id, mode, n_targets, residues_entered, residues_loaded, residues_quarantined, fingerprints
        FROM audit.run_log WHERE status = 'success' ORDER BY started_at_utc DESC LIMIT 2
    """).fetchall()
    con.close()
    if len(runs) < 2:
        print("need two successful runs in audit.run_log")
        return 1
    (new, old) = runs
    f_new, f_old = json.loads(new[6]), json.loads(old[6])
    lines = ["# Idempotency check", "",
             f"Compares the two most recent successful runs in `audit.run_log`: `{old[0]}` ({old[1]}) "
             f"and `{new[0]}` ({new[1]}).", "",
             "| table | run " + old[0] + " | run " + new[0] + " | same |", "|---|---|---|---|"]
    same = True
    for t in sorted(set(f_new) | set(f_old)):
        ok = f_new.get(t) == f_old.get(t)
        same &= ok
        lines.append(f"| {t} | `{f_old.get(t)}` | `{f_new.get(t)}` | {'yes' if ok else '**NO**'} |")
    lines += ["", f"Rows entered / loaded / quarantined: {old[3]:,} / {old[4]:,} / {old[5]:,} (first) and "
              f"{new[3]:,} / {new[4]:,} / {new[5]:,} (second).", "",
              "Fingerprint = `row count:bit_xor(hash(row))` over every row of the table.", "",
              f"**Result: {'identical - the re-run changed nothing.' if same else 'DIFFERENT'}**", ""]
    config.EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    (config.EVIDENCE_DIR / "idempotency.md").write_text("\n".join(lines))
    print("\n".join(lines))
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
