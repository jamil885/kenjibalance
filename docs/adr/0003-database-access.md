# ADR-0003: SQLite is not directly accessible from the frontend

- Status: Accepted
- Date: 2026-10-05

## Context

Tauri supports SQL access from JavaScript through a plugin. For Ledgeria that would create a second path around the application/domain layer.

## Decision

Do not install or expose `@tauri-apps/plugin-sql`. SQLite access is owned by the Rust persistence adapter. Frontend code communicates through Tauri commands that represent application capabilities.

## Consequences

- Database invariants cannot be bypassed by UI code.
- SQL migrations and connection pragmas have one owner.
- Future tests can exercise use-cases without the React application.
