# Build y empaquetado

## Requisitos
- Node >= 22.12
- Rust según `rust-toolchain.toml`
- dependencias del sistema requeridas por Tauri 2/WebView2/WebKitGTK

## Desarrollo
```bash
npm install
cargo check --workspace
npm run build
npm run tauri -- dev
```

## Windows 11
```powershell
npm install
cargo test --workspace
npm run tauri -- build --bundles msi,nsis
```

## Ubuntu
Instalar primero las dependencias Tauri/WebKitGTK de la distribución y después:
```bash
npm install
cargo test --workspace
npm run tauri -- build --bundles deb,appimage
```

Nunca publicar un instalador si `scripts/verify_release.py` no termina correctamente.
