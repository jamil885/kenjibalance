# KenjiBalance v0.2.0 release checklist

## Version and source

- [ ] Confirm the release branch is based on the latest `main`.
- [ ] Confirm `Cargo.toml`, root `package.json`, desktop `package.json`, and `apps/desktop/src-tauri/tauri.conf.json` all report `0.2.0`.
- [ ] Review `CHANGELOG.md` and update the release date after the release is approved.
- [ ] Merge the release-preparation pull request only after review.

## Repository configuration

The release-candidate workflow requires these GitHub Actions repository variables:

- `KENJIBALANCE_LICENSE_API_URL`: HTTPS URL of the production license API.
- `KENJIBALANCE_LICENSE_PUBLIC_KEY_B64`: public verification key embedded in the desktop build. This is public material, not a private signing key.

Do not put private signing keys, API credentials, database URLs, or other secrets in repository variables or build artifacts.

## Validation

- [ ] Run `python scripts/verify_release.py`.
- [ ] Run `python -m unittest discover -s tests -p 'test_*.py' -v`.
- [ ] Run `npm run build`.
- [ ] Run `cargo fmt --all -- --check`.
- [ ] Run `cargo check --workspace --all-targets --locked`.
- [ ] Run `cargo clippy --workspace --all-targets --locked -- -D warnings`.
- [ ] Run `cargo test --workspace --locked`.
- [ ] Confirm the release-candidate workflow completes on Ubuntu and Windows.
- [ ] Inspect the DEB, AppImage, MSI and NSIS installer artifacts.
- [ ] Verify the SHA-256 checksum files against downloaded assets.
- [ ] Perform a clean-install and first-launch test on supported Windows and Ubuntu versions.

## Publication

- [ ] Confirm the release candidate has passed all quality and installed-installer smoke tests.
- [ ] Confirm the release notes and supported platform requirements.
- [ ] Publish tag `v0.2.0` and the GitHub Release only after explicit release approval.
- [ ] Verify all four installer formats and checksum files are attached to the release.
- [ ] Test download links from the public product website before announcing availability.

## Important

The GitHub Actions workflow builds and can publish release assets. Do not enable its `publish_release` input or push the `v0.2.0` tag until the release candidate has been reviewed and approved. A successful CI run alone is not a substitute for testing the installed desktop application.
