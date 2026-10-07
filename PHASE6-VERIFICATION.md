# Ledgeria — Fase 6 Verification

## Alcance
Fase 6 implementa el Fiscal Engine Panamá 2026 como una capa separada del Accounting Engine.

### Construido
- Perfil fiscal por organización.
- Rule pack versionado `fiscal-rules/panama/2026/rules.json`.
- ISR para persona natural mediante tramos leídos del rule pack.
- Tarifa general de persona jurídica leída del rule pack.
- Preparación de ITBMS basada en mapeo explícito de cuentas.
- Mapeo cuenta → categoría fiscal → regla → resultado.
- Centro Fiscal con obligaciones aplicables al perfil.
- Preparaciones de renta e ITBMS con advertencias y trazabilidad de cuentas fuente.
- Migración `0006_fiscal_panama.sql` con perfil, reglas, períodos y declaraciones.

### Fuentes oficiales registradas
- DGI — tarifas de Impuesto sobre la Renta.
- DGI — ITBMS / Formulario 430.
- DGI — tabla de declaraciones y vencimientos.
- DGI — Calendario Tributario de Cumplimiento 2026.

### Política de fechas
Cuando la fuente oficial consultada no permite fijar una fecha calendario exacta para un caso concreto, Ledgeria marca la obligación como pendiente de verificación del calendario DGI en lugar de inventar una fecha.

## Pruebas
- Suite específica Fiscal: 8 tests OK.
- Verificación de versión, autoridad/fuentes DGI, valores principales del rule pack, consistencia del perfil y ausencia de tramos hardcodeados dentro del algoritmo.

## Limitación funcional explícita
Ledgeria prepara información para revisión; no realiza presentación automática en e-Tax 2.0 ni afirma sustituir asesoría fiscal profesional.
