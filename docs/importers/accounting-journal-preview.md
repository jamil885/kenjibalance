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

`preview_accounting_file(path, sheet, mapping)` devuelve cabeceras, sugerencia de mapeo, asientos preparados, errores por fila y `can_import`. No escribe en SQLite. Si algún asiento es inválido, `can_import` es falso y ningún asiento debe persistirse.

No está integrado todavía en la interfaz y NO crea ni contabiliza asientos. Los controles del motor contable deben volver a comprobar existencia/estado/tipo de cuentas, períodos abiertos, duplicados, suma cuadrada y pertenencia a organización antes de confirmar.

## Próximas etapas para producción

1. Exponer una orden Tauri de vista previa, selectores de archivo/hoja y mapeo de columnas.
2. Validación de catálogo, períodos y duplicados contra la base de datos local.
3. Crear una importación **transaccional**, idempotente, auditable y reversible mediante asientos de contrapartida; prohibir confirmaciones parciales.
4. Soportar catálogo de cuentas y saldos iniciales antes de migrar históricos.
5. Ejecutar `cargo test -p ledgeria-importing-application`, `cargo clippy --workspace -- -D warnings`, pruebas con archivos grandes y exportaciones reales.
