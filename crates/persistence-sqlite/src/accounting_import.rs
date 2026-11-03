use std::collections::HashMap;
use ledgeria_importing_application::AccountingImportPreview;
use ledgeria_accounting_domain::{Account, AccountType, AccountingDate, AccountingPeriod, EntryKind, EntryStatus, JournalEntry, JournalEntryLine, NormalBalance, PeriodStatus};
use rusqlite::{params, OptionalExtension, TransactionBehavior};
use sha2::{Digest, Sha256};
use crate::SqliteAccountingRepository;
use crate::accounting::{insert_entry_draft, insert_lines, take_next_entry_number};

/// Confirma todos los asientos válidos bajo una única transacción SQLite IMMEDIATE.
/// El identificador se deriva de organización, hash del archivo e ID del asiento:
/// repetir la misma importación se rechaza incluso si ya se había contabilizado.
impl SqliteAccountingRepository {
    pub fn commit_accounting_import(
        &self,
        organization_id: &str,
        created_by: &str,
        preview: &AccountingImportPreview,
    ) -> Result<usize, String> {
        self.commit_import_kind(organization_id, created_by, preview, false)
    }

    pub fn commit_opening_import(&self, organization_id: &str, created_by: &str, preview: &AccountingImportPreview) -> Result<usize,String> {
        self.commit_import_kind(organization_id, created_by, preview, true)
    }

