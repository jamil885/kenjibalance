import type { Account, AccountType, LocalWorkspace } from "../services/backend";

export function todayIsoLocal() {
  const date = new Date();
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function formatMoney(minor: number, currency = "USD") {
  return new Intl.NumberFormat("es-PA", { style: "currency", currency }).format(minor / 100);
}

export function parseMoneyMinor(value: string): number {
  const normalized = value.trim().replace(",", ".");
  if (!/^\d+(\.\d{0,2})?$/.test(normalized)) throw new Error(`Importe inválido: ${value || "vacío"}`);
  const [whole, decimals = ""] = normalized.split(".");
  const minor = Number(whole) * 100 + Number(decimals.padEnd(2, "0"));
  if (!Number.isSafeInteger(minor) || minor <= 0) throw new Error("El importe debe ser mayor que cero.");
  return minor;
}

export function parseOptionalMoneyMinor(value: string): number {
  if (!value.trim()) return 0;
  const normalized = value.trim().replace(",", ".");
  if (!/^\d+(\.\d{0,2})?$/.test(normalized)) throw new Error(`Importe inválido: ${value}`);
  const [whole, decimals = ""] = normalized.split(".");
  const minor = Number(whole) * 100 + Number(decimals.padEnd(2, "0"));
  if (!Number.isSafeInteger(minor) || minor < 0) throw new Error("El importe no puede ser negativo.");
  return minor;
}

export function postable(accounts: Account[], type?: AccountType) {
  return accounts.filter((account) => account.isActive && account.isPostable && (!type || account.accountType === type));
}

export function requireWorkspace(workspace: LocalWorkspace | null | undefined) {
  return workspace !== undefined && workspace !== null;
}

export function PanelTitle({ eyebrow, title, meta }: { eyebrow: string; title: string; meta?: string }) {
  return <div className="panel-title"><div><span className="panel__eyebrow">{eyebrow}</span><h3>{title}</h3></div>{meta && <span className="muted-chip">{meta}</span>}</div>;
}

export function EmptyRow({ columns, text }: { columns: number; text: string }) {
  return <tr><td className="empty-table-cell" colSpan={columns}>{text}</td></tr>;
}

export function WorkspaceRequired() {
  return <section className="panel setup-card"><span className="panel__eyebrow">Configuración requerida</span><h2>Primero crea el espacio contable</h2><p className="operations-help">Ve a Contabilidad para crear la organización, catálogo de cuentas y período abierto antes de registrar operaciones.</p></section>;
}
