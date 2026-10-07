# ADR-0001: Tauri 2 + React/TypeScript + Rust

- Status: Accepted
- Date: 2026-10-05

## Context

Ledgeria requires a modern cross-platform desktop UI for Windows 11 and Ubuntu while keeping financial logic local, testable and independent from the webview.

## Decision

Use Tauri 2 as the desktop shell, React + TypeScript for presentation, and Rust for native/application/domain code.

The webview is a client of application use-cases; it is not an authority over accounting data.

## Consequences

- One product codebase for Windows and Ubuntu.
- Native filesystem/SQLite integration remains in Rust.
- UI iteration remains fast and accessible to frontend tooling.
- Build environments require both Node and Rust toolchains.
