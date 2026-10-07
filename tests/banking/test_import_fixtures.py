import csv
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "banking"

class BankingImportFixtureTests(unittest.TestCase):
    def test_semicolon_csv_exercises_manual_mapping_and_comma_decimal(self):
        with (FIXTURES / "statement_semicolon.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle, delimiter=";"))
        self.assertEqual(rows[0]["Débito"], "125,50")
        self.assertEqual(rows[1]["Crédito"], "500,00")
        self.assertEqual(rows[1]["Referencia"], "REF-002")

    def test_xlsx_fixture_is_real_ooxml_workbook(self):
        path = FIXTURES / "statement_sample.xlsx"
        self.assertTrue(zipfile.is_zipfile(path))
        with zipfile.ZipFile(path) as workbook:
            names = set(workbook.namelist())
        self.assertIn("xl/workbook.xml", names)
        self.assertIn("xl/worksheets/sheet1.xml", names)

if __name__ == "__main__":
    unittest.main()
