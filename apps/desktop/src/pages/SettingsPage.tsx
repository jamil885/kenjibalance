import {FormEvent,useEffect,useState} from "react";
import {open,save} from "@tauri-apps/plugin-dialog";
import {check,type Update} from "@tauri-apps/plugin-updater";
import {relaunch} from "@tauri-apps/plugin-process";
import {useTheme} from "../app/theme";
import {createEncryptedBackup,deactivateCurrentPaidLicense,getAccessStatus,getLocalWorkspace,restoreEncryptedBackup,setLocalPassword,type AccessStatus,type LocalWorkspace} from "../services/backend";

export function SettingsPage(){
 const{theme,toggleTheme}=useTheme();const[ws,setWs]=useState<LocalWorkspace|null>(null);const[access,setAccess]=useState<AccessStatus|null>(null);const[password,setPassword]=useState("");const[backupPass,setBackupPass]=useState("");const[notice,setNotice]=useState<string|null>(null);const[error,setError]=useState<string|null>(null);const[availableUpdate,setAvailableUpdate]=useState<Update|null>(null);const[updaterBusy,setUpdaterBusy]=useState(false);const[updaterMessage,setUpdaterMessage]=useState<string|null>(null);
 useEffect(()=>{getLocalWorkspace().then(setWs).catch(e=>setError(String(e)));getAccessStatus().then(setAccess).catch(()=>setAccess(null))},[]);
 async function checkForUpdates(){
  setUpdaterBusy(true);setUpdaterMessage("Buscando actualizaciones...");
  setError(null);setAvailableUpdate(null);
  try{
   const update=await check();
   if(update){
    setAvailableUpdate(update);
    setUpdaterMessage(`Versión ${update.version} disponible.`);
   }else{
    setUpdaterMessage("KenjiBalance está actualizado.");
   }
  }catch(e){setError(`No se pudieron buscar actualizaciones: ${String(e)}`);setUpdaterMessage(null)}
  finally{setUpdaterBusy(false)}
 }
 async function installUpdate(){
  if(!availableUpdate)return;
  if(!window.confirm(`¿Descargar e instalar KenjiBalance ${availableUpdate.version}?`))return;
  setUpdaterBusy(true);setError(null);
  try{
   await availableUpdate.downloadAndInstall();
   setUpdaterMessage("Actualización instalada. KenjiBalance debe reiniciarse.");
   if(window.confirm("¿Reiniciar KenjiBalance ahora?"))await relaunch();
  }catch(e){setError(`No se pudo instalar la actualización: ${String(e)}`)}
  finally{setUpdaterBusy(false)}
 }
 async function passwordSubmit(e:FormEvent){e.preventDefault();if(!ws)return;try{await setLocalPassword(ws.userId,password);setPassword("");setNotice("Contraseña local actualizada con Argon2id.")}catch(e){setError(String(e))}}
 async function restore(){const path=await open({multiple:false,directory:false,title:"Seleccionar backup KenjiBalance"});if(!path||!backupPass)return;try{await restoreEncryptedBackup(String(path),backupPass);setNotice("Backup restaurado. Reinicia KenjiBalance para recargar todos los datos.")}catch(e){setError(String(e))}}
 async function deactivateLicense(){if(!window.confirm("¿Desactivar KenjiBalance en este dispositivo? El espacio quedará disponible para otro equipo."))return;try{await deactivateCurrentPaidLicense();setNotice("Dispositivo desactivado. Este slot ya está libre.");window.location.reload()}catch(e){setError(String(e))}}
 async function backup(){if(!ws)return;const path=await save({title:"Guardar backup cifrado",defaultPath:`kenjibalance-backup-${new Date().toISOString().slice(0,10)}.kenjibackup`});if(!path)return;try{const rec=await createEncryptedBackup(ws.organizationId,ws.userId,path,backupPass);setNotice(`Backup verificado · ${rec.sha256.slice(0,12)}…`);setBackupPass("")}catch(e){setError(String(e))}}
 return <div className="page-stack"><section className="page-heading"><div><p className="section-kicker">Preferencias y seguridad</p><h2>Configuración</h2><p>Apariencia, autenticación local y respaldo del espacio contable.</p></div></section>{error&&<div className="inline-alert inline-alert--error" role="alert">{error}</div>}{notice&&<div className="inline-alert inline-alert--success" role="status">{notice}</div>}<article className="panel settings-card"><div><h3>Actualizaciones</h3><p>Comprueba si existe una versión nueva de KenjiBalance.</p>{updaterMessage&&<p role="status">{updaterMessage}</p>}{availableUpdate?.body&&<p>{availableUpdate.body}</p>}</div><div className="settings-inline"><button className="secondary-button" type="button" disabled={updaterBusy} onClick={checkForUpdates}>Buscar actualizaciones</button>{availableUpdate&&<button className="primary-button" type="button" disabled={updaterBusy} onClick={installUpdate}>Descargar e instalar</button>}</div></article><article className="panel settings-card"><div><h3>Apariencia</h3><p>La preferencia se guarda localmente.</p></div><button className="secondary-button" type="button" onClick={toggleTheme}>Usar tema {theme==="light"?"oscuro":"claro"}</button></article><form className="panel settings-card" onSubmit={passwordSubmit}><div><h3>Autenticación local</h3><p>La contraseña se almacena únicamente como hash Argon2id.</p></div><div className="settings-inline"><input type="password" minLength={10} value={password} onChange={e=>setPassword(e.target.value)} placeholder="Nueva contraseña (10+ caracteres)" required/><button className="secondary-button">Guardar</button></div></form><article className="panel settings-card"><div><h3>Backup cifrado</h3><p>Archivo local cifrado con XChaCha20-Poly1305 y clave derivada con Argon2id.</p></div><div className="settings-inline"><input type="password" minLength={10} value={backupPass} onChange={e=>setBackupPass(e.target.value)} placeholder="Frase de paso (10+ caracteres)"/><button className="primary-button" disabled={!ws||backupPass.length<10} onClick={backup}>Crear backup</button><button className="secondary-button" disabled={backupPass.length<10} onClick={restore}>Restaurar</button></div></article>{access?.status==="LICENSE_ACTIVE"&&<article className="panel settings-card"><div><h3>Licencia de KenjiBalance</h3><p>Esta instalación está activada con una licencia perpetua. Puedes liberar este dispositivo para usar el slot en otro equipo.</p></div><button className="secondary-button" type="button" onClick={deactivateLicense}>Desactivar este dispositivo</button></article>}</div>
}
