import json
import re
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "database" / "migrations" / "0001_foundation.sql"
NAVIGATION = ROOT / "apps" / "desktop" / "src" / "app" / "navigation.ts"
DESKTOP_PACKAGE = ROOT / "apps" / "desktop" / "package.json"
TAURI_CONFIG = ROOT / "apps" / "desktop" / "src-tauri" / "tauri.conf.json"
CAPABILITY = ROOT / "apps" / "desktop" / "src-tauri" / "capabilities" / "main.json"


class FoundationDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript(MIGRATION.read_text(encoding="utf-8"))

    def tearDown(self):
        self.connection.close()

    def test_expected_foundation_tables_exist(self):
        tables = {
            row[0]
            for row in self.connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        self.assertTrue({"users", "organizations", "organization_members", "app_settings"}.issubset(tables))

    def test_accounting_phase_tables_are_not_created_early(self):
        tables = {
            row[0]
            for row in self.connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        forbidden = {"accounts", "accounting_periods", "journal_entries", "journal_entry_lines"}
        self.assertTrue(forbidden.isdisjoint(tables))

    def test_foreign_keys_protect_membership(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO organization_members(organization_id, user_id, role) VALUES (?, ?, ?)",
                ("missing-org", "missing-user", "owner"),
            )

    def test_foundation_constraints_reject_duplicate_membership(self):
        self.connection.execute("INSERT INTO users(id, display_name) VALUES (?, ?)", ("user-1", "Usuario"))
        self.connection.execute("INSERT INTO organizations(id, legal_name) VALUES (?, ?)", ("org-1", "Empresa"))
        self.connection.execute(
            "INSERT INTO organization_members(organization_id, user_id, role) VALUES (?, ?, ?)",
            ("org-1", "user-1", "owner"),
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO organization_members(organization_id, user_id, role) VALUES (?, ?, ?)",
                ("org-1", "user-1", "admin"),
            )

    def test_panama_defaults_are_explicit(self):
        self.connection.execute(
            "INSERT INTO organizations(id, legal_name) VALUES (?, ?)",
            ("org-1", "Empresa de prueba"),
        )
        country, currency, timezone = self.connection.execute(
            "SELECT country_code, base_currency, timezone FROM organizations WHERE id = 'org-1'"
        ).fetchone()
        self.assertEqual((country, currency, timezone), ("PA", "USD", "America/Panama"))


class FoundationUiTests(unittest.TestCase):
    def test_navigation_matches_approved_sidebar(self):
        source = NAVIGATION.read_text(encoding="utf-8")
        labels = re.findall(r'label: "([^"]+)"', source)
        self.assertEqual(
            labels,
            [
                "Dashboard",
                "Contabilidad",
                "Importación contable",
                "Operaciones",
                "Bancos",
                "Cuentas por cobrar",
                "Cuentas por pagar",
                "Activos",
                "Reportes",
                "Fiscal",
                "Documentos",
                "Auditoría",
                "Configuración",
            ],
        )

    def test_frontend_cannot_import_tauri_sql_plugin(self):
        package = json.loads(DESKTOP_PACKAGE.read_text(encoding="utf-8"))
        all_dependencies = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
        self.assertNotIn("@tauri-apps/plugin-sql", all_dependencies)

        source_files = list((ROOT / "apps" / "desktop" / "src").rglob("*.ts")) + list(
            (ROOT / "apps" / "desktop" / "src").rglob("*.tsx")
        )
        for source_file in source_files:
            self.assertNotIn("plugin-sql", source_file.read_text(encoding="utf-8"), source_file)

    def test_capability_and_csp_are_explicit(self):
        config = json.loads(TAURI_CONFIG.read_text(encoding="utf-8"))
        capability = json.loads(CAPABILITY.read_text(encoding="utf-8"))
        self.assertEqual(config["app"]["security"]["capabilities"], ["main-capability"])
        self.assertEqual(capability["windows"], ["main"])
        self.assertIn("core:default", capability["permissions"])
        self.assertEqual(
            set(capability["permissions"]),
            {
                "core:default",
                "dialog:allow-open",
                "dialog:allow-save",
                "updater:default",
                "process:allow-restart",
            },
        )
        self.assertEqual(config["app"]["security"]["csp"]["default-src"], "'self'")

    def test_desktop_window_has_professional_minimum_size(self):
        config = json.loads(TAURI_CONFIG.read_text(encoding="utf-8"))
        window = config["app"]["windows"][0]
        self.assertGreaterEqual(window["minWidth"], 1000)
        self.assertGreaterEqual(window["minHeight"], 650)
        self.assertEqual(config["identifier"], "com.kenjibalance.desktop")


if __name__ == "__main__":
    unittest.main()
