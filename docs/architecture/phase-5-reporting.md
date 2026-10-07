# Fase 5 — Reporting & Export

Incluye estado de situación financiera, estado de resultados, flujo de efectivo configurable, cambios en patrimonio y un bundle financiero exportable a CSV/XLSX/PDF/JSON. Diario, mayor y balance de comprobación siguen perteneciendo al Accounting Engine y se reutilizan sin duplicación.

## Fuente de verdad
Los estados se derivan de `journal_entries` y `journal_entry_lines`; no existen tablas de saldos de reportes. El estado de situación financiera es un reporte **as-of**: incorpora todos los movimientos contabilizados hasta `to_date`, aunque el usuario haya elegido un `from_date` posterior. Esto evita perder saldos iniciales.

## Flujo de efectivo
Solo cuentas financieras de tipo `checking`, `savings` y `cash` se consideran efectivo/equivalentes en esta primera versión. Tarjetas de crédito no se tratan como efectivo. Las cuentas contraparte pueden clasificarse como `operating`, `investing`, `financing` o `unclassified`. Si un asiento contiene cero o múltiples categorías contraparte distintas queda explícitamente `unclassified`; nunca se selecciona una línea arbitraria.

## Exportación
El bundle financiero puede exportarse a CSV, XLSX, PDF y JSON. Los importes permanecen enteros en el dominio y en persistencia; cualquier representación de salida es una transformación de presentación, no una fuente contable independiente.
