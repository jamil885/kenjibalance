# ADR 0012 — Reportes derivados del ledger

Los estados financieros de Fase 5 no almacenan saldos duplicados. Balance, resultados, patrimonio y flujo de efectivo se calculan desde `journal_entries` + `journal_entry_lines` contabilizados. Solo se persiste metadata de clasificación de flujo de efectivo.

Esto conserva el ledger como fuente de verdad y permite reconstruir cualquier reporte después de una migración o corrección por reversión.
