import { useState } from "react";
import { open } from "@tauri-apps/plugin-dialog";
import { confirmChartImport, previewChartImport, type ChartImportPreview, type LocalWorkspace } from "../services/backend";
export function ChartImportPanel({workspace,onImported}:{workspace:LocalWorkspace;onImported:()=>Promise<void>}) {
  const [file,setFile]=useState(""); const [sheet,setSheet]=useState("");
  const [preview,setPreview]=useState<ChartImportPreview|null>(null);
  const [busy,setBusy]=useState(false); const [error,setError]=useState("");
  const [confirm,setConfirm]=useState(false); const [done,setDone]=useState<number|null>(null);
  async function pick(){
    try {
      const path=await open({multiple:false,directory:false,filters:[{name:"Catálogo Excel/CSV",extensions:["csv","xlsx","xls","xlsb","ods"]}]});
      if(typeof path==="string"){setFile(path);setPreview(null);setConfirm(false);setDone(null);setError("");}
    }catch(e){setError(String(e));}
  }
  async function analyze(){
    if(!file)return; setBusy(true);setError("");setConfirm(false);setDone(null);
    try{setPreview(await previewChartImport(file,sheet.trim()||null));}catch(e){setError(String(e));}
    finally{setBusy(false);}
  }
  async function save(){
    if(!preview?.canImport||!confirm||!file)return;
    setBusy(true);setError("");
    try{
      const count=await confirmChartImport(workspace.organizationId,file,sheet.trim()||null,preview.fileSha256);
      setDone(count);setPreview(null);setConfirm(false);await onImported();
    }catch(e){setError(String(e));}finally{setBusy(false);}
  }
  return <section className="panel form-panel" style={{display:"grid",gap:12}}>
    <p className="section-kicker">Migración / Catálogo de cuentas</p><h3>Importar catálogo desde Excel o CSV</h3>
    <p>Columnas requeridas: <strong>Codigo, Nombre, Tipo, Naturaleza, Contabilizable, Padre</strong>. La columna Padre puede quedar vacía. Solo se admite cuando la organización no contiene cuentas.</p>
    <div className="form-actions"><button type="button" className="secondary-button" onClick={()=>void pick()} disabled={busy}>Elegir archivo</button>
    <button type="button" className="primary-button" onClick={()=>void analyze()} disabled={!file||busy}>{busy?"Validando…":"Analizar catálogo"}</button></div>
    {file&&<p style={{overflowWrap:"anywhere"}}>{file}</p>}
    <label className="field"><span>Hoja de Excel (opcional)</span><input value={sheet} onChange={e=>{setSheet(e.target.value);setPreview(null);}}/></label>
    {error&&<div className="inline-alert inline-alert--error" role="alert">{error}</div>}
    {done!==null&&<div className="inline-alert inline-alert--success">Se crearon {done} cuentas.</div>}
    {preview&&<><strong>{preview.rows.length} cuentas válidas · {preview.issues.length} incidencias</strong>
      {preview.issues.length>0&&<ul>{preview.issues.slice(0,100).map((issue,i)=><li key={i}>{issue}</li>)}</ul>}
      {preview.rows.length>0&&<div className="table-scroll"><table className="data-table"><thead><tr><th>Código</th><th>Nombre</th><th>Tipo</th><th>Padre</th></tr></thead><tbody>
      {preview.rows.slice(0,100).map(x=><tr key={x.code}><td>{x.code}</td><td>{x.name}</td><td>{x.accountType}</td><td>{x.parentCode||"—"}</td></tr>)}
      </tbody></table></div>}
      {preview.canImport&&<><label className="check-field"><input type="checkbox" checked={confirm} onChange={e=>setConfirm(e.target.checked)}/><span>He verificado el catálogo y autorizo su creación.</span></label>
        <button type="button" className="primary-button" disabled={!confirm||busy} onClick={()=>void save()}>Importar catálogo completo</button></>}
    </>}
  </section>;
}
