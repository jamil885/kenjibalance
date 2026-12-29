# Changelog

All notable changes to KenjiBalance are documented here.

## [0.2.2] - 2026-12-29

### Added
- Native macOS release builds for Apple Silicon (aarch64) and Intel (x86_64).
- macOS DMG installers and signed Tauri updater bundles.
- macOS platform entries in the Tauri updater manifest.
- Platform icon generation, including the macOS ICNS asset, during release builds.

### Notes
- macOS packages are not Apple Developer ID signed or notarized by this workflow. Gatekeeper may require users to approve the app manually. Configure Apple signing and notarization credentials before positioning this as a frictionless public Mac installer.

## [0.2.0] - Unreleased

This release candidate consolidates the implemented desktop product and prepares reproducible Windows and Ubuntu installers.

### Included capabilities

- Local-first desktop application built with Tauri 2, React, TypeScript and Rust.
- Double-entry accounting ledger with journal entries, posting, reversals, accounting periods and trial balance/general ledger queries.
- Business operations for customers, suppliers, receivables, payables, assets, liabilities and equity movements.
- Bank account management, transaction import staging, matching and reconciliation workflows.
- Ledger-derived financial statements and exports.
- Versioned Panama 2026 fiscal preparation rules, with outputs intended for review and not automatic filing or professional tax advice.
- Local reliability and security capabilities, including encrypted backups, document handling and audit logging.
- License activation and device-management integration.
- Release-readiness checks and cross-platform installer workflows for Windows and Ubuntu.

### Release notes

- Application version is aligned to `0.2.0` across the Cargo workspace, npm workspaces and Tauri bundle metadata.
- The release workflow defaults to tag `v0.2.0`.
- Installers are not considered ready until the release-candidate workflow passes on both Windows and Ubuntu and the generated assets are reviewed.
- This entry is a preparation record; it does not assert that v0.2.0 has been published.
