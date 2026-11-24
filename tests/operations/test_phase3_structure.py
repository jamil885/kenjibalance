import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Phase3StructureTests(unittest.TestCase):
    def test_workspace_contains_operations_layers(self):
        cargo = tomllib.loads((ROOT / "Cargo.toml").read_text(encoding="utf-8"))
        members = set(cargo["workspace"]["members"])
        self.assertIn("crates/operations-domain", members)
        self.assertIn("crates/operations-application", members)

    def test_migration_runner_registers_phase3(self):
        source = (ROOT / "crates" / "persistence-sqlite" / "src" / "lib.rs").read_text(encoding="utf-8")
        self.assertRegex(source, r'version:\s*3,\s*name:\s*"operations"')
        self.assertIn("0003_operations.sql", source)
        self.assertRegex(source, r'version:\s*3,\s*name:\s*"operations"')

    def test_operations_use_accounting_engine_and_atomic_persistence(self):
        service = (ROOT / "crates" / "operations-application" / "src" / "service.rs").read_text(encoding="utf-8")
        persistence = (ROOT / "crates" / "persistence-sqlite" / "src" / "operations.rs").read_text(encoding="utf-8")
        self.assertIn("validate_for_posting", service)
        self.assertIn("JournalEntry", service)
        self.assertIn("transaction_with_behavior(TransactionBehavior::Immediate)", persistence)
        self.assertIn("insert_entry_draft", persistence)
        self.assertIn("insert_business(&tx)", persistence)
        self.assertLess(persistence.index("status='posted'"), persistence.index("insert_business(&tx)"))
        self.assertLess(persistence.index("insert_business(&tx)"), persistence.index("tx.commit()"))

    def test_phase3_routes_are_real_pages(self):
        app = (ROOT / "apps" / "desktop" / "src" / "app" / "App.tsx").read_text(encoding="utf-8")
        for route, marker in [
            ("/operaciones", "<OperationsPage />"),
            ("/cuentas-por-cobrar", '<OpenItemsPage mode="receivable" />'),
            ("/cuentas-por-pagar", '<OpenItemsPage mode="payable" />'),
            ("/activos", "<AssetsPage />"),
        ]:
            self.assertIn(f'route === "{route}"', app)
            self.assertIn(marker, app)

    def test_tauri_exposes_phase3_commands(self):
        source = (ROOT / "apps" / "desktop" / "src-tauri" / "src" / "lib.rs").read_text(encoding="utf-8")
        for command in [
            "record_operation", "register_asset", "record_asset_depreciation", "register_liability",
            "record_equity_movement", "create_receivable", "record_receivable_payment",
            "create_payable", "record_payable_payment",
        ]:
            self.assertRegex(source, rf"fn\s+{command}\b")
            self.assertIn(f"            {command},", source)
        self.assertIn('operations_engine: "phase_3"', source)

    def test_no_phase4_or_fiscal_implementation_leaked_into_phase3(self):
        migration = (ROOT / "database" / "migrations" / "0003_operations.sql").read_text(encoding="utf-8").lower()
        forbidden_create = [
            "create table bank_accounts",
            "create table bank_transactions",
            "create table reconciliations",
            "create table tax_rules",
            "create table tax_declarations",
        ]
        for marker in forbidden_create:
            self.assertNotIn(marker, migration)

    def test_open_item_status_precedence_is_documented_in_sql(self):
        migration = (ROOT / "database" / "migrations" / "0003_operations.sql").read_text(encoding="utf-8")
        receivable_case = re.search(r"CREATE VIEW receivables_summary AS(.*?)CREATE VIEW payables_summary", migration, re.S)
        self.assertIsNotNone(receivable_case)
        block = receivable_case.group(1)
        self.assertLess(block.index("THEN 'paid'"), block.index("THEN 'overdue'"))
        self.assertLess(block.index("THEN 'overdue'"), block.index("THEN 'partially_paid'"))


if __name__ == "__main__":
    unittest.main()
