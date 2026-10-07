# Foundation database schema

The first migration contains only platform identity/configuration tables:

- `schema_migrations`: migration history.
- `users`: local user identity metadata. Authentication credentials are deliberately not implemented in Phase 1.
- `organizations`: local accounting entity metadata, defaulting to Panama / USD / America-Panama settings.
- `organization_members`: explicit user-to-organization membership.
- `app_settings`: scoped local preferences in JSON text.

Foreign keys are enabled by the Rust connection adapter. WAL, FULL synchronous mode and a busy timeout are configured for durability and predictable desktop behavior.

Accounting balances are not stored here; the ledger starts in Phase 2.
