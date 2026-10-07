# Fase 9 suplementaria — Release Readiness

Esta fase no pertenece al plan original de ocho fases; se añade para cumplir el incremento adicional solicitado sin mezclar nuevas funciones de negocio.

Gate de release:
1. Todas las migraciones 0001–0007 aplican desde una base vacía.
2. Invariantes contables y bancarias pasan.
3. Paquete fiscal 2026 contiene autoridad, fuentes, fecha y versión.
4. No existe acceso SQL desde React.
5. Build TypeScript/Vite limpio.
6. `cargo fmt --check`, `cargo clippy -- -D warnings` y `cargo test --workspace`.
7. Build Tauri en Windows y Ubuntu.
8. Crear backup cifrado, verificarlo y ensayar restauración en copia temporal.
9. Smoke test de alta de organización → catálogo → asiento → reporte → backup.

El CI incluido ejecuta verificaciones en Ubuntu y Windows; los instaladores siguen requiriendo firma/certificados de distribución antes de release comercial.
