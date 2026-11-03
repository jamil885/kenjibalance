# Importación contable: fase 1 (vista previa segura)

La rama incorpora `preview_accounting_file` en `ledgeria-importing-application`. Reutiliza el lector existente de archivos `.csv`, `.xlsx`, `.xls`, `.xlsb` y `.ods`.

## Plantilla

Columnas requeridas: `Asiento,Fecha,Cuenta,Concepto,Debe,Haber`.

Cada fila representa una línea. Las líneas se agrupan por `Asiento`. Debe existir al menos dos líneas por asiento, con sumas débito y crédito iguales y positivas. Fecha ISO `AAAA-MM-DD`; importes positivos con hasta dos decimales y sin separadores de miles. Cada línea contiene débito **o** crédito.

Ejemplo:

```csv
Asiento,Fecha,Cuenta,Concepto,Debe,Haber
A-0001,2026-01-01,1.1.01,Saldo inicial caja,500.00,0
A-0001,2026-01-01,3.1.01,Patrimonio de apertura,0,500.00
```

## Contrato

`preview_accounting_file(path, sheet, mapping)` devuelve cabeceras, sugerencia de mapeo, asientos preparados, errores por fila y `can_import`. La vista previa no escribe en SQLite. Si algún asiento es inválido, `can_import` es falso y ningún asiento debe persistirse.

No está integrado todavía en la interfaz y NO crea ni contabiliza asientos. Los controles del motor contable deben volver a comprobar existencia/estado/tipo de cuentas, períodos abiertos, duplicados, suma cuadrada y pertenencia a organización antes de confirmar.

## Próximas etapas para producción

1. Exponer una orden Tauri de vista previa, selectores de archivo/hoja y mapeo de columnas.
2. Validación de catálogo, períodos y duplicados contra la base de datos local.
3. Crear una importación **transaccional**, idempotente, auditable y reversible mediante asientos de contrapartida; prohibir confirmaciones parciales.
4. Soportar catálogo de cuentas y saldos iniciales antes de migrar históricos.
5. Ejecutar `cargo test -p ledgeria-importing-application`, `cargo clippy --workspace -- -D warnings`, pruebas con archivos grandes y exportaciones reales.


## Fase 2: guardado atómico implementado en rama de desarrollo

- La pestaña **Contabilidad → Importar Excel** permite elegir un archivo, mapear columnas, revisar asientos y confirmar con consentimiento explícito.
- `confirm_accounting_import` vuelve a leer el archivo y comprueba su SHA-256. Nunca utiliza asientos enviados sin validación desde React.
- `SqliteAccountingRepository::commit_accounting_import` abre una transacción **IMMEDIATE** y valida todos los asientos contra la organización, las cuentas activas y contabilizables, el período abierto y la partida doble.
- Una falla en cualquier asiento revierte toda la transacción; las inserciones siguen las funciones ya existentes de contabilidad y asignan secuencias de diario.
- Los IDs de los asientos se derivan de organización + hash del archivo + identificador de origen. Esto impide **reimportar el mismo archivo sin modificaciones**; aún falta una detección de equivalencias semánticas entre archivos diferentes.
- Los importes se convierten a centavos enteros. La confirmación contabiliza directamente y no es reversible por simple borrado; antes de un lanzamiento comercial deben probarse restauración de backups y reversión contable.

### Aún pendiente antes de fusionar

- Ejecutar pruebas Rust con la toolchain real: `cargo test -p ledgeria-importing-application`, `cargo check --workspace`, `cargo clippy --workspace -- -D warnings`.
- Pruebas de integración SQLite: importación correcta, rollback ante error tardío, duplicados y períodos cerrados.
- Pruebas de UI end-to-end y archivos Excel grandes.
- Importación de **catálogo de cuentas y saldos iniciales**: no implementada en esta PR.
- Verificar coherencia de la vista previa y archivo confirmando si cambia mientras se realiza la importación; la huella se compara inmediatamente antes del commit.

## Fase 3: importación de catálogo y saldos de apertura (rama experimental)

**Catálogo**: `Contabilidad → Importar catálogo` acepta CSV o Excel con encabezados
`Codigo,Nombre,Tipo,Naturaleza,Contabilizable,Padre`. Tipo en español
(activo, pasivo, patrimonio, ingreso, costo, gasto) o inglés; naturaleza debe/haber;
contabilizable sí/no. `Padre` es opcional. Vista previa por fila y confirmación
SQLite atómica. **Medida de protección**: solo permite importar catálogo cuando
la organización no tiene cuentas. Rechaza códigos repetidos, padres inexistentes,
jerarquías cíclicas y padres con tipo distinto.

**Saldos iniciales**: dentro de `Importar Excel` se puede marcar el archivo
como **asiento de apertura**. Reutiliza la plantilla de asientos con un único número
de asiento y partidas débito/crédito cuadradas. El sistema impide registrar apertura
si ya existe cualquier asiento en la organización. Para empresas con saldos iniciales,
se recomienda configurar primero catálogo y período contable correspondiente.

**Advertencias antes de lanzamiento**:
- No se ha compilado en un entorno Rust con dependencias reales; no fusionar todavía.
- Verificar integridad mediante `cargo fmt --all --check`, `cargo test --workspace`,
  `cargo clippy --workspace -- -D warnings`, `npm run build` y E2E Tauri.
- Probar rollback si una cuenta falla a mitad del lote; múltiples organizaciones,
  libros existentes, archivo alterado, segundo intento y periodos cerrados.
- Reglas de apertura y mapeo deben probarse contra datos reales, siempre con backup.
- Duplicación semántica entre dos archivos distintos aún no queda resuelta.
