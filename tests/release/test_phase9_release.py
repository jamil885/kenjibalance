import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
class Phase9ReleaseTests(unittest.TestCase):
 def test_ci_has_cross_platform_matrix(self):
  y=(ROOT/'.github/workflows/ci.yml').read_text();self.assertIn('ubuntu-latest',y);self.assertIn('windows-latest',y);self.assertIn('cargo clippy',y);self.assertIn('cargo test --workspace',y)
 def test_release_gate_is_documented(self):
  d=(ROOT/'docs/release/release-readiness.md').read_text();self.assertIn('Fase 9 suplementaria',d);self.assertIn('backup cifrado',d.lower());self.assertIn('Smoke test',d)
 def test_release_verifier_exists(self):self.assertTrue((ROOT/'scripts/verify_release.py').is_file())
if __name__=='__main__':unittest.main()
