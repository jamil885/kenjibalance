import { useMemo, useState } from "react";
import { open } from "@tauri-apps/plugin-dialog";
import {
  abortAccountingImport, confirmAccountingImport, getLocalWorkspace, inspectAccountingImportFile, revertAccountingImport,
  previewAccountingImport, stageAccountingImport,
  type AccountingImportFileInspection, type AccountingImportMapping,
  type AccountingImportSourceType, type AccountingImportStaging,
  type PreparedAccountingImport,
} from "../services/backend";

const sourceTypes = [
  ["general_ledger", "Libro mayor"], ["general_journal", "Diario general"],
  ["trial_balance", "Balance de comprobación"], ["chart_of_accounts", "Catálogo de cuentas"],
] as const;
const fields: Array<[keyof AccountingImportMapping, string]> = [
  ["entryKey", "Identificador de asiento"], ["date", "Fecha"], ["description", "Descripción"],
  ["accountCode", "Código de cuenta"], ["accountName", "Nombre de cuenta"],
  ["accountType", "Tipo de cuenta"], ["normalBalance", "Naturaleza"],
  ["debit", "Débito"], ["credit", "Crédito"], ["balance", "Saldo"],
];
function money(value: number | null | undefined): string {
  if (value == null) return "—";
  return (value / 100).toLocaleString("es-PA", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
function safeRow(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object") return {};
  return value as Record<string, unknown>;
}
export function AccountingImportPage() {
  const [sourceType, setSourceType] = useState<AccountingImportSourceType>("general_ledger");
  const [filePath, setFilePath] = useState<string | null>(null);
  const [inspection, setInspection] = useState<AccountingImportFileInspection | null>(null);
  const [mapping, setMapping] = useState<AccountingImportMapping | null>(null);
  const [preview, setPreview] = useState<PreparedAccountingImport | null>(null);
  const [staging, setStaging] = useState<AccountingImportStaging | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function inspect(path: string, sheetName: string | null, type: AccountingImportSourceType) {
    setBusy(true); setError(null); setPreview(null); setStaging(null);
    try {
      const result = await inspectAccountingImportFile(path, type, sheetName);
      setInspection(result); setMapping(result.suggestedMapping);
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }
  async function chooseFile() {
    const selected = await open({ multiple: false, filters: [{ name: "Archivos contables", extensions: ["xlsx", "xls", "xlsm", "xlsb", "ods", "csv"] }] });
    if (typeof selected !== "string") return;
    setFilePath(selected); setNotice(null); await inspect(selected, null, sourceType);
  }
  async function makePreview() {
    if (!filePath || !inspection || !mapping) return;
    setBusy(true); setError(null); setNotice(null);
    try { setPreview(await previewAccountingImport(filePath, sourceType, mapping, inspection.sheetName)); }
    catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }
  async function stage() {
    if (!filePath || !inspection || !mapping || !preview) return;
    const workspace = await getLocalWorkspace();
    if (!workspace) { setError("Primero debes crear o seleccionar el espacio de trabajo de la organización."); return; }
    setBusy(true); setError(null);
    try {
      const result = await stageAccountingImport(filePath, sourceType, mapping, workspace.organizationId, workspace.userId, preview.sourceFileHash, inspection.sheetName);
      setStaging(result); setNotice("Vista previa validada y lote guardado en staging. No se han creado cuentas ni asientos.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }
  async function abortStaging() {
    if (!staging) return;
    const workspace = await getLocalWorkspace();
    if (!workspace || workspace.organizationId !== staging.batch.organizationId) {
      setError("No se pudo verificar el espacio de trabajo de la organización.");
      return;
    }
    setBusy(true); setError(null);
    try {
      await abortAccountingImport(staging.batch.organizationId, staging.batch.id, workspace.userId);
      setStaging({ ...staging, batch: { ...staging.batch, status: "aborted" } });
      setNotice("Lote cancelado. Las filas permanecen disponibles para auditoría.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }

  async function confirmStaging() {
    if (!staging) return;
    const workspace = await getLocalWorkspace();
    if (!workspace || workspace.organizationId !== staging.batch.organizationId) {
      setError("No se pudo verificar el espacio de trabajo de la organización.");
      return;
    }
    setBusy(true); setError(null); setNotice(null);
    try {
      const result = await confirmAccountingImport(staging.batch.organizationId, staging.batch.id, workspace.userId);
      setStaging({ ...staging, batch: result.batch });
      if (sourceType === "trial_balance") {
        setNotice("Balance de comprobación confirmado y conservado como evidencia de auditoría. No se crearon asientos.");
      } else if (sourceType === "chart_of_accounts") {
        setNotice(`Catálogo confirmado: ${result.createdAccountIds.length} cuentas creadas.`);
      } else {
        setNotice(`Importación confirmada: ${result.createdJournalEntryIds.length} asientos creados como borradores. Ninguno fue contabilizado.`);
      }
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }
  async function revertConfirmedBatch() {
    if (!staging || staging.batch.status !== "confirmed") return;
    if (!window.confirm("¿Revertir esta importación? Los borradores se retirarán y las cuentas importadas se conservarán desactivadas. Si algún asiento ya fue contabilizado, la operación completa se rechazará y deberás revertirlo primero desde el flujo contable con una fecha y período válidos.")) return;
    const workspace = await getLocalWorkspace();
    if (!workspace || workspace.organizationId !== staging.batch.organizationId) {
      setError("No se pudo verificar el espacio de trabajo de la organización.");
      return;
    }
    setBusy(true); setError(null); setNotice(null);
    try {
      const batch = await revertAccountingImport(staging.batch.organizationId, staging.batch.id, workspace.userId);
      setStaging({ ...staging, batch });
      setNotice("Importación revertida. Se retiraron los borradores, se desactivaron las cuentas importadas y se conservaron las evidencias de auditoría.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }
  const mappedCount = useMemo(() => fields.filter(([key]) => !!mapping?.[key]).length, [mapping]);
  const rows = preview?.rows ?? [];
  const validCount = rows.filter(row => row.validationStatus === "valid").length;
  const invalidCount = rows.filter(row => row.validationStatus === "invalid").length;

  return <div className="accounting-page banking-page">
    <section className="banking-header panel">
      <div><p className="section-kicker">Migración de datos</p><h2>Importación contable</h2>
        <p>Configura las columnas y revisa todos los registros antes de guardarlos.</p></div>
      <span className="phase-badge">Importación · Fase 5</span>
    </section>
    <section className="panel form-panel page-stack">
      <div><h3>1. Tipo de información</h3><label className="field" htmlFor="accounting-import-type">Tipo de documento</label>
        <select id="accounting-import-type" value={sourceType} disabled={busy || !!staging} onChange={e => {
          const next = e.target.value as AccountingImportSourceType; setSourceType(next);
          if (filePath) void inspect(filePath, inspection?.sheetName ?? null, next);
        }}>{sourceTypes.map(([value,label]) => <option key={value} value={value}>{label}</option>)}</select></div>
      <div><h3>2. Archivo</h3><p>Excel (XLSX, XLS, XLSM, XLSB), ODS y CSV.</p>
        <button className="secondary-button" type="button" onClick={() => void chooseFile()} disabled={busy || !!staging}>Seleccionar archivo</button>
        {filePath && <p className="muted-text">{filePath.split(/[\\/]/).pop()}</p>}</div>
    </section>
    {error && <div className="inline-alert inline-alert--error" role="alert">{error}</div>}
    {notice && <div className="inline-alert" role="status">{notice}</div>}
    {inspection && mapping && <section className="panel table-panel page-stack">
      <div><h3>3. Mapeo configurable</h3><p>{inspection.fileName} · {inspection.format.toUpperCase()} · {inspection.headers.length} columnas · {mappedCount} campos asignados.</p></div>
      {inspection.availableSheets.length > 0 && <div><label className="field-label" htmlFor="accounting-import-sheet">Hoja</label>
        <select id="accounting-import-sheet" className="field-input" value={inspection.sheetName ?? ""} disabled={busy}
          onChange={e => filePath && void inspect(filePath, e.target.value || null, sourceType)}>
          {inspection.availableSheets.map(sheet => <option key={sheet} value={sheet}>{sheet}</option>)}</select></div>}
      <div className="form-grid">
        {fields.map(([key,label]) => <div key={key}><label className="field-label" htmlFor={`mapping-${key}`}>{label}</label>
          <select id={`mapping-${key}`} className="field-input" value={mapping[key] ?? ""}
            disabled={busy || !!staging} onChange={e => { setMapping({ ...mapping, [key]: e.target.value || null }); setPreview(null); }}>
            <option value="">— No asignar —</option>{inspection.headers.map(header => <option key={header} value={header}>{header}</option>)}</select></div>)}
      </div>
      <div className="form-grid">
        <div><label className="field-label" htmlFor="import-decimal">Separador decimal</label>
          <select id="import-decimal" className="field-input" value={mapping.decimalSeparator ?? "dot"} onChange={e => {setMapping({...mapping,decimalSeparator:e.target.value as "dot"|"comma"});setPreview(null);}}>
            <option value="dot">Punto (1,234.56)</option><option value="comma">Coma (1.234,56)</option></select></div>
        <div><label className="field-label" htmlFor="import-date-order">Orden de fecha</label>
          <select id="import-date-order" className="field-input" value={mapping.dateOrder ?? "dmy"} onChange={e => {setMapping({...mapping,dateOrder:e.target.value as "dmy"|"mdy"|"ymd"});setPreview(null);}}>
            <option value="dmy">Día / Mes / Año</option><option value="mdy">Mes / Día / Año</option><option value="ymd">Año / Mes / Día</option></select></div>
      </div>
      <h3>Muestra del archivo</h3><div className="table-scroll"><table className="data-table"><thead><tr>{inspection.headers.map((h,i)=><th key={i}>{h || `Columna ${i+1}`}</th>)}</tr></thead>
        <tbody>{inspection.sampleRows.map((row,i)=><tr key={i}>{inspection.headers.map((_,j)=><td key={j}>{row[j] ?? ""}</td>)}</tr>)}</tbody></table></div>
      <div className="button-row"><button className="primary-button" type="button" onClick={() => void makePreview()} disabled={busy || !!staging}>{busy ? "Procesando…" : "Generar vista previa completa"}</button></div>
    </section>}
    {preview && <section className="panel table-panel page-stack">
      <div><h3>4. Vista previa normalizada</h3><p>{rows.length} filas procesadas. Válidas: {validCount} · Inválidas: {invalidCount}. Aún no se ha modificado la contabilidad.</p></div>
      <div className="table-scroll"><table className="data-table"><thead><tr><th>Fila</th><th>Fecha</th><th>Asiento</th><th>Cuenta</th><th>Descripción</th><th>Débito</th><th>Crédito</th><th>Saldo</th><th>Validación</th><th>Detalle</th></tr></thead>
        <tbody>{rows.map((row,i)=>{const n=safeRow(row);return <tr key={i}>
          <td>{String(n.sourceRowNumber ?? i+2)}</td><td>{String(n.date ?? "—")}</td><td>{String(n.entryKey ?? "—")}</td>
          <td>{String(n.accountCode ?? "—")} {String(n.accountName ?? "")}</td><td>{String(n.description ?? "—")}</td>
          <td>{money(typeof n.debitMinor==="number"?n.debitMinor:null)}</td><td>{money(typeof n.creditMinor==="number"?n.creditMinor:null)}</td>
          <td>{money(typeof n.balanceMinor==="number"?n.balanceMinor:null)}</td><td>{String(n.validationStatus ?? "—")}</td><td>{String(n.validationMessage ?? "—")}</td>
        </tr>})}</tbody></table></div>
      <p className="muted-text">La vista previa vuelve a generarse al cambiar el mapeo. No crea cuentas ni asientos.</p>
      {!staging && <div className="button-row"><button className="primary-button" type="button" onClick={() => void stage()} disabled={busy || rows.length===0 || invalidCount>0}>
        {busy ? "Guardando…" : "Confirmar y guardar en staging"}</button></div>}
    </section>}
    {staging && <section className="panel table-panel page-stack"><h3>5. Lote guardado</h3>
      <p>Lote <strong>{staging.batch.id}</strong> · Estado: <strong>{staging.batch.status}</strong> · SHA-256: <code>{staging.batch.sourceFileHash}</code></p>
      <p>{staging.batch.totalRows} filas · {staging.batch.validRows} válidas · {staging.batch.invalidRows} inválidas · {staging.batch.duplicateRows} duplicadas.</p>
      {staging.batch.status==="staged" && <div className="button-row">
        <button className="primary-button" type="button" onClick={() => void confirmStaging()}
          disabled={busy || staging.rows.length===0 || staging.rows.some(row => row.validationStatus!=="valid")}>
          {busy ? "Confirmando…" : "Confirmar importación contable"}
        </button>
        <button className="secondary-button" type="button" onClick={() => void abortStaging()} disabled={busy}>Cancelar lote</button>
      </div>}
      {staging.batch.status==="confirmed" && <><p>Confirmado. Los asientos creados permanecen como borradores hasta su contabilización explícita.</p>
        <div className="button-row"><button className="secondary-button" type="button" onClick={() => void revertConfirmedBatch()} disabled={busy}>
          {busy ? "Revirtiendo…" : "Revertir importación"}
        </button></div></>}
      {staging.batch.status==="reverted" && <p>Importación revertida. Las filas y referencias de auditoría permanecen conservadas.</p>}
    </section>}
    <section className="panel"><h3>Protección de tus registros</h3><p>La vista previa no escribe en el libro. El staging es persistente y aislado por organización. La confirmación crea cuentas o borradores de asiento en una transacción atómica. Los balances de comprobación quedan como evidencia de auditoría y nunca se contabilizan asientos automáticamente.</p></section>
  </div>;
}
