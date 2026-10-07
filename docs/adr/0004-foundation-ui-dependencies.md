# ADR-0004: Defer optional UI helper libraries until they are used

- Status: Accepted
- Date: 2026-10-05

## Context

The approved product stack can use Radix primitives, utility CSS and Motion where they add value. Foundation only needs a shell, navigation, tokens and a theme switcher.

## Decision

Phase 1 uses React plus a small CSS token system without adding unused component/animation libraries. Radix, Tailwind and Motion may be introduced in later phases when a concrete component or interaction justifies them.

## Consequences

- Lower initial supply-chain and bundle surface.
- The visual contract already lives in reusable CSS variables.
- Future UI libraries must consume the existing tokens rather than replace the design system ad hoc.
