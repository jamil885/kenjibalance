# ADR 0013 — Paquetes fiscales versionados

Las reglas tributarias se almacenan fuera de la lógica contable general en `fiscal-rules/<jurisdiction>/<year>/`. Cada paquete registra autoridad, URLs de fuente, fecha de consulta, año y versión. Los cálculos consumen el paquete correspondiente y los resultados conservan `rule_set_version`.
