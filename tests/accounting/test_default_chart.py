import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "crates" / "accounting-application" / "src" / "service.rs"


class DefaultChartTests(unittest.TestCase):
    def test_default_chart_matches_required_top_level_structure(self):
        text = SERVICE.read_text(encoding="utf-8")
        rows = re.findall(
            r'chart\(\s*"([^"]+)",\s*"([^"]+)",\s*(None|Some\("([^"]+)"\))',
            text,
            re.S,
        )
        codes = [code for code, _, _, _ in rows]
        self.assertEqual(len(codes), len(set(codes)), "duplicate default account codes")
        expected = {
            "1": "ACTIVOS",
            "2": "PASIVOS",
            "3": "PATRIMONIO",
            "4": "INGRESOS",
            "5": "COSTOS",
            "6": "GASTOS",
            "1.2.06": "Depreciación acumulada",
            "3.3": "Retiros",
            "4.1": "Servicios profesionales",
            "6.7": "Depreciación",
        }
        mapped = {code: name for code, name, _, _ in rows}
        for code, name in expected.items():
            self.assertEqual(mapped.get(code), name)

    def test_default_chart_parents_are_declared_before_children(self):
        text = SERVICE.read_text(encoding="utf-8")
        rows = re.findall(
            r'chart\(\s*"([^"]+)",\s*"([^"]+)",\s*(None|Some\("([^"]+)"\))',
            text,
            re.S,
        )
        seen = set()
        for code, _name, parent_expr, parent_code in rows:
            if parent_expr != "None":
                self.assertIn(parent_code, seen, f"parent {parent_code} must precede {code}")
            seen.add(code)


if __name__ == "__main__":
    unittest.main()
