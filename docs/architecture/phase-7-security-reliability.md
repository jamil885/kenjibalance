# Fase 7 — Security & Reliability

Incluye autenticación local con hash Argon2, auditoría, documentos gestionados localmente y deduplicados por SHA-256, metadata de backups, backups cifrados con XChaCha20-Poly1305 y restauración controlada. Los períodos cerrados y la reversión ya eran invariantes del Accounting Engine y se conservan.

Antes de sustituir la base activa durante una restauración, el backup se descifra en staging, se exige una base candidata presente y se ejecuta `PRAGMA integrity_check`. La base activa hace `wal_checkpoint(TRUNCATE)`, se conserva una copia `.pre-restore.sqlite3`, se eliminan sidecars WAL/SHM y la base restaurada vuelve a validarse. Esto reduce el riesgo de reemplazar una base sana por un archivo corrupto o incoherente.
