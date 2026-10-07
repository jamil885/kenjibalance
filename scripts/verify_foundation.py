#!/usr/bin/env python3
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    migration = ROOT / "database" / "migrations" / "0001_foundation.sql"
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(migration.read_text(encoding="utf-8"))

    required_tables = {"users", "organizations", "organization_members", "app_settings"}
    tables = {
        row[0]
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    missing = required_tables - tables
    if missing:
        raise SystemExit(f"Foundation incompleto; faltan tablas: {sorted(missing)}")

    tauri_config = json.loads(
        (ROOT / "apps" / "desktop" / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8")
    )
    if tauri_config["identifier"] != "com.kenjibalance.desktop":
        raise SystemExit("Identifier Tauri inesperado")

    forbidden = {"accounts", "accounting_periods", "journal_entries", "journal_entry_lines"}
    premature = tables & forbidden
    if premature:
        raise SystemExit(f"Fase 2 adelantada accidentalmente: {sorted(premature)}")

    print("Foundation OK")
    print(f"- tablas de plataforma: {', '.join(sorted(required_tables))}")
    print("- phase guard: sin tablas contables de Fase 2")
    print(f"- Tauri identifier: {tauri_config['identifier']}")
    print("- SQLite foreign keys: habilitadas en verificación")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
