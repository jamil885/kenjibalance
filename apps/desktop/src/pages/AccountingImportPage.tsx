import { useState } from "react";
import { open } from "@tauri-apps/plugin-dialog";
import { inspectAccountingImportFile, type AccountingImportFileInspection, type AccountingImportSourceType } from "../services/backend";

const sourceTypes = [
  ["general_ledger", "Libro mayor"],
  ["general_journal", "Diario general"],
  ["trial_balance", "Balance de comprobación"],
  ["chart_of_accounts", "Catálogo de cuentas"],
] as const;

export function AccountingImportPage() {
  const [sourceType, setSourceType] = useState<AccountingImportSourceType>("general_ledger");
  const [filePath, setFilePath] = useState<string | null>(null);
  const [inspection, setInspection] = useState<AccountingImportFileInspection | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function chooseFile() {
    const selected = await open({
      multiple: false,
      filters: [{ name: "Archivos contables", extensions: ["xlsx", "xls", "xlsm", "xlsb", "ods", "csv"] }],
    });
    if (typeof selected !== "string") return;
    setFilePath(selected);
    setInspection(null);
    setError(null);
    await inspect(selected, null);
  }

  async function inspect(path: string, sheetName: string | null) {
    setBusy(true);
    setError(null);
    try {
      const result = await inspectAccountingImportFile(path, sourceType, sheetName);
      setInspection(result);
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
        <span className="phase-badge">Importación · Fase 1</span>
      </section>

      <section className="panel form-panel page-stack">
        <div>
          <h3>1. Selecciona el tipo de información</h3>
          <p>Indica qué representa el archivo. Esta selección orientará las reglas de validación de la siguiente etapa.</p>
          <label className="field" htmlFor="accounting-import-type">Tipo de documento</label>
          <select id="accounting-import-type"  value={sourceType} onChange={(event) => setSourceType(event.target.value as AccountingImportSourceType)}>
            {sourceTypes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>

        <div>
          <h3>2. Selecciona el archivo</h3>
          <p>Formatos compatibles en esta etapa: Excel (XLSX, XLS, XLSM, XLSB), ODS y CSV.</p>
          <button className="secondary-button" type="button" onClick={() => void chooseFile()} disabled={busy}>
            {busy ? "Analizando archivo…" : "Seleccionar archivo"}
          </button>
          {filePath && <p className="muted-text">{filePath.split(/[\\/]/).pop()}</p>}
        </div>
      </section>

      {error && <div className="inline-alert inline-alert--error" role="alert">{error}</div>}

      {inspection && (
        <section className="panel table-panel page-stack">
          <div>
            <h3>3. Revisión del contenido</h3>
            <p>Tipo: {sourceTypes.find(([value]) => value === sourceType)?.[1]} · Archivo: <strong>{inspection.fileName}</strong> · Formato: {inspection.format.toUpperCase()} · {inspection.headers.length} columnas detectadas.</p>
            <p>{mappedFields} campos sugeridos automáticamente. Revisa las cabeceras antes de continuar.</p>
          </div>

          {inspection.availableSheets.length > 0 && (
            <div>
              <label className="field-label" htmlFor="accounting-import-sheet">Hoja de cálculo</label>
              <select
                id="accounting-import-sheet"
                className="field-input"
                value={inspection.sheetName ?? ""}
                onChange={(event) => filePath && void inspect(filePath, event.target.value || null)}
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
          <p className="muted-text">Se muestran hasta 8 filas de ejemplo. Todavía no se ha escrito ningún dato en las cuentas ni se han creado asientos.</p>
        </section>
      )}

      <section className="panel">
        <h3>Protección de tus registros</h3>
        <p>Esta pantalla solo inspecciona el archivo. La siguiente fase añadirá el mapeo de columnas, validación contable, detección de duplicados, vista previa completa y confirmación controlada antes de integrar información.</p>
      </section>
    </div>
  );
}
