#!/usr/bin/env python3
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require_text(path: Path, *needles: str) -> None:
    text = path.read_text(encoding="utf-8")
    missing = [needle for needle in needles if needle not in text]
    if missing:
        raise SystemExit(f"{path.relative_to(ROOT)}: faltan marcadores {missing}")


def main() -> int:
    suite = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            str(ROOT / "tests"),
            "-p",
            "test_*.py",
            "-q",
        ],
        cwd=ROOT,
        check=False,
    )
    if suite.returncode:
        return suite.returncode

    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    for name in ("0001_foundation.sql", "0002_accounting_engine.sql", "0003_operations.sql"):
        db.executescript((ROOT / "database" / "migrations" / name).read_text(encoding="utf-8"))

    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    views = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='view'")}
    required_tables = {
        "customers",
        "suppliers",
        "operations",
        "assets",
        "asset_depreciations",
        "liabilities",
        "equity_movements",
        "receivables",
        "receivable_payments",
        "payables",
        "payable_payments",
    }
    required_views = {"receivables_summary", "payables_summary"}
    if missing := required_tables - tables:
        raise SystemExit(f"Fase 3 incompleta; faltan tablas: {sorted(missing)}")
    if missing := required_views - views:
        raise SystemExit(f"Fase 3 incompleta; faltan vistas: {sorted(missing)}")

    forbidden = {
        "bank_accounts",
        "bank_transactions",
        "reconciliations",
        "tax_rules",
        "tax_periods",
        "tax_declarations",
    }
    if premature := forbidden & tables:
        raise SystemExit(f"Fases posteriores adelantadas accidentalmente: {sorted(premature)}")

    require_text(
        ROOT / "crates" / "operations-application" / "src" / "service.rs",
        "validate_for_posting",
        "record_operation",
        "register_asset",
        "record_asset_depreciation",
        "create_receivable",
        "record_receivable_payment",
        "create_payable",
        "record_payable_payment",
    )
    require_text(
        ROOT / "crates" / "persistence-sqlite" / "src" / "operations.rs",
        "TransactionBehavior::Immediate",
        "insert_entry_draft",
        "insert_lines",
        "take_next_entry_number",
        "commit_with_journal",
    )
    require_text(
        ROOT / "apps" / "desktop" / "src" / "app" / "App.tsx",
        "OperationsPage",
        "OpenItemsPage",
        "AssetsPage",
        'route === "/operaciones"',
        'route === "/cuentas-por-cobrar"',
        'route === "/cuentas-por-pagar"',
        'route === "/activos"',
    )
    require_text(
        ROOT / "apps" / "desktop" / "src-tauri" / "src" / "lib.rs",
        "record_operation",
        "register_asset",
        "record_asset_depreciation",
        "register_liability",
        "record_equity_movement",
        "create_receivable",
        "record_receivable_payment",
        "create_payable",
        "record_payable_payment",
    )

    db.close()
    print("\nPhase 3 Operations OK")
    print(f"- tablas operativas: {len(required_tables)}")
    print(f"- vistas de saldos abiertos: {', '.join(sorted(required_views))}")
    print("- atomicidad: asiento + operación en una transacción SQLite")
    print("- operaciones: ingresos, costos, gastos, activos, pasivos y patrimonio")
    print("- cartera: CxC/CxP con cobros/pagos y bloqueo de sobrepagos")
    print("- phase guard: sin tablas Banking/Fiscal")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
