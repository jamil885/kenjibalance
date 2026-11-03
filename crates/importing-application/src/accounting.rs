//! Vista previa no destructiva de asientos importados de archivos CSV/Excel.
//! No escribe en SQLite: la confirmacion y el commit transaccional son una etapa posterior.
use std::collections::{BTreeMap, HashSet};
use serde::{Deserialize, Serialize};
use sha2::Digest;
use super::{parse_table, ImportApplicationError};

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AccountingColumnMapping {
    pub entry: String,
    pub date: String,
    pub account: String,
    pub description: String,
    pub debit: String,
    pub credit: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AccountingImportIssue {
    pub row: usize,
    pub message: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AccountingImportLine {
    pub source_row: usize,
    pub account_code: String,
    pub description: String,
    pub debit_minor: i64,
    pub credit_minor: i64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AccountingImportEntry {
    pub source_id: String,
    pub date: String,
    pub description: String,
    pub lines: Vec<AccountingImportLine>,
    pub debit_minor: i64,
    pub credit_minor: i64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AccountingImportPreview {
    pub file_name: String,
    pub file_sha256: String,
    pub headers: Vec<String>,
    pub mapping: Option<AccountingColumnMapping>,
    pub entries: Vec<AccountingImportEntry>,
    pub issues: Vec<AccountingImportIssue>,
    pub can_import: bool,
}

fn key(s: &str) -> String {
    s.trim().to_lowercase().replace(&[' ', '_', '-'][..], "")
}

pub fn suggest_accounting_mapping(headers: &[String]) -> Option<AccountingColumnMapping> {
    fn find(headers: &[String], aliases: &[&str]) -> Option<String> {
        headers.iter().find(|h| aliases.iter().any(|a| key(h) == key(a))).cloned()
    }
    Some(AccountingColumnMapping {
        entry: find(headers, &["asiento", "id_asiento", "entry", "entry_id", "numero_asiento", "comprobante"])?,
        date: find(headers, &["fecha", "date", "fecha_contable"])?,
        account: find(headers, &["cuenta", "codigo_cuenta", "account", "account_code"])?,
        description: find(headers, &["descripcion", "concepto", "description", "detalle"])?,
        debit: find(headers, &["debito", "debe", "debit", "cargo"])?,
        credit: find(headers, &["credito", "haber", "credit", "abono"])?,
    })
}

/// Lee CSV/XLSX/XLS/XLSB/ODS usando el motor de importacion existente.
pub fn preview_accounting_file(
    path: &str,
    sheet: Option<&str>,
    mapping: Option<AccountingColumnMapping>,
) -> Result<AccountingImportPreview, ImportApplicationError> {
    let (table, _) = parse_table(std::path::Path::new(path), sheet)?;
    let mapping = mapping.or_else(|| suggest_accounting_mapping(&table.headers));
    let mut preview = AccountingImportPreview {
        file_sha256: format!("{:x}", sha2::Sha256::digest(std::fs::read(path)?)),
        file_name: std::path::Path::new(path).file_name()
            .and_then(|s| s.to_str()).unwrap_or("archivo").to_owned(),
        headers: table.headers.clone(),
        mapping: mapping.clone(),
        entries: Vec::new(),
        issues: Vec::new(),
        can_import: false,
    };
    let Some(mapping) = mapping else {
        preview.issues.push(AccountingImportIssue {row: 1, message: "No se reconocieron todas las columnas requeridas. Especifica su correspondencia.".into()});
        return Ok(preview);
    };
    let required = [&mapping.entry, &mapping.date, &mapping.account, &mapping.description, &mapping.debit, &mapping.credit];
    let mut indexes = Vec::new();
    let mut used = HashSet::new();
    for column in required {
        match table.headers.iter().position(|h| h == column) {
            Some(index) if used.insert(index) => indexes.push(index),
            _ => {
                preview.issues.push(AccountingImportIssue{row: 1, message: format!("Columna inexistente o repetida: {column}")});
                return Ok(preview);
            }
        }
    }
    let mut grouped: BTreeMap<String, Vec<(usize, Vec<String>)>> = BTreeMap::new();
    for (idx, row) in table.rows.iter().enumerate() {
        let number = idx + 2;
        if row.iter().all(|c| c.trim().is_empty()) { continue; }
        let id = row.get(indexes[0]).map_or("", String::as_str).trim();
        if id.is_empty() {
            preview.issues.push(AccountingImportIssue{row:number,message:"Número de asiento vacío".into()});
        } else {
            grouped.entry(id.to_owned()).or_default().push((number,row.clone()));
        }
    }
    for (id, rows) in grouped {
        let mut lines = Vec::new();
        let mut date: Option<String> = None;
        let mut description: Option<String> = None;
        let mut debit_sum = 0i64;
        let mut credit_sum = 0i64;
        let mut valid = true;
        for (row_no, row) in &rows {
            let cell = |i: usize| row.get(indexes[i]).map_or("", String::as_str).trim();
            let d = cell(1);
            let account = cell(2);
            let detail = cell(3);
            if !valid_iso_date(d) {
                preview.issues.push(AccountingImportIssue{row:*row_no,message:"Fecha inválida: usar AAAA-MM-DD".into()}); valid=false;
            }
            if let Some(prior) = &date { if prior != d {
                preview.issues.push(AccountingImportIssue{row:*row_no,message:"Fechas distintas dentro del mismo asiento".into()}); valid=false;
            }} else {date = Some(d.to_owned());}
            if description.is_none() {description = Some(detail.to_owned());}
            if account.is_empty() || account.len()>32 {
                preview.issues.push(AccountingImportIssue{row:*row_no,message:"Código de cuenta vacío o superior a 32 caracteres".into()}); valid=false;
            }
            let debit = parse_amount_minor(cell(4));
            let credit = parse_amount_minor(cell(5));
            if debit.is_none() || credit.is_none() {
                preview.issues.push(AccountingImportIssue{row:*row_no,message:"Importe inválido: usa decimal con máximo dos cifras y sin separador de miles".into()}); valid=false;
                continue;
            }
            let (debit,credit)=(debit.unwrap_or(0),credit.unwrap_or(0));
            if (debit==0 && credit==0) || (debit>0 && credit>0) {
                preview.issues.push(AccountingImportIssue{row:*row_no,message:"La línea debe contener débito o crédito, no ambos ni cero".into()}); valid=false;
            }
            match (debit_sum.checked_add(debit), credit_sum.checked_add(credit)) {
                (Some(ds),Some(cs))=>{debit_sum=ds;credit_sum=cs;},
                _=>{preview.issues.push(AccountingImportIssue{row:*row_no,message:"Desbordamiento del total del asiento".into()});valid=false;}
            }
            lines.push(AccountingImportLine{source_row:*row_no,account_code:account.to_owned(),description:detail.to_owned(),debit_minor:debit,credit_minor:credit});
        }
        if rows.len()<2 || debit_sum==0 || debit_sum!=credit_sum {
            preview.issues.push(AccountingImportIssue{row:rows[0].0,message:format!("Asiento {id} no cuadra: débito {debit_sum} / crédito {credit_sum}; requiere al menos dos líneas")});
            valid=false;
        }
        if valid {
            preview.entries.push(AccountingImportEntry{source_id:id,date:date.unwrap_or_default(),description:description.unwrap_or_default(),lines,debit_minor:debit_sum,credit_minor:credit_sum});
        }
    }
    preview.can_import = preview.issues.is_empty() && !preview.entries.is_empty();
    Ok(preview)
}

fn valid_iso_date(value: &str) -> bool {
    // Validación calendárica completa mediante chrono, ya usada por la aplicación contable.
    chrono::NaiveDate::parse_from_str(value, "%Y-%m-%d").is_ok()
}

fn parse_amount_minor(value: &str) -> Option<i64> {
    let value = value.trim();
    if value.is_empty() { return Some(0); }
    let value = value.replace(',', ".");
    if !value.bytes().all(|b| b.is_ascii_digit() || b==b'.') { return None; }
    let mut parts=value.split('.');
    let whole=parts.next()?;
    if whole.is_empty() { return None; }
    let decimal=parts.next().unwrap_or("");
    if parts.next().is_some() || decimal.len()>2 {return None;}
    let major=whole.parse::<i64>().ok()?;
    let minor=if decimal.is_empty(){0}else{format!("{decimal:0<2}").parse::<i64>().ok()?};
    major.checked_mul(100)?.checked_add(minor)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn previews_balanced_csv_without_writing() {
        let path = std::env::temp_dir().join(format!("kenjibalance-import-{}.csv", std::process::id()));
        let data = "Asiento,Fecha,Cuenta,Concepto,Debe,Haber\nA1,2026-01-01,1.1.01,Caja,100.00,0\nA1,2026-01-01,3.1.01,Capital,0,100.00\n";
        std::fs::write(&path, data).unwrap();
        let result = preview_accounting_file(path.to_str().unwrap(), None, None).unwrap();
        std::fs::remove_file(path).unwrap();
        assert!(result.can_import);
        assert!(result.issues.is_empty());
        assert_eq!(result.entries.len(), 1);
        assert_eq!(result.entries[0].debit_minor, 10000);
        assert_eq!(result.entries[0].lines.len(), 2);
    }
    #[test]
    fn rejects_unbalanced_csv() {
        let path = std::env::temp_dir().join(format!("kenjibalance-invalid-import-{}.csv", std::process::id()));
        let data = "Asiento,Fecha,Cuenta,Concepto,Debe,Haber\nA2,2026-01-01,1.1.01,Caja,100,0\nA2,2026-01-01,3.1.01,Capital,0,90\n";
        std::fs::write(&path, data).unwrap();
        let result = preview_accounting_file(path.to_str().unwrap(), None, None).unwrap();
        std::fs::remove_file(path).unwrap();
        assert!(!result.can_import);
        assert_eq!(result.entries.len(), 0);
        assert!(!result.issues.is_empty());
    }
    #[test]
    fn rejects_bad_amounts() {
        assert_eq!(parse_amount_minor("12.34"),Some(1234));
        assert_eq!(parse_amount_minor("12,3"),Some(1230));
        assert_eq!(parse_amount_minor("1,200.30"),None);
        assert_eq!(parse_amount_minor("-1"),None);
        assert_eq!(parse_amount_minor("12.345"),None);
    }
    #[test]
    fn detects_bad_calendar_dates() {
        assert!(!valid_iso_date("2026-02-30"));
        assert!(valid_iso_date("2026-10-19"));
    }
    #[test]
    fn suggests_spanish_mapping() {
        let headers=["Asiento","Fecha","Cuenta","Concepto","Debe","Haber"].map(str::to_string);
        assert!(suggest_accounting_mapping(&headers).is_some());
    }
}
