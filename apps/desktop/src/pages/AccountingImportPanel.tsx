import { open } from "@tauri-apps/plugin-dialog";
import { useState } from "react";
import {
  previewAccountingImport,
  type AccountingColumnMapping,
  type AccountingImportPreview,
} from "../services/backend";

const fields: { key: keyof AccountingColumnMapping; label: string }[] = [
  { key: "entry", label: "Número de asiento" },
  { key: "date", label: "Fecha" },
  { key: "account", label: "Código de cuenta" },
  { key: "description", label: "Concepto" },
  { key: "debit", label: "Debe" },
  { key: "credit", label: "Haber" },
];

export function AccountingImportPanel() {
  const [path, setPath] = useState("");
  const [sheet, setSheet] = useState("");
  const [preview, setPreview] = useState<AccountingImportPreview | null>(null);
  const [mapping, setMapping] = useState<AccountingColumnMapping | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function pickFile() {
    setError(null);
    const selected = await open({
      multiple: false, directory: false,
      filters: [{ name: "Hojas de cálculo", extensions: ["csv", "xlsx", "xls", "xlsb", "ods"] }],
    });
    if (typeof selected === "string") {
      setPath(selected); setSheet(""); setMapping(null); setPreview(null);
    }
  }

  async function inspect(custom: AccountingColumnMapping | null) {
    if (!path) return;
    setBusy(true); setError(null);
    try {
      const result = await previewAccountingImport(path, sheet.trim() || null, custom);
      setPreview(result);
      setMapping(result.mapping);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally { setBusy(false); }
  }

  return (
    <section className="panel form-panel" style={{ display: "grid", gap: 16 }}>
      <div>
        <p className="section-kicker">Migración de empresas</p>
        <h3>Importar asientos desde Excel o CSV</h3>
        <p>Selecciona un archivo local, relaciona sus columnas y examina posibles errores antes de importar.</p>
        <div className="inline-alert">Versión de vista previa: <strong>no guarda registros</strong> ni modifica tus libros contables.</div>
      </div>
      <div className="form-actions">
        <button className="secondary-button" type="button" onClick={() => void pickFile()} disabled={busy}>Seleccionar archivo</button>
        <button className="primary-button" type="button" onClick={() => void inspect(null)} disabled={busy || !path}>{busy ? "Validando…" : "Analizar archivo"}</button>
      </div>
      {path && <p style={{ overflowWrap: "anywhere" }}><strong>Archivo:</strong> {path}</p>}
      {path && <label className="field"><span>Nombre de hoja (opcional, vacío = primera hoja)</span>
        <input value={sheet} onChange={event => { setSheet(event.target.value); setPreview(null); }} placeholder="Hoja1" /></label>}
      {error && <div className="inline-alert inline-alert--error" role="alert">{error}</div>}
      {preview && <>
        <p><strong>Resultado:</strong> {preview.entries.length} asientos válidos · {preview.issues.length} incidencias.</p>
        {preview.headers.length > 0 && mapping && <>
          <h4>Correspondencia de columnas</h4>
          <div className="form-grid">
            {fields.map(field => <label className="field" key={field.key}><span>{field.label}</span>
              <select value={mapping[field.key]} onChange={event => setMapping({ ...mapping, [field.key]: event.target.value })}>
                <option value="">Seleccionar…</option>
                {preview.headers.map((header, index) => <option key={index} value={header}>{header || "(vacía)"}</option>)}
              </select></label>)}
          </div>
          <button className="secondary-button" type="button" onClick={() => void inspect(mapping)} disabled={busy}>Revalidar columnas</button>
        </>}
        {preview.headers.length > 0 && !mapping && <>
          <p>Selecciona las columnas manualmente para poder validar el archivo.</p>
          <button className="secondary-button" type="button" onClick={() => {
            const first = preview.headers[0] ?? "";
            setMapping({ entry:first,date:first,account:first,description:first,debit:first,credit:first });
          }}>Configurar columnas</button>
        </>}
        {mapping && preview.headers.length > 0 && !preview.canImport && <p>Corrige las incidencias y vuelve a analizar; ninguna fila se ha escrito.</p>}
        {preview.issues.length > 0 && <div className="table-scroll"><table className="data-table"><thead><tr><th>Fila</th><th>Incidencia</th></tr></thead>
          <tbody>{preview.issues.slice(0, 100).map((issue,index) => <tr key={index}><td>{issue.row}</td><td>{issue.message}</td></tr>)}</tbody></table>
          {preview.issues.length > 100 && <p>Se muestran las primeras 100 incidencias.</p>}</div>}
        {preview.entries.length > 0 && <div className="table-scroll"><table className="data-table"><thead><tr><th>Asiento</th><th>Fecha</th><th>Concepto</th><th>Líneas</th><th>Debe</th><th>Haber</th></tr></thead>
          <tbody>{preview.entries.slice(0, 100).map(entry => <tr key={entry.sourceId}>
            <td>{entry.sourceId}</td><td>{entry.date}</td><td>{entry.description}</td>
            <td>{entry.lines.length}</td><td>{(entry.debitMinor/100).toFixed(2)}</td><td>{(entry.creditMinor/100).toFixed(2)}</td>
          </tr>)}</tbody></table>
          {preview.entries.length > 100 && <p>Se muestran los primeros 100 asientos.</p>}</div>}
        {preview.canImport && <div className="inline-alert inline-alert--success">Validación estructural correcta. El guardado transaccional se habilitará en la siguiente fase, después de validar catálogo, períodos y duplicados.</div>}
      </>}
    </section>
  );
}
