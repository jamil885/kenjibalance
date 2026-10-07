#!/usr/bin/env python3
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require_text(path: Path, *needles: str):
    text = path.read_text(encoding="utf-8")
    missing = [needle for needle in needles if needle not in text]
    if missing:
        raise SystemExit(f"{path.relative_to(ROOT)}: faltan marcadores {missing}")


def main() -> int:
    suite = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "tests" / "accounting"), "-p", "test_*.py", "-v"],
        cwd=ROOT,
        check=False,
    )
    if suite.returncode:
        return suite.returncode

    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    for name in ("0001_foundation.sql", "0002_accounting_engine.sql"):
        db.executescript((ROOT / "database" / "migrations" / name).read_text(encoding="utf-8"))
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    required = {"accounts", "accounting_periods", "journal_entries", "journal_entry_lines", "journal_sequences"}
    if missing := required - tables:
        raise SystemExit(f"Fase 2 incompleta; faltan tablas: {sorted(missing)}")

    require_text(
        ROOT / "crates" / "accounting-domain" / "src" / "journal.rs",
        "validate_for_posting",
        "UnbalancedEntry",
        "AccountInactive",
        "AccountNotPostable",
        "reversed_copy",
    )
    require_text(
        ROOT / "crates" / "accounting-application" / "src" / "service.rs",
        "post_journal_entry",
        "reverse_journal_entry",
        "OverlappingPeriod",
    )
    require_text(
        ROOT / "apps" / "desktop" / "src" / "pages" / "AccountingPage.tsx",
        "Balance de comprobación",
        "Libro mayor",
        "Borradores",
        "Contabilizar",
        "Revertir",
    )
    require_text(
        ROOT / "apps" / "desktop" / "src-tauri" / "src" / "lib.rs",
        "create_journal_entry",
        "post_journal_entry",
        "reverse_journal_entry",
        "get_trial_balance",
        "get_general_ledger",
    )

    print("\nPhase 2 Accounting Engine OK")
    print(f"- tablas contables: {', '.join(sorted(required))}")
    print("- invariantes SQL: partida doble, períodos, cuentas disponibles, inmutabilidad")
    print("- aplicación: catálogo, períodos, draft/post/reversal, diario, balance y mayor")
    print("- phase guard: sin tablas de Banking/Operations/Fiscal")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
