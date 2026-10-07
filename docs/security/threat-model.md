# Threat model inicial

Activos: ledger SQLite, documentos, perfil fiscal, backups y credenciales locales.

Controles implementados: acceso SQLite únicamente desde Rust, foreign keys y transacciones, historial contable inmutable, audit log, deduplicación documental por SHA-256, backups cifrados XChaCha20-Poly1305 con Argon2id, CSP Tauri y permisos mínimos.

Fuera de alcance actual: sincronización cloud, multiusuario por red, recuperación remota de contraseña y HSM/TPM. La pérdida de la frase de paso de un backup cifrado implica pérdida de acceso a ese backup.
