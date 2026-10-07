import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "database" / "migrations"


class AccountingSqlTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys = ON")
        for name in ("0001_foundation.sql", "0002_accounting_engine.sql"):
            self.db.executescript((MIGRATIONS / name).read_text(encoding="utf-8"))
        self.db.execute("INSERT INTO users(id, display_name) VALUES ('u1', 'Test User')")
        self.db.execute("INSERT INTO organizations(id, legal_name) VALUES ('o1', 'Ledgeria Test')")
        self.db.execute("INSERT INTO organization_members(organization_id, user_id, role) VALUES ('o1', 'u1', 'owner')")
        self.db.execute("INSERT INTO accounting_periods(id, organization_id, name, starts_on, ends_on) VALUES ('p2026', 'o1', '2026', '2026-01-01', '2026-12-31')")
        self.account("cash", "1.1", "Banco", "asset", "debit")
        self.account("income", "4.1", "Servicios", "income", "credit")
        self.account("expense", "6.1", "Software", "expense", "debit")
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def account(self, account_id, code, name, account_type, normal_balance, active=1, postable=1):
        self.db.execute(
            "INSERT INTO accounts(id, organization_id, code, name, account_type, normal_balance, is_active, is_postable) VALUES (?, 'o1', ?, ?, ?, ?, ?, ?)",
            (account_id, code, name, account_type, normal_balance, active, postable),
        )

    def draft(self, entry_id, lines, kind="ordinary", date="2026-05-01", reversal_of=None):
        self.db.execute(
            "INSERT INTO journal_entries(id, organization_id, accounting_period_id, entry_date, description, entry_kind, status, base_currency, reversal_of_entry_id, created_by) VALUES (?, 'o1', 'p2026', ?, ?, ?, 'draft', 'USD', ?, 'u1')",
            (entry_id, date, f"Entry {entry_id}", kind, reversal_of),
        )
        for seq, (account_id, debit, credit) in enumerate(lines, 1):
            self.db.execute(
                "INSERT INTO journal_entry_lines(id, organization_id, journal_entry_id, account_id, sequence, debit_minor, credit_minor, currency_code) VALUES (?, 'o1', ?, ?, ?, ?, ?, 'USD')",
                (f"{entry_id}-l{seq}", entry_id, account_id, seq, debit, credit),
            )

    def post(self, entry_id, number):
        self.db.execute(
            "UPDATE journal_entries SET entry_number=?, status='posted', posted_at='2026-05-01T12:00:00Z', updated_at='2026-05-01T12:00:00Z' WHERE id=?",
            (number, entry_id),
        )

    def test_balanced_entry_posts_and_becomes_immutable(self):
        self.draft("je1", [("cash", 50000, 0), ("income", 0, 50000)])
        self.post("je1", 1)
        status = self.db.execute("SELECT status FROM journal_entries WHERE id='je1'").fetchone()[0]
        self.assertEqual(status, "posted")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "posted_entry_lines_are_immutable"):
            self.db.execute("UPDATE journal_entry_lines SET debit_minor=49999 WHERE id='je1-l1'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "posted_entry_cannot_be_deleted"):
            self.db.execute("DELETE FROM journal_entries WHERE id='je1'")

    def test_unbalanced_entry_is_rejected_at_database_boundary(self):
        self.draft("bad", [("cash", 50000, 0), ("income", 0, 49999)])
        with self.assertRaisesRegex(sqlite3.IntegrityError, "journal_not_balanced"):
            self.post("bad", 1)

    def test_inactive_or_nonpostable_account_is_rejected(self):
        self.account("inactive", "6.9", "Inactiva", "expense", "debit", active=0)
        self.draft("bad-account", [("inactive", 100, 0), ("cash", 0, 100)])
        with self.assertRaisesRegex(sqlite3.IntegrityError, "journal_uses_unavailable_account"):
            self.post("bad-account", 1)

    def test_adjustment_only_blocks_ordinary_but_allows_adjustment(self):
        self.db.execute("UPDATE accounting_periods SET status='adjustment_only' WHERE id='p2026'")
        self.draft("ordinary", [("cash", 100, 0), ("income", 0, 100)], kind="ordinary")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "period_does_not_allow_posting"):
            self.post("ordinary", 1)
        self.draft("adjust", [("expense", 100, 0), ("cash", 0, 100)], kind="adjustment")
        self.post("adjust", 1)
        self.assertEqual(self.db.execute("SELECT status FROM journal_entries WHERE id='adjust'").fetchone()[0], "posted")

    def test_closed_period_blocks_posting_and_normal_reopening(self):
        self.db.execute("UPDATE accounting_periods SET status='closed' WHERE id='p2026'")
        self.draft("closed", [("cash", 100, 0), ("income", 0, 100)])
        with self.assertRaisesRegex(sqlite3.IntegrityError, "period_does_not_allow_posting"):
            self.post("closed", 1)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "invalid_accounting_period_status_transition"):
            self.db.execute("UPDATE accounting_periods SET status='open' WHERE id='p2026'")
        self.db.execute("UPDATE accounting_periods SET status='adjustment_only' WHERE id='p2026'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "invalid_accounting_period_status_transition"):
            self.db.execute("UPDATE accounting_periods SET status='open' WHERE id='p2026'")
        self.db.execute("UPDATE accounting_periods SET status='closed' WHERE id='p2026'")

    def test_invalid_calendar_dates_are_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO accounting_periods(id, organization_id, name, starts_on, ends_on) VALUES ('bad-date', 'o1', 'Bad date', '2027-02-29', '2027-12-31')")
        with self.assertRaises(sqlite3.IntegrityError):
            self.draft("bad-calendar", [("cash", 100, 0), ("income", 0, 100)], date="2026-02-31")

    def test_periods_cannot_overlap(self):
        with self.assertRaisesRegex(sqlite3.IntegrityError, "accounting_period_overlap"):
            self.db.execute("INSERT INTO accounting_periods(id, organization_id, name, starts_on, ends_on) VALUES ('overlap', 'o1', 'Overlap', '2026-06-01', '2027-05-31')")

    def test_parent_account_must_belong_to_same_organization(self):
        self.db.execute("INSERT INTO organizations(id, legal_name) VALUES ('o2', 'Other')")
        self.db.execute("INSERT INTO accounts(id, organization_id, code, name, account_type, normal_balance) VALUES ('other', 'o2', '1', 'Other cash', 'asset', 'debit')")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO accounts(id, organization_id, code, name, parent_account_id, account_type, normal_balance) VALUES ('cross', 'o1', '1.9', 'Cross', 'other', 'asset', 'debit')")

    def test_account_hierarchy_must_keep_same_account_type(self):
        with self.assertRaisesRegex(sqlite3.IntegrityError, "parent_account_type_mismatch"):
            self.db.execute("INSERT INTO accounts(id, organization_id, code, name, parent_account_id, account_type, normal_balance) VALUES ('bad-child', 'o1', '6.9', 'Bad child', 'cash', 'expense', 'debit')")

    def test_historical_account_type_and_nature_are_immutable(self):
        self.draft("history-class", [("cash", 100, 0), ("income", 0, 100)])
        self.post("history-class", 1)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "historical_account_classification_is_immutable"):
            self.db.execute("UPDATE accounts SET account_type='expense' WHERE id='cash'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "historical_account_classification_is_immutable"):
            self.db.execute("UPDATE accounts SET normal_balance='credit' WHERE id='cash'")
        self.db.execute("UPDATE accounts SET name='Banco principal' WHERE id='cash'")
        self.assertEqual(self.db.execute("SELECT name FROM accounts WHERE id='cash'").fetchone()[0], "Banco principal")

    def test_account_with_history_cannot_be_deleted(self):
        self.draft("history", [("cash", 100, 0), ("income", 0, 100)])
        self.post("history", 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("DELETE FROM accounts WHERE id='cash'")

    def test_draft_can_be_deleted_with_its_lines(self):
        self.draft("discard", [("cash", 100, 0), ("income", 0, 100)])
        self.db.execute("DELETE FROM journal_entries WHERE id='discard'")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM journal_entry_lines WHERE journal_entry_id='discard'").fetchone()[0], 0)

    def test_reversal_preserves_history_and_nets_to_zero(self):
        self.draft("original", [("cash", 50000, 0), ("income", 0, 50000)])
        self.post("original", 1)
        self.draft("reversal", [("cash", 0, 50000), ("income", 50000, 0)], kind="reversal", reversal_of="original")
        self.post("reversal", 2)
        self.db.execute("UPDATE journal_entries SET status='reversed', reversed_at='2026-05-02T10:00:00Z', updated_at='2026-05-02T10:00:00Z' WHERE id='original'")
        statuses = dict(self.db.execute("SELECT id, status FROM journal_entries WHERE id IN ('original','reversal')"))
        self.assertEqual(statuses, {"original": "reversed", "reversal": "posted"})
        totals = self.db.execute(
            "SELECT SUM(l.debit_minor), SUM(l.credit_minor) FROM journal_entry_lines l JOIN journal_entries e ON e.id=l.journal_entry_id WHERE e.status IN ('posted','reversed')"
        ).fetchone()
        self.assertEqual(totals[0], totals[1])
        with self.assertRaises(sqlite3.IntegrityError):
            self.draft("second-reversal", [("cash", 0, 50000), ("income", 50000, 0)], kind="reversal", reversal_of="original")

    def test_trial_balance_debit_equals_credit(self):
        self.draft("sale", [("cash", 50000, 0), ("income", 0, 50000)])
        self.post("sale", 1)
        self.draft("cost", [("expense", 12000, 0), ("cash", 0, 12000)])
        self.post("cost", 2)
        debit, credit = self.db.execute(
            "SELECT SUM(l.debit_minor), SUM(l.credit_minor) FROM journal_entry_lines l JOIN journal_entries e ON e.id=l.journal_entry_id WHERE e.status IN ('posted','reversed')"
        ).fetchone()
        self.assertEqual(debit, 62000)
        self.assertEqual(credit, 62000)

    def test_phase_guard_does_not_create_later_domain_tables(self):
        tables = {row[0] for row in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        forbidden = {"bank_accounts", "bank_transactions", "receivables", "payables", "assets", "tax_rules"}
        self.assertFalse(tables & forbidden)


if __name__ == "__main__":
    unittest.main()
