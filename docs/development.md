# Development

## Required toolchains

- Node.js 22.12 or newer (the repository `.nvmrc` records the baseline).
- Rust 1.99.0 via rustup (`rust-toolchain.toml`).
- Platform prerequisites required by Tauri 2.

## Install frontend dependencies

```bash
npm install
```

## Run the desktop app

```bash
npm run tauri -- dev
```

## Dependency-free checks

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 scripts/verify_foundation.py
python3 scripts/verify_phase2.py
python3 scripts/verify_phase3.py
python3 scripts/verify_phase4.py
```

## Full checks

```bash
npm run build
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
```

The Python tests intentionally use only the standard library. They execute the real SQLite migrations/invariants even in environments where Rust or frontend packages have not yet been installed. Rust domain unit tests remain the canonical unit-test layer once Cargo is available.
