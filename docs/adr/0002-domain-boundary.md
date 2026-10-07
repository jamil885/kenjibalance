# ADR-0002: Accounting domain remains independent from UI

- Status: Accepted
- Date: 2026-10-05

## Decision

All future accounting invariants will live behind application/domain APIs in Rust. React components may request use-cases but may not implement posting, balancing, period-closing or report truth.

No accounting entity is created in the Foundation migration. Accounts, periods, journal entries and journal lines begin in Phase 2.
