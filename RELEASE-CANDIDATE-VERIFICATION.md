# KenjiBalance — Release Candidate Build Verification

Fecha: 2026-10-05

## Objetivo

Cerrar la brecha entre el MVP fuente y un release instalable: compilar con Rust/Clippy real, generar instaladores Windows/Ubuntu y ejecutar pruebas end-to-end sobre el ejecutable instalado.

## Resultado en este entorno

### Verificado aquí

- Suite acumulada Python/SQLite: **85/85 tests OK**.
- `scripts/verify_release.py`: **OK**.
- 7 migraciones aplicables desde una base vacía.
- 26 archivos TS/TSX pasan el smoke-transpile sintáctico disponible.
- Se corrigió `scripts/verify_release.py` para eliminar la ruta absoluta `/opt/nvm/.../typescript` y resolver TypeScript de forma portable.
- Se corrigió `.github/workflows/ci.yml` para instalar dependencias frontend antes de ejecutar el verificador portable.
- Se añadió `kenjibalance --smoke-test` al binario desktop.
- El smoke test está diseñado para validar, dentro del binario compilado:
  1. migraciones SQLite;
  2. creación del workspace local;
  3. catálogo de cuentas;
  4. período contable;
  5. asiento balanceado y posting;
  6. estado de resultados y ecuación contable;
  7. contraseña local Argon2;
  8. creación y verificación de backup cifrado;
  9. restauración del backup;
  10. reapertura de la base restaurada.
- Se añadió `.github/workflows/release-candidate.yml` con builders nativos:
  - Ubuntu 22.04: `.deb` + AppImage, instalación del `.deb`, E2E sobre `/usr/bin/kenjibalance` y E2E de AppImage.
  - Windows: MSI + NSIS, smoke del binario compilado, instalación silenciosa NSIS y E2E sobre el binario instalado.
  - Checksums SHA-256 para artefactos de ambas plataformas.
  - Rust 1.99.0, `cargo fmt`, `cargo check`, Clippy `-D warnings`, `cargo test` y frontend build.
  - Resolución única de `Cargo.lock` y `package-lock.json` por ejecución; todos los jobs posteriores usan `--locked`/`npm ci`.

### No ejecutable desde este contenedor

- `cargo check`
- `cargo clippy`
- `cargo test`
- build nativo Tauri
- creación real de `.deb`, AppImage, `.msi` o NSIS
- instalación real de esos paquetes
- E2E contra el binario instalado

Motivos comprobados:

1. El contenedor Debian 13 no contiene `cargo` ni `rustc`.
2. El shell no tiene conectividad de red saliente/DNS, por lo que no puede instalar Rust ni descargar crates/npm.
3. GitHub aparece instalado en ChatGPT, pero esta sesión no expone ninguna acción de repositorio o GitHub Actions al runtime; tampoco existe `gh` autenticado en el contenedor. Por lo tanto no fue posible disparar el workflow remoto desde esta conversación.

## Gate para considerar el RC compilado

El release solo debe declararse compilado cuando `.github/workflows/release-candidate.yml` termine verde y produzca ambos artefactos:

- `kenjibalance-linux-x86_64`
- `kenjibalance-windows-x86_64`

El log debe contener `KENJIBALANCE_SMOKE_TEST_OK` para:

- binario Rust compilado;
- `/usr/bin/kenjibalance` instalado desde `.deb`;
- AppImage;
- `kenjibalance.exe` compilado;
- `kenjibalance.exe` instalado mediante NSIS.

## Estado

**Fuente preparada para compilación real; compilación/instaladores/E2E instalado aún no ejecutados por limitación del runtime disponible.**

No se debe presentar esta entrega como instalador validado hasta que el workflow anterior haya corrido en runners nativos.
