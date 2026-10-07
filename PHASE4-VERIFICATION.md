# Ledgeria — Fase 4 Banking — Verificación

Fecha: 2026-10-05

## Alcance implementado

La Fase 4 incorpora el dominio Banking y un Import Engine separado, sin avanzar a Reports/Export/Fiscal.

- Cuentas financieras vinculadas 1:1 con una cuenta contable compatible.
- Movimientos bancarios externos, manuales o importados.
- Importación CSV y hojas de cálculo mediante adaptadores (XLSX/XLS/XLSB/ODS).
- Detección de formato por extensión y selección de hoja para libros de cálculo.
- Mapeo de columnas y normalización de fecha, descripción, importe, débito, crédito, saldo y referencia.
- Staging persistente y vista previa obligatoria antes de importar.
- Detección heurística de posibles duplicados; un posible duplicado no se elimina ni bloquea automáticamente.
- Matching 1:1 de movimiento bancario con una línea existente del ledger.
- Conciliación por período, diferencia banco vs. contabilidad e historial inmutable al completar.
- UI de Bancos, importación, matching y conciliación.
- Selector nativo de archivos con permiso Tauri mínimo `dialog:allow-open`.

## Decisiones de integridad

1. Un movimiento importado es un hecho externo y **no crea automáticamente un JournalEntry**.
2. Una fila importada solo puede llegar a `bank_transactions` desde un lote `previewed` y una fila de staging válida/posible duplicado.
3. Los matches deben usar la cuenta contable vinculada a la cuenta financiera, un asiento contabilizado y el mismo importe/dirección económica.
4. Una conciliación completada, sus items y los matches reconciliados son inmutables.
5. Los importes del Import Engine se convierten a unidades menores con parsing entero; no se usa `f32`/`f64` para dinero.
6. La huella de duplicado es una heurística indexada, no una restricción UNIQUE, para evitar falsos positivos destructivos.

## Base de datos

Migración nueva:

- `database/migrations/0004_banking.sql`

Objetos principales:

- `bank_accounts`
- `bank_import_batches`
- `bank_import_rows`
- `bank_transactions`
- `bank_transaction_matches`
- `reconciliations`
- `reconciliation_items`
- vista `bank_transactions_status`

Las migraciones 0001–0004 se aplicaron conjuntamente sobre SQLite en memoria durante la suite acumulada.

## Tests ejecutados

Comando principal:

```text
python3 scripts/verify_phase4.py
```

Resultado final:

```text
Ran 56 tests
OK
```

La suite cubre Foundation, Accounting Engine, Operations y Banking. Entre otros casos:

- tipos de cuenta financiera compatibles con el ledger;
- prohibición de saltarse la vista previa de importación;
- posibles duplicados detectables sin índice único destructivo;
- matching por cuenta/importe/dirección;
- inmutabilidad de conciliaciones completadas;
- phase guard sin tablas de Reports/Export/Fiscal;
- fixtures CSV con `;` y decimal `,`;
- fixture XLSX OOXML real;
- ausencia de `f32`/`f64` en el normalizador monetario.

Los verificadores históricos también se ejecutaron correctamente:

```text
python3 scripts/verify_foundation.py  -> Foundation OK
python3 scripts/verify_phase2.py      -> Phase 2 Accounting Engine OK
python3 scripts/verify_phase3.py      -> Phase 3 Operations OK
python3 scripts/verify_phase4.py      -> Phase 4 Banking OK / 56 tests OK
```

## Frontend y configuración

Se hizo un smoke-check de sintaxis usando la instalación global de TypeScript con `transpileModule` sobre los archivos ejecutables bajo `apps/desktop/src`:

```text
TypeScript/TSX syntax OK: 19 source files
```

Configuración parseada correctamente:

```text
JSON OK: 5 files
TOML OK: 13 files
```

Además se comprobó:

- todos los miembros declarados del Cargo workspace tienen `Cargo.toml`;
- no hay `TODO!`, `unimplemented!`, `TODO` ni `FIXME` en el código nuevo de Fase 4;
- no existen módulos/tablas nuevos de Fase 5 o Fiscal.

## Limitaciones de verificación del entorno

El entorno de ejecución disponible contiene:

```text
Node v22.16.0
npm 10.9.2
```

pero **no contiene `cargo` ni `rustc`**. Por ello no se afirma haber ejecutado:

- `cargo check`;
- `cargo test` de los crates Rust;
- `cargo clippy`;
- `cargo fmt --check`;
- build/empaquetado nativo de Tauri.

`apps/desktop/node_modules` tampoco está instalado en este entorno, por lo que el typecheck completo y `vite build` requieren primero resolver las dependencias npm. No se fabricó un lockfile sin una instalación real.

Estas comprobaciones deben ser las primeras acciones en un entorno de desarrollo con Rust y dependencias npm disponibles.

## Estado de fase

**Fase 4: implementada dentro del alcance acordado, con verificación SQLite/estructura/sintaxis disponible en este entorno.**

La Fase 5 (Reports/Export) no se ha iniciado.
