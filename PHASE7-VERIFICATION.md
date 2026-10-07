# Ledgeria — Fase 7 Verification

## Alcance
Fase 7 implementa Security & Reliability sobre las invariantes existentes de contabilidad, cierres y reversión.

### Construido
- Autenticación local con password hash Argon2.
- Documentos locales gestionados y deduplicados mediante SHA-256.
- Document links a objetos de negocio.
- Audit log para cambios relevantes.
- Backups cifrados con XChaCha20-Poly1305 y clave derivada con Argon2.
- Verificación y restauración de backups mediante staging.
- Copia de seguridad previa a restore (`.pre-restore.sqlite3`).
- `PRAGMA integrity_check` sobre base candidata y restaurada.
- `wal_checkpoint(TRUNCATE)` y limpieza de sidecars WAL/SHM antes de reemplazar la base.
- Migración `0007_security_reliability.sql` con credenciales, documentos, auditoría y backups.

## Pruebas
- Suite específica Reliability: 6 tests OK.
- Se verifican deduplicación documental, restricciones de credenciales, auditoría, primitivas de cifrado y endurecimiento del restore.

## Riesgo pendiente de release
El flujo criptográfico está implementado en fuente, pero la compilación/test Rust nativo aún debe ejecutarse en CI con toolchain completo antes de distribuir instaladores.
