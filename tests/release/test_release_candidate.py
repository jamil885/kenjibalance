from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ReleaseCandidateTests(unittest.TestCase):
    def test_installed_binary_smoke_mode_exists(self):
        main = (ROOT / "apps/desktop/src-tauri/src/main.rs").read_text()
        smoke = (ROOT / "apps/desktop/src-tauri/src/smoke.rs").read_text()
        self.assertIn('argument == "--smoke-test"', main)
        self.assertIn("KENJIBALANCE_SMOKE_TEST_OK", smoke)
        self.assertIn("create_journal_entry", smoke)
        self.assertIn("post_journal_entry", smoke)
        self.assertIn(".bundle(&ReportRange", smoke)
        self.assertIn("set_local_password", smoke)
        self.assertIn("create_backup", smoke)
        self.assertIn("restore_backup", smoke)

    def test_release_pipeline_builds_and_installs_both_platforms(self):
        workflow = (ROOT / ".github/workflows/release-candidate.yml").read_text()
        for token in [
            "ubuntu-22.04",
            "windows-latest",
            "cargo check --workspace --all-targets --locked",
            "cargo clippy --workspace --all-targets --locked -- -D warnings",
            "cargo test --workspace --locked",
            "--bundles deb,appimage",
            "--bundles nsis,msi",
            "/usr/bin/kenjibalance --smoke-test",
            "Installed binary smoke test failed",
            "SHA256SUMS.txt",
        ]:
            self.assertIn(token, workflow)

    def test_release_pipeline_freezes_dependencies_per_run(self):
        workflow = (ROOT / ".github/workflows/release-candidate.yml").read_text()
        self.assertIn("cargo generate-lockfile", workflow)
        self.assertIn("npm install --package-lock-only --ignore-scripts", workflow)
        self.assertIn("resolved-lockfiles", workflow)
        self.assertIn("npm ci", workflow)
        self.assertIn("--locked", workflow)


if __name__ == "__main__":
    unittest.main()
