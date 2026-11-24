import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Phase4StructureTests(unittest.TestCase):
    def test_workspace_contains_banking_and_importing_layers(self):
        cargo = tomllib.loads((ROOT / "Cargo.toml").read_text(encoding="utf-8"))
        members = set(cargo["workspace"]["members"])
        for member in [
            "crates/banking-domain",
            "crates/banking-application",
            "crates/importing-domain",
            "crates/importing-application",
        ]:
            self.assertIn(member, members)

    def test_migration_runner_registers_phase4(self):
        source = (ROOT / "crates/persistence-sqlite/src/lib.rs").read_text(encoding="utf-8")
        self.assertRegex(source, r'version:\s*4,\s*name:\s*"banking"')
        self.assertIn("0004_banking.sql", source)
        self.assertRegex(source, r"assert_eq!\(count,\s*(?:[4-9]|[1-9][0-9]+)\)")

    def test_import_engine_has_preview_mapping_csv_and_spreadsheet_adapters(self):
        importing = (ROOT / "crates/importing-application/src/lib.rs").read_text(encoding="utf-8")
        domain = (ROOT / "crates/importing-domain/src/normalize.rs").read_text(encoding="utf-8")
        for marker in [
            "ReaderBuilder",
            "open_workbook_auto",
            "inspect",
            "prepare_bank_import",
            "sheet_names",
            "worksheet_range",
        ]:
            self.assertIn(marker, importing)
        models = (ROOT / "crates/importing-domain/src/models.rs").read_text(encoding="utf-8")
        for marker in [
            "suggest_bank_mapping",
            "normalize_bank_table",
            "parse_money_minor_signed",
            "possible_duplicate",
        ]:
            self.assertTrue(marker in domain or marker in models)
        self.assertNotIn("f64", domain, "financial parsing must not use binary floating point")

    def test_banking_service_does_not_create_journal_entries_on_import(self):
        service = (ROOT / "crates/banking-application/src/service.rs").read_text(encoding="utf-8")
        self.assertIn("stage_import", service)
        self.assertIn("confirm_import", service)
        self.assertNotIn("JournalEntry", service)
        self.assertNotIn("post_journal_entry", service)

    def test_sql_requires_preview_before_import(self):
        sql = (ROOT / "database/migrations/0004_banking.sql").read_text(encoding="utf-8")
        self.assertIn("bank_transaction_import_requires_preview", sql)
        self.assertIn("bank_import_requires_previewed_valid_row", sql)
        self.assertIn("bank_transaction_matches", sql)
        self.assertIn("reconciliation_items", sql)

    def test_phase4_has_banking_page_and_commands(self):
        app = (ROOT / "apps/desktop/src/app/App.tsx").read_text(encoding="utf-8")
        tauri = (ROOT / "apps/desktop/src-tauri/src/lib.rs").read_text(encoding="utf-8")
        self.assertIn('route === "/bancos"', app)
        self.assertIn("<BankingPage />", app)
        for command in [
            "create_bank_account",
            "inspect_bank_import_file",
            "preview_bank_import",
            "confirm_bank_import",
            "match_bank_transaction",
            "start_reconciliation",
            "complete_reconciliation",
        ]:
            self.assertIn(f"fn {command}", tauri)
            self.assertIn(f"            {command},", tauri)

    def test_no_phase5_or_fiscal_tables_in_banking_migration(self):
        sql = (ROOT / "database/migrations/0004_banking.sql").read_text(encoding="utf-8").lower()
        for marker in [
            "create table tax_rules",
            "create table tax_declarations",
            "create table export_jobs",
            "create table report_snapshots",
        ]:
            self.assertNotIn(marker, sql)


if __name__ == "__main__":
    unittest.main()
