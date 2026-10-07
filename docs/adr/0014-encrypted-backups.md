# ADR 0014 — Backups cifrados e íntegros

Los backups de Fase 7 son archivos locales `LDGBACKUP1` cifrados con XChaCha20-Poly1305. La clave se deriva de una frase de paso usando Argon2id y sal aleatoria. Antes de capturar la base se fuerza un WAL checkpoint. El archivo final se registra con SHA-256 y versión de esquema.

La restauración debe hacerse a un directorio temporal, validar el archive completo y solo después sustituir los datos activos; nunca se restaura parcialmente sobre una base abierta.
