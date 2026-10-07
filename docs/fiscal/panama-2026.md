# Panamá — paquete fiscal 2026

Estado de verificación: **fuentes oficiales DGI consultadas el 2026-10-05**.

El motor fiscal no modifica el Accounting Engine. Consume saldos del ledger mediante mapeos explícitos de cuentas y conserva trazabilidad cuenta → categoría fiscal → regla → resultado.

Fuentes registradas en `fiscal-rules/panama/2026/rules.json`:
- DGI, tarifas del Impuesto sobre la Renta.
- DGI, ITBMS y Formulario 430.
- DGI, tabla de declaraciones y vencimientos.
- DGI, Calendario Tributario de Cumplimiento 2026.

Las tarifas, tramos y días ordinarios de vencimiento se leen del rule pack versionado; no se duplican como constantes dentro del cálculo fiscal. El Centro Fiscal expone obligaciones aplicables según el perfil. Cuando la fuente consultada no permite fijar una fecha calendario exacta —por ejemplo una obligación trimestral que depende del calendario vigente— el sistema la marca explícitamente como pendiente de verificación oficial en lugar de inventar una fecha.

El módulo produce **preparaciones para revisión**; no afirma sustituir asesoría profesional ni realiza presentación automática en e-Tax 2.0.
