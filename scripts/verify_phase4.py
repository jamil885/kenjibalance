#!/usr/bin/env python3
import json
import sqlite3
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require_text(path: Path, *needles: str) -> None:
    text = path.read_text(encoding="utf-8")
    missing = [needle for needle in needles if needle not in text]
    if missing:
        raise SystemExit(f"{path.relative_to(ROOT)}: faltan marcadores {missing}")


def main() -> int:
    suite = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "tests"), "-p", "test_*.py", "-q"],
        cwd=ROOT,
        check=False,
    )
    if suite.returncode:
        return suite.returncode

    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    for name in ("0001_foundation.sql", "0002_accounting_engine.sql", "0003_operations.sql", "0004_banking.sql"):
        db.executescript((ROOT / "database" / "migrations" / name).read_text(encoding="utf-8"))

    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    views = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='view'")}
    triggers = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
    required_tables = {
        "bank_accounts", "bank_import_batches", "bank_import_rows", "bank_transactions",
        "bank_transaction_matches", "reconciliations", "reconciliation_items",
    }
    if missing := required_tables - tables:
        raise SystemExit(f"Fase 4 incompleta; faltan tablas: {sorted(missing)}")
    if "bank_transactions_status" not in views:
        raise SystemExit("Fase 4 incompleta; falta bank_transactions_status")
    for trigger in ["bank_transaction_import_requires_preview", "bank_match_ledger_account_guard", "reconciled_match_is_immutable_delete"]:
        if trigger not in triggers:
            raise SystemExit(f"Fase 4 incompleta; falta trigger {trigger}")

    forbidden = {"tax_rules", "tax_periods", "tax_declarations", "export_jobs", "report_snapshots"}
    if premature := forbidden & tables:
        raise SystemExit(f"Fases posteriores adelantadas accidentalmente: {sorted(premature)}")

    cargo = tomllib.loads((ROOT / "Cargo.toml").read_text(encoding="utf-8"))
    members = set(cargo["workspace"]["members"])
    for member in ["crates/banking-domain", "crates/banking-application", "crates/importing-domain", "crates/importing-application"]:
        if member not in members:
            raise SystemExit(f"workspace incompleto: falta {member}")

    require_text(ROOT / "crates" / "banking-application" / "src" / "service.rs", "stage_import", "confirm_import", "match_transaction", "start_reconciliation", "complete_reconciliation")
    require_text(ROOT / "crates" / "importing-application" / "src" / "lib.rs", "ReaderBuilder", "open_workbook_auto", "prepare_bank_import", "Sha256")
    require_text(ROOT / "crates" / "persistence-sqlite" / "src" / "banking.rs", "TransactionBehavior::Immediate", "bank_transaction_matches", "reconciliation_items")
    require_text(ROOT / "apps" / "desktop" / "src" / "app" / "App.tsx", 'route === "/bancos"', "<BankingPage />")
    require_text(ROOT / "apps" / "desktop" / "src-tauri" / "src" / "lib.rs", "inspect_bank_import_file", "preview_bank_import", "confirm_bank_import", "match_bank_transaction", "complete_reconciliation")

    normalizer = (ROOT / "crates" / "importing-domain" / "src" / "normalize.rs").read_text(encoding="utf-8")
    if "f64" in normalizer or "f32" in normalizer:
        raise SystemExit("Import Engine usa floating point para importes; violación de integridad monetaria")

    package = json.loads((ROOT / "apps" / "desktop" / "package.json").read_text(encoding="utf-8"))
    if "@tauri-apps/plugin-sql" in package.get("dependencies", {}):
        raise SystemExit("frontend no debe tener acceso SQL directo")
    if "@tauri-apps/plugin-dialog" not in package.get("dependencies", {}):
        raise SystemExit("falta selector nativo de archivos")

    xlsx = ROOT / "tests" / "fixtures" / "banking" / "statement_sample.xlsx"
    if not zipfile.is_zipfile(xlsx):
        raise SystemExit("fixture XLSX inválido")

    db.close()
    print("\nPhase 4 Banking OK")
    print(f"- tablas Banking: {len(required_tables)} + vista bank_transactions_status")
    print("- importación: staging + preview obligatorio + confirmación explícita")
    print("- formatos: CSV + XLSX/XLS/XLSB/ODS adapters")
    print("- matching: movimiento externo ↔ línea contable existente")
    print("- conciliación: historial e inmutabilidad al completar")
    print("- money parsing: sin f32/f64")
    print("- phase guard: sin tablas de Reports/Export/Fiscal")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
