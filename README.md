# KenjiBalance

KenjiBalance is a local-first desktop accounting and financial application initially oriented to independent professionals and small businesses in Panama.

## Current state

**Phases 1–8 are implemented, plus a supplemental Phase 9 Release Readiness gate.** The repository now covers Foundation, the double-entry Accounting Engine, Operations, Banking, ledger-derived financial reports and exports, a versioned Panama 2026 fiscal preparation layer, local security/reliability, UI polish/accessibility, and cross-platform release verification.

The ledger remains the financial source of truth. Imported bank activity remains external until explicitly matched, reports are calculated from posted journal lines rather than stored balances, and fiscal outputs are preparations for review rather than claims of filing or professional tax advice.

## Architecture

- Tauri 2 desktop shell.
- React + TypeScript UI.
- Rust domain/application crates for accounting, operations, banking, importing, reporting, exporting, fiscal and reliability concerns.
- SQLite persistence hidden behind Rust; frontend code does not execute SQL.
- Exact ledger amounts stored as integer minor units.
- Versioned SQL migrations (currently 0001–0007).
- Panama fiscal rule packs versioned independently from accounting logic.
- Local Argon2id-style password hashing through the Argon2 crate, encrypted backups using XChaCha20-Poly1305, document hashing/deduplication and audit logging.
- Light/dark reusable design tokens, onboarding, unlock flow, reduced-motion support and keyboard focus states.
- CI/release-readiness definitions for Ubuntu and Windows.

See `docs/architecture/`, `docs/adr/`, `docs/fiscal/`, `docs/security/` and `docs/release/` before extending the system.

## Dependency-free verification

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 scripts/verify_foundation.py
python3 scripts/verify_phase2.py
python3 scripts/verify_phase3.py
python3 scripts/verify_phase4.py
python3 scripts/verify_release.py
```

## Full development setup

See `docs/development.md` and `docs/building.md`.

A complete release gate also requires a Rust toolchain and frontend dependencies so that `cargo fmt`, `cargo clippy`, `cargo test`, the Vite build and Tauri packaging can run. The current execution environment used to prepare this repository did not contain `cargo`/`rustc`, so those native checks are intentionally not claimed as completed here.