    fn commit_import_kind(&self, organization_id: &str, created_by: &str, preview: &AccountingImportPreview, opening: bool) -> Result<usize,String> {
        if organization_id.trim().is_empty() || created_by.trim().is_empty() {
            return Err("Organización y usuario obligatorios".into());
        }
        if !preview.can_import || !preview.issues.is_empty() || preview.entries.is_empty() {
            return Err("El archivo tiene incidencias o no contiene asientos válidos".into());
        }
        if preview.file_sha256.len() != 64 || !preview.file_sha256.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err("Huella de archivo inválida".into());
        }
        let mut connection = self.connection().map_err(|e| e.to_string())?;
        let tx = connection.transaction_with_behavior(TransactionBehavior::Immediate).map_err(|e| e.to_string())?;
        let currency: String = tx.query_row(
            "SELECT base_currency FROM organizations WHERE id=?1",
            params![organization_id], |r| r.get(0),
        ).map_err(|e| e.to_string())?;
        if opening {
            let count:i64=tx.query_row("SELECT COUNT(*) FROM journal_entries WHERE organization_id=?1",params![organization_id],|r|r.get(0)).map_err(|e|e.to_string())?;
            if count!=0 {return Err("Los saldos iniciales solo se importan antes de registrar asientos en la organización".into());}
            if preview.entries.len()!=1 {return Err("La apertura debe contener un único asiento contable cuadrado".into());}
        }
        let mut account_map: HashMap<String, Account> = HashMap::new();
        {
            let mut stmt = tx.prepare("SELECT id, code, account_type, normal_balance, is_postable, is_active FROM accounts WHERE organization_id=?1").map_err(|e|e.to_string())?;
            let items = stmt.query_map(params![organization_id], |r| Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?,r.get::<_,String>(3)?,r.get::<_,i64>(4)?,r.get::<_,i64>(5)?))).map_err(|e|e.to_string())?;
            for row in items {
                let (id, code, kind, balance, postable, active) = row.map_err(|e|e.to_string())?;
                let account_type = match kind.as_str() {"asset"=>AccountType::Asset,"liability"=>AccountType::Liability,"equity"=>AccountType::Equity,"income"=>AccountType::Income,"cost"=>AccountType::Cost,"expense"=>AccountType::Expense,_=>return Err("Tipo contable no reconocido".into())};
                let normal_balance = match balance.as_str() {"debit"=>NormalBalance::Debit,"credit"=>NormalBalance::Credit,_=>return Err("Naturaleza contable no reconocida".into())};
                account_map.insert(code.clone(), Account {id, organization_id:organization_id.into(),code,name:"Cuenta importada".into(),parent_account_id:None,account_type,normal_balance,is_postable:postable!=0,is_active:active!=0});
            }
        }
        let mut entries = Vec::with_capacity(preview.entries.len());
        let mut seen = std::collections::HashSet::new();
        for item in &preview.entries {
            if item.source_id.trim().is_empty() || !seen.insert(item.source_id.clone()) {
                return Err("Número de asiento vacío o repetido".into());
            }
            let raw = format!("{}:{}:{}:{}", organization_id,preview.file_sha256,item.source_id,if opening {"opening"} else {"ordinary"});
            let id = format!("je_imp_{:x}",Sha256::digest(raw.as_bytes()));
            let exists: Option<i64> = tx.query_row("SELECT 1 FROM journal_entries WHERE organization_id=?1 AND id=?2",params![organization_id,id],|r|r.get(0)).optional().map_err(|e|e.to_string())?;
            if exists.is_some(){return Err(format!("El asiento {} de este archivo ya fue importado",item.source_id));}
            let raw_period: (String,String,String,String,String,String) = tx.query_row(
                "SELECT id,organization_id,name,starts_on,ends_on,status FROM accounting_periods WHERE organization_id=?1 AND starts_on <= ?2 AND ends_on >= ?2 LIMIT 1",
                params![organization_id,item.date],
                |r|Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?,r.get(5)?))
            ).map_err(|_|format!("Sin período contable para el asiento {}",item.source_id))?;
            if raw_period.5 != "open" {return Err(format!("El período del asiento {} no está abierto",item.source_id));}
            let period = AccountingPeriod{id:raw_period.0.clone(),organization_id:raw_period.1,name:raw_period.2,starts_on:AccountingDate::parse(raw_period.3).map_err(|e|e.to_string())?,ends_on:AccountingDate::parse(raw_period.4).map_err(|e|e.to_string())?,status:PeriodStatus::Open};
            let mut lines = Vec::with_capacity(item.lines.len());
            let mut used_accounts = Vec::new();
            for (position,line) in item.lines.iter().enumerate() {
                let account=account_map.get(&line.account_code).ok_or_else(||format!("Cuenta {} no existe (fila {})",line.account_code,line.source_row))?;
                used_accounts.push(account.clone());
                lines.push(JournalEntryLine{
                    id:format!("jel_imp_{:x}",Sha256::digest(format!("{id}:{position}").as_bytes())),
                    account_id:account.id.clone(),
                    description:if line.description.trim().is_empty(){None}else{Some(line.description.clone())},
                    debit_minor:line.debit_minor,credit_minor:line.credit_minor,currency_code:currency.clone(),
                });
            }
            let entry=JournalEntry{
                id, organization_id:organization_id.into(),period_id:period.id.clone(),entry_number:None,
                date:AccountingDate::parse(item.date.clone()).map_err(|e|e.to_string())?,
                description:if item.description.trim().is_empty(){format!("Asiento importado {}",item.source_id)}else{item.description.clone()},
                kind:if opening {EntryKind::Opening} else {EntryKind::Ordinary},status:EntryStatus::Draft,base_currency:currency.clone(),
                reversal_of_entry_id:None,created_by:created_by.into(),lines,
            };
            entry.validate_for_posting(&period,&used_accounts).map_err(|e|format!("Asiento {}: {e}",item.source_id))?;
            entries.push(entry);
        }
        // No se ha escrito ningún asiento antes de validar TODOS los registros.
        for entry in &entries {
            insert_entry_draft(&tx,entry).map_err(|e|e.to_string())?;
            insert_lines(&tx,entry).map_err(|e|e.to_string())?;
            let number=take_next_entry_number(&tx,organization_id).map_err(|e|e.to_string())?;
            let updated=tx.execute("UPDATE journal_entries SET entry_number=?1,status='posted',posted_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE organization_id=?2 AND id=?3 AND status='draft'",params![number,organization_id,entry.id]).map_err(|e|e.to_string())?;
            if updated!=1{return Err("No pudo contabilizarse uno de los asientos".into());}
        }
        tx.commit().map_err(|e|e.to_string())?;
        Ok(entries.len())
    }
}
