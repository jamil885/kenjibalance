#!/usr/bin/env python3
import json,sqlite3,subprocess,sys,tomllib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def fail(msg): raise SystemExit(msg)

def main():
 r=subprocess.run([sys.executable,'-m','unittest','discover','-s',str(ROOT/'tests'),'-p','test_*.py','-q'],cwd=ROOT)
 if r.returncode:return r.returncode
 db=sqlite3.connect(':memory:');db.execute('pragma foreign_keys=on')
 migrations=sorted((ROOT/'database/migrations').glob('*.sql'))
 if [p.name[:4] for p in migrations]!=['0001','0002','0003','0004','0005','0006','0007','0008','0009','0010']:fail('secuencia de migraciones inesperada')
 for p in migrations:db.executescript(p.read_text(encoding='utf-8'))
 required={'accounts','journal_entries','operations','bank_transactions','cash_flow_account_roles','fiscal_profiles','tax_declarations','audit_logs','documents','backups'}
 tables={r[0] for r in db.execute("select name from sqlite_master where type='table'")}
 if missing:=required-tables:fail(f'tablas faltantes: {sorted(missing)}')
 pack=json.loads((ROOT/'fiscal-rules/panama/2026/rules.json').read_text(encoding='utf-8'))
 meta=pack['metadata']
 if meta['jurisdiction']!='PA' or meta['tax_year']!=2026 or not meta.get('sources'):fail('paquete fiscal 2026 incompleto')
 if not all(s['url'].startswith('https://dgi.mef.gob.pa/') for s in meta['sources']):fail('fuente fiscal no oficial detectada')
 cargo=tomllib.loads((ROOT/'Cargo.toml').read_text(encoding='utf-8'))
 for member in cargo['workspace']['members']:
  if not (ROOT/member/'Cargo.toml').exists():fail(f'miembro workspace sin Cargo.toml: {member}')
 package=json.loads((ROOT/'apps/desktop/package.json').read_text(encoding='utf-8'))
 if '@tauri-apps/plugin-sql' in package.get('dependencies',{}):fail('SQL directo expuesto al frontend')
 # Run the workspace TypeScript compiler instead of depending on unstable compiler API enums.
 ts_files=[str(p) for p in (ROOT/'apps/desktop/src').rglob('*') if p.suffix in {'.ts','.tsx'} and not p.name.endswith('.d.ts')]
 npm='npm.cmd' if sys.platform.startswith('win') else 'npm'
 rr=subprocess.run([npm,'exec','--workspace','@kenjibalance/desktop','--','tsc','--noEmit','--project','tsconfig.json'],cwd=ROOT)
 if rr.returncode:fail('falló type-check TypeScript/TSX')
 print(f'Release readiness OK: {len(migrations)} migrations, {len(ts_files)} TS/TSX files, fiscal PA {meta["version"]}')
 print('Nota: cargo/rustc y build Tauri deben ejecutarse en CI/toolchain completo.')
 return 0
if __name__=='__main__':raise SystemExit(main())
