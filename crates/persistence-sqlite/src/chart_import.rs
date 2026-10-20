use std::collections::{HashMap, HashSet};
use ledgeria_importing_application::ChartImportPreview;
use rusqlite::{params, OptionalExtension, TransactionBehavior};
use sha2::{Digest, Sha256};
use crate::SqliteAccountingRepository;

/// Catálogo importado únicamente en una organización SIN cuentas existentes.
/// Valida todos los padres y ciclos antes de ejecutar cualquier INSERT.
impl SqliteAccountingRepository {
    pub fn commit_chart_import(&self, organization_id: &str, preview: &ChartImportPreview) -> Result<usize,String> {
        if organization_id.trim().is_empty() || !preview.can_import || !preview.issues.is_empty() || preview.rows.is_empty(){
            return Err("Catálogo inválido o vacío".into());
        }
        let mut db=self.connection().map_err(|e|e.to_string())?;
        let tx=db.transaction_with_behavior(TransactionBehavior::Immediate).map_err(|e|e.to_string())?;
        let existing:i64=tx.query_row("SELECT COUNT(*) FROM accounts WHERE organization_id=?1",params![organization_id],|r|r.get(0)).map_err(|e|e.to_string())?;
        if existing>0 {return Err("Por seguridad, el catálogo debe importarse en una organización sin cuentas".into());}
        let mut rows=HashMap::new();
        for row in &preview.rows {
            if row.code.trim().is_empty() || row.code.len()>32 || row.name.trim().is_empty()
                || !["asset","liability","equity","income","cost","expense"].contains(&row.account_type.as_str())
                || !["debit","credit"].contains(&row.normal_balance.as_str())
                || rows.insert(row.code.clone(),row).is_some() {return Err("Catálogo contiene cuentas inválidas o duplicadas".into());}
        }
        for row in &preview.rows {
            let mut ancestors=HashSet::new();
            let mut current=Some(row.code.as_str());
            while let Some(code)=current {
                if !ancestors.insert(code.to_owned()){return Err(format!("Jerarquía circular en {}",row.code));}
                let candidate=rows.get(code).ok_or_else(||format!("Cuenta padre {code} inexistente"))?;
                if candidate.account_type!=row.account_type {return Err(format!("La cuenta padre de {} tiene otro tipo",row.code));}
                current=candidate.parent_code.as_deref();
            }
        }
        let mut ids=HashMap::new();
        for row in &preview.rows {
            ids.insert(row.code.clone(),format!("acc_imp_{:x}",Sha256::digest(format!("{organization_id}:{}",row.code).as_bytes())));
        }
        // Primero padres: orden topológico simple en memoria.
        let mut remaining:HashSet<String>=rows.keys().cloned().collect();
        let mut inserted=HashSet::new();
        while !remaining.is_empty(){
            let before=remaining.len();
            let available:Vec<String>=remaining.iter().filter(|code|{
                let parent=rows.get(code.as_str()).and_then(|r|r.parent_code.as_ref());
                parent.is_none_or(|p|inserted.contains(p))
            }).cloned().collect();
            for code in available {
                let row=rows.get(&code).ok_or("Cuenta no encontrada")?;
                let parent_id=row.parent_code.as_ref().and_then(|p|ids.get(p));
                tx.execute("INSERT INTO accounts(id,organization_id,code,name,parent_account_id,account_type,normal_balance,is_postable,is_active) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,1)",
                    params![ids.get(&code),organization_id,row.code,row.name,parent_id,row.account_type,row.normal_balance,i64::from(row.is_postable)])
                    .map_err(|e|e.to_string())?;
                inserted.insert(code.clone()); remaining.remove(&code);
            }
            if remaining.len()==before {return Err("No se pudo resolver la jerarquía de cuentas".into());}
        }
        tx.commit().map_err(|e|e.to_string())?;
        Ok(inserted.len())
    }
}
