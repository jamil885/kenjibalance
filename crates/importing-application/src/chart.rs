//! Importación de catálogos de cuentas: vista previa no destructiva.
//! Encabezados: Codigo, Nombre, Tipo, Naturaleza, Contabilizable, Padre.
use std::collections::HashSet;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use super::{parse_table, ImportApplicationError};

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all="camelCase")]
pub struct ImportedChartRow {
    pub source_row: usize,
    pub code: String,
    pub name: String,
    pub account_type: String,
    pub normal_balance: String,
    pub is_postable: bool,
    pub parent_code: Option<String>,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all="camelCase")]
pub struct ChartImportPreview {
    pub file_sha256: String,
    pub file_name: String,
    pub rows: Vec<ImportedChartRow>,
    pub issues: Vec<String>,
    pub can_import: bool,
}
fn normalize(value: &str) -> String {
    value.trim().to_lowercase().replace(&[' ', '_', '-'][..], "")
}
fn type_value(raw: &str) -> Option<&'static str> {
    match normalize(raw).as_str() {
        "activo"|"activos"|"asset" => Some("asset"),
        "pasivo"|"pasivos"|"liability" => Some("liability"),
        "patrimonio"|"capital"|"equity" => Some("equity"),
        "ingreso"|"ingresos"|"income" => Some("income"),
        "costo"|"costos"|"cost" => Some("cost"),
        "gasto"|"gastos"|"expense" => Some("expense"),
        _ => None,
    }
}
fn balance_value(raw: &str) -> Option<&'static str> {
    match normalize(raw).as_str() {
        "debito"|"débito"|"debe"|"debit" => Some("debit"),
        "credito"|"crédito"|"haber"|"credit" => Some("credit"),
        _ => None,
    }
}
fn bool_value(raw: &str) -> Option<bool> {
    match normalize(raw).as_str() {
        "si"|"sí"|"yes"|"true"|"1" => Some(true),
        "no"|"false"|"0" => Some(false),
        _ => None,
    }
}
pub fn preview_chart_file(path: &str, sheet: Option<&str>) -> Result<ChartImportPreview, ImportApplicationError> {
    let bytes = std::fs::read(path)?;
    let (table, _) = parse_table(std::path::Path::new(path), sheet)?;
    let mut preview = ChartImportPreview {
        file_sha256: format!("{:x}", Sha256::digest(&bytes)),
        file_name: std::path::Path::new(path).file_name().and_then(|s|s.to_str()).unwrap_or("archivo").into(),
        rows: Vec::new(), issues: Vec::new(), can_import: false,
    };
    let names = ["codigo","nombre","tipo","naturaleza","contabilizable","padre"];
    let indexes: Option<Vec<usize>> = names.iter().map(|name|
        table.headers.iter().position(|h| normalize(h) == *name)
    ).collect();
    let Some(indexes) = indexes else {
        preview.issues.push("Faltan columnas: Codigo, Nombre, Tipo, Naturaleza, Contabilizable, Padre".into());
        return Ok(preview);
    };
    let mut seen = HashSet::new();
    for (index, raw) in table.rows.iter().enumerate() {
        if raw.iter().all(|v| v.trim().is_empty()) {continue;}
        let cell = |n: usize| raw.get(indexes[n]).map_or("",String::as_str).trim();
        let code=cell(0).to_owned();
        let name=cell(1).to_owned();
        let t=type_value(cell(2));
        let b=balance_value(cell(3));
        let postable=bool_value(cell(4));
        let parent=cell(5);
        let row=index+2;
        if code.is_empty() || code.len()>32 || name.is_empty() || t.is_none() || b.is_none() || postable.is_none() {
            preview.issues.push(format!("Fila {row}: código, nombre, tipo, naturaleza o indicador inválido"));
            continue;
        }
        if !seen.insert(code.clone()) {
            preview.issues.push(format!("Fila {row}: código de cuenta duplicado {code}"));
            continue;
        }
        preview.rows.push(ImportedChartRow{source_row:row,code,name,
            account_type:t.unwrap_or("").into(), normal_balance:b.unwrap_or("").into(),
            is_postable:postable.unwrap_or(false), parent_code:if parent.is_empty(){None}else{Some(parent.into())}});
    }
    for item in &preview.rows {
        if let Some(parent)=&item.parent_code {
            if parent == &item.code || !seen.contains(parent) {
                preview.issues.push(format!("Fila {}: cuenta padre {} no está en el archivo",item.source_row,parent));
            }
        }
    }
    preview.can_import=preview.issues.is_empty() && !preview.rows.is_empty();
    Ok(preview)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn previews_sample_chart_and_rejects_duplicate_codes() {
        let path=std::env::temp_dir().join(format!("kb-chart-{}.csv",std::process::id()));
        std::fs::write(&path,"Codigo,Nombre,Tipo,Naturaleza,Contabilizable,Padre\n1,ACTIVOS,Activo,Debito,No,\n1.1,Caja,Activo,Debito,Si,1\n").unwrap();
        let preview=preview_chart_file(path.to_str().unwrap(),None).unwrap();
        assert!(preview.can_import, "{:?}",preview.issues);
        assert_eq!(preview.rows.len(),2);
        std::fs::write(&path,"Codigo,Nombre,Tipo,Naturaleza,Contabilizable,Padre\n1,Caja,Activo,Debito,Si,\n1,Banco,Activo,Debito,Si,\n").unwrap();
        let duplicate=preview_chart_file(path.to_str().unwrap(),None).unwrap();
        std::fs::remove_file(path).unwrap();
        assert!(!duplicate.can_import);
        assert!(!duplicate.issues.is_empty());
    }
    #[test]
    fn normalizes_basic_chart_values() {
        assert_eq!(type_value("Activo"),Some("asset"));
        assert_eq!(balance_value("Débito"),Some("debit"));
        assert_eq!(bool_value("Sí"),Some(true));
    }
}
