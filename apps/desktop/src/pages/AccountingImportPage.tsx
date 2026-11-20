import { useState } from "react";
import { open } from "@tauri-apps/plugin-dialog";
import {
  abortAccountingImport,
  getLocalWorkspace,
  inspectAccountingImportFile,
  stageAccountingImport,
  type AccountingImportFileInspection,
  type AccountingImportSourceType,
  type AccountingImportStaging,
} from "../services/backend";

const sourceTypes = [
  ["general_ledger", "Libro mayor"],
  ["general_journal", "Diario general"],
  ["trial_balance", "Balance de comprobación"],
  ["chart_of_accounts", "Catálogo de cuentas"],
] as const;

type NormalizedRow = {
  date?: string | null;
  description?: string | null;
  accountCode?: string | null;
  accountName?: string | null;
  debitMinor?: number | null;
  creditMinor?: number | null;
  balanceMinor?: number | null;
};

function money(value: number | null | undefined): string {
  if (value == null) return "—";
  return (value / 100).toLocaleString("es-PA", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function AccountingImportPage() {
  const [sourceType, setSourceType] = useState<AccountingImportSourceType>("general_ledger");
  const [filePath, setFilePath] = useState<string | null>(null);
  const [inspection, setInspection] = useState<AccountingImportFileInspection | null>(null);
  const [staging, setStaging] = useState<AccountingImportStaging | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function chooseFile() {
    const selected = await open({
      multiple: false,
      filters: [{ name: "Archivos contables", extensions: ["xlsx", "xls", "xlsm", "xlsb", "ods", "csv"] }],
    });
    if (typeof selected !== "string") return;
    setFilePath(selected);
    setStaging(null);
    setInspection(null);
    setError(null);
    setNotice(null);
    await inspect(selected, null, sourceType);
  }

  async function inspect(path: string, sheetName: string | null, type: AccountingImportSourceType) {
    setBusy(true);
    setError(null);
    try {
      const result = await inspectAccountingImportFile(path, type, sheetName);
      setInspection(result);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  async function stage() {
    if (!filePath || !inspection) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const workspace = await getLocalWorkspace();
      if (!workspace) throw new Error("Primero debes crear o seleccionar el espacio de trabajo de la organización.");
      const result = await stageAccountingImport(
        filePath,
        sourceType,
        inspection.suggestedMapping,
        workspace.organizationId,
        workspace.userId,
        inspection.sheetName,
      );
      setStaging(result);
      setNotice("Importación guardada en staging. No se han creado cuentas ni asientos.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  async function abortStaging() {
    if (!staging) return;
    setBusy(true);
    setError(null);
    try {
      await abortAccountingImport(staging.batch.organizationId, staging.batch.id);
      setStaging({ ...staging, batch: { ...staging.batch, status: "aborted" } });
      setNotice("Lote cancelado. Las filas permanecen disponibles para auditoría.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  const mappedFields = inspection
    ? Object.entries(inspection.suggestedMapping).filter(([, value]) => value !== null).length
    : 0;

  return (
    <div className="accounting-page banking-page">
      <section className="banking-header panel">
        <div>
          <p className="section-kicker">Migración de datos</p>
          <h2>Importación contable</h2>
          <p>Prepara libros y registros existentes para incorporarlos a KenjiBalance con validación previa.</p>
        </div>
        <span className="phase-badge">Importación · Fase 2</span>
      </section>

      <section className="panel form-panel page-stack">
        <div>
          <h3>1. Selecciona el tipo de información</h3>
          <p>Indica qué representa el archivo. La validación depende del tipo de documento.</p>
          <label className="field" htmlFor="accounting-import-type">Tipo de documento</label>
          <select
            id="accounting-import-type"
            value={sourceType}
            disabled={busy || !!staging}
            onChange={(event) => {
              const next = event.target.value as AccountingImportSourceType;
              setSourceType(next);
              setStaging(null);
              if (filePath) void inspect(filePath, inspection?.sheetName ?? null, next);
            }}
          >
            {sourceTypes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>

        <div>
          <h3>2. Selecciona el archivo</h3>
          <p>Formatos compatibles: Excel (XLSX, XLS, XLSM, XLSB), ODS y CSV.</p>
          <button className="secondary-button" type="button" onClick={() => void chooseFile()} disabled={busy || !!staging}>
            {busy ? "Procesando…" : "Seleccionar archivo"}
          </button>
          {filePath && <p className="muted-text">{filePath.split(/[\\/]/).pop()}</p>}
        </div>
      </section>

      {error && <div className="inline-alert inline-alert--error" role="alert">{error}</div>}
      {notice && <div className="inline-alert" role="status">{notice}</div>}

      {inspection && (
        <section className="panel table-panel page-stack">
          <div>
            <h3>3. Revisión y preparación</h3>
            <p>Tipo: {sourceTypes.find(([value]) => value === sourceType)?.[1]} · Archivo: <strong>{inspection.fileName}</strong> · Formato: {inspection.format.toUpperCase()} · {inspection.headers.length} columnas.</p>
            <p>{mappedFields} campos sugeridos automáticamente. El lote se validará contra el catálogo y los períodos de esta organización.</p>
          </div>

          {inspection.availableSheets.length > 0 && (
            <div>
              <label className="field-label" htmlFor="accounting-import-sheet">Hoja de cálculo</label>
              <select
                id="accounting-import-sheet"
                className="field-input"
                value={inspection.sheetName ?? ""}
                disabled={busy}
                onChange={(event) => filePath && void inspect(filePath, event.target.value || null, sourceType)}
              >
                {inspection.availableSheets.map((sheet) => <option key={sheet} value={sheet}>{sheet}</option>)}
              </select>
            </div>
          )}

          <div className="table-scroll">
            <table className="data-table">
              <thead><tr>{inspection.headers.map((header, index) => <th key={index}>{header || `Columna ${index + 1}`}</th>)}</tr></thead>
              <tbody>
                {inspection.sampleRows.map((row, rowIndex) => (
                  <tr key={rowIndex}>{inspection.headers.map((_, columnIndex) => <td key={columnIndex}>{row[columnIndex] ?? ""}</td>)}</tr>
                ))}
                {inspection.sampleRows.length === 0 && <tr><td colSpan={Math.max(inspection.headers.length, 1)}>No hay filas de datos para mostrar.</td></tr>}
              </tbody>
            </table>
          </div>
          <div className="button-row">
            <button className="primary-button" type="button" onClick={() => void stage()} disabled={busy || !!staging}>
              {busy ? "Validando y guardando…" : "Validar y guardar en staging"}
            </button>
          </div>
          <p className="muted-text">Guardar en staging no crea cuentas ni asientos, ni modifica saldos contables.</p>
        </section>
      )}

      {staging && (
        <section className="panel table-panel page-stack">
          <div>
            <h3>4. Resultado de validación</h3>
            <p>Lote <strong>{staging.batch.id}</strong> · Estado: <strong>{staging.batch.status}</strong> · SHA-256: <code>{staging.batch.sourceFileHash}</code></p>
            <div className="summary-grid">
              <div><span>Total filas</span><strong>{staging.batch.totalRows}</strong></div>
              <div><span>Válidas</span><strong>{staging.batch.validRows}</strong></div>
              <div><span>Inválidas</span><strong>{staging.batch.invalidRows}</strong></div>
              <div><span>Duplicadas</span><strong>{staging.batch.duplicateRows}</strong></div>
            </div>
          </div>
          <div className="table-scroll">
            <table className="data-table">
              <thead><tr><th>Fila</th><th>Fecha</th><th>Cuenta</th><th>Débito</th><th>Crédito</th><th>Estado</th><th>Detalle</th></tr></thead>
              <tbody>
                {staging.rows.map((row) => {
                  const normalized = JSON.parse(row.normalizedJson) as NormalizedRow;
                  return (
                    <tr key={row.id}>
                      <td>{row.sourceRowNumber}</td>
                      <td>{normalized.date ?? "—"}</td>
                      <td>{normalized.accountCode ?? "—"} {normalized.accountName ?? ""}</td>
                      <td>{money(normalized.debitMinor)}</td>
                      <td>{money(normalized.creditMinor)}</td>
                      <td>{row.validationStatus}</td>
                      <td>{row.validationMessage ?? "—"}</td>
                    </tr>
                  );
                })}
                {staging.rows.length === 0 && <tr><td colSpan={7}>El lote no contiene filas.</td></tr>}
              </tbody>
            </table>
          </div>
          <p className="muted-text">La vista muestra todas las filas persistidas y sus observaciones. Los lotes en staging aún no se incorporan al libro contable.</p>
          {staging.batch.status === "staged" && (
            <div className="button-row">
              <button className="secondary-button" type="button" onClick={() => void abortStaging()} disabled={busy}>Cancelar lote</button>
            </div>
          )}
        </section>
      )}

      <section className="panel">
        <h3>Protección de tus registros</h3>
        <p>El staging es persistente y está aislado por organización. Se verifica el hash del archivo, los códigos de cuenta, su estado y contabilización, los períodos abiertos y el equilibrio de los grupos de asiento. No se contabiliza ni se altera ningún registro existente.</p>
      </section>
    </div>
  );
}
