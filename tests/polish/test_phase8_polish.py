import json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
class Phase8PolishTests(unittest.TestCase):
 def test_all_sidebar_destinations_are_real_or_intentionally_settings(self):
  app=(ROOT/'apps/desktop/src/app/App.tsx').read_text();
  for route in ('/dashboard','/contabilidad','/operaciones','/bancos','/cuentas-por-cobrar','/cuentas-por-pagar','/activos','/reportes','/fiscal','/documentos','/auditoria','/configuracion'):self.assertIn(f'route === "{route}"',app)
 def test_accessibility_and_reduced_motion(self):
  app=(ROOT/'apps/desktop/src/app/App.tsx').read_text();css=(ROOT/'apps/desktop/src/styles/polish.css').read_text();self.assertIn('skip-link',app);self.assertIn('prefers-reduced-motion',css);self.assertIn('focus-visible',css)
 def test_onboarding_and_unlock_exist(self):
  app=(ROOT/'apps/desktop/src/app/App.tsx').read_text();self.assertIn('<OnboardingPage',app);self.assertIn('<UnlockPage',app);self.assertIn('hasLocalPassword',app)
 def test_bundle_targets_windows_and_ubuntu(self):
  cfg=json.loads((ROOT/'apps/desktop/src-tauri/tauri.conf.json').read_text());self.assertEqual(set(cfg['bundle']['targets']),{'msi','nsis','deb','appimage'})
if __name__=='__main__':unittest.main()
