use std::{
    fs,
    path::{Path, PathBuf},
};

use calamine::{Reader, open_workbook_auto};
use csv::ReaderBuilder;
use ledgeria_importing_domain::{
    AccountingImportFileInspection, AccountingImportMapping, AccountingImportSourceType,
    BankColumnMapping, ImportFileInspection, ImportFormat, NormalizedAccountingImportRow,
    NormalizedBankRow, ParsedTable, normalize_accounting_table, normalize_bank_table,
    suggest_accounting_mapping, suggest_bank_mapping,
};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use thiserror::Error;

#[derive(Debug, Error)]
pub enum ImportApplicationError {
    #[error("formato de archivo no soportado: {0}")]
    UnsupportedFormat(String),
    #[error("no se pudo leer el archivo: {0}")]
    Io(#[from] std::io::Error),
    #[error("CSV inválido: {0}")]
    Csv(#[from] csv::Error),
    #[error("libro de cálculo inválido: {0}")]
    Spreadsheet(String),
    #[error("el archivo no contiene encabezados")]
    MissingHeaders,
    #[error("la hoja solicitada no existe: {0}")]
    MissingSheet(String),
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct PreparedBankImport {
    pub file_name: String,
    pub source_file_hash: String,
    pub format: ImportFormat,
    pub sheet_name: Option<String>,
    pub rows: Vec<NormalizedBankRow>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct PreparedAccountingImport {
    pub file_name: String,
    pub source_file_hash: String,
    pub format: ImportFormat,
    pub sheet_name: Option<String>,
    pub source_type: AccountingImportSourceType,
    pub headers: Vec<String>,
    pub rows: Vec<NormalizedAccountingImportRow>,
}

#[derive(Default)]
pub struct ImportingService;
impl ImportingService {
    pub fn inspect(
        &self,
        path: &str,
        sheet_name: Option<&str>,
    ) -> Result<ImportFileInspection, ImportApplicationError> {
        let path = Path::new(path);
        let (table, sheets) = parse_table(path, sheet_name)?;
        let file_name = file_name(path);
        let suggested_mapping = suggest_bank_mapping(&table.headers);
        Ok(ImportFileInspection {
            file_name,
            format: table.format,
            available_sheets: sheets,
            sheet_name: table.sheet_name.clone(),
            headers: table.headers.clone(),
            sample_rows: table.rows.iter().take(8).cloned().collect(),
            suggested_mapping,
        })
    }
    pub fn suggest_accounting_mapping(
        &self,
        path: &str,
        sheet_name: Option<&str>,
        source_type: AccountingImportSourceType,
    ) -> Result<AccountingImportFileInspection, ImportApplicationError> {
        let path = Path::new(path);
        let (table, sheets) = parse_table(path, sheet_name)?;
        let mapping = suggest_accounting_mapping(&table.headers, source_type);
        Ok(AccountingImportFileInspection {
            file_name: file_name(path),
            format: table.format,
            available_sheets: sheets,
            sheet_name: table.sheet_name.clone(),
            headers: table.headers.clone(),
            sample_rows: table.rows.iter().take(8).cloned().collect(),
            suggested_mapping: mapping,
        })
    }
    pub fn prepare_accounting_import(
        &self,
        path: &str,
        sheet_name: Option<&str>,
        source_type: AccountingImportSourceType,
        mapping: &AccountingImportMapping,
    ) -> Result<PreparedAccountingImport, ImportApplicationError> {
        let path = Path::new(path);
        let bytes = fs::read(path)?;
        let source_file_hash = format!("{:x}", Sha256::digest(&bytes));
        let (table, _) = parse_table(path, sheet_name)?;
        let rows = normalize_accounting_table(&table, mapping, source_type);
        Ok(PreparedAccountingImport {
            file_name: file_name(path),
            source_file_hash,
            format: table.format,
            sheet_name: table.sheet_name.clone(),
            source_type,
            headers: table.headers,
            rows,
        })
    }
    pub fn prepare_bank_import(
        &self,
        path: &str,
        sheet_name: Option<&str>,
        mapping: &BankColumnMapping,
    ) -> Result<PreparedBankImport, ImportApplicationError> {
        let path = Path::new(path);
        let bytes = fs::read(path)?;
        let hash = format!("{:x}", Sha256::digest(&bytes));
        let (table, _) = parse_table(path, sheet_name)?;
        let rows = normalize_bank_table(&table, mapping);
        Ok(PreparedBankImport {
            file_name: file_name(path),
            source_file_hash: hash,
            format: table.format,
            sheet_name: table.sheet_name.clone(),
            rows,
        })
    }
}

fn parse_table(
    path: &Path,
    sheet_name: Option<&str>,
) -> Result<(ParsedTable, Vec<String>), ImportApplicationError> {
    let format = detect_format(path)?;
    match format {
        ImportFormat::Csv => parse_csv(path),
        _ => parse_spreadsheet(path, format, sheet_name),
    }
}
fn detect_format(path: &Path) -> Result<ImportFormat, ImportApplicationError> {
    let ext = path
        .extension()
        .and_then(|v| v.to_str())
        .unwrap_or("")
        .to_lowercase();
    match ext.as_str() {
        "csv" => Ok(ImportFormat::Csv),
        "xlsx" | "xlsm" => Ok(ImportFormat::Xlsx),
        "xls" => Ok(ImportFormat::Xls),
        "xlsb" => Ok(ImportFormat::Xlsb),
        "ods" => Ok(ImportFormat::Ods),
        _ => Err(ImportApplicationError::UnsupportedFormat(ext)),
    }
}
fn parse_csv(path: &Path) -> Result<(ParsedTable, Vec<String>), ImportApplicationError> {
    let bytes = fs::read(path)?;
    let delimiter = detect_delimiter(&bytes);
    let mut reader = ReaderBuilder::new()
        .delimiter(delimiter)
        .flexible(true)
        .from_reader(bytes.as_slice());
    let headers = reader
        .headers()?
        .iter()
        .map(|v| v.trim_start_matches('\u{feff}').trim().to_owned())
        .collect::<Vec<_>>();
    if headers.is_empty() {
        return Err(ImportApplicationError::MissingHeaders);
    }
    let mut rows = Vec::new();
    for record in reader.records() {
        let record = record?;
        rows.push(record.iter().map(|v| v.trim().to_owned()).collect())
    }
    Ok((
        ParsedTable {
            format: ImportFormat::Csv,
            sheet_name: None,
            headers,
            rows,
        },
        Vec::new(),
    ))
}
fn parse_spreadsheet(
    path: &Path,
    format: ImportFormat,
    sheet_name: Option<&str>,
) -> Result<(ParsedTable, Vec<String>), ImportApplicationError> {
    let mut workbook =
        open_workbook_auto(path).map_err(|e| ImportApplicationError::Spreadsheet(e.to_string()))?;
    let sheets = workbook.sheet_names();
    let selected = match sheet_name {
        Some(s) if sheets.iter().any(|v| v == s) => s.to_owned(),
        Some(s) => return Err(ImportApplicationError::MissingSheet(s.to_owned())),
        None => sheets
            .first()
            .cloned()
            .ok_or(ImportApplicationError::MissingHeaders)?,
    };
    let range = workbook
        .worksheet_range(&selected)
        .map_err(|e| ImportApplicationError::Spreadsheet(e.to_string()))?;
    let mut iter = range.rows();
    let headers = iter
        .next()
        .ok_or(ImportApplicationError::MissingHeaders)?
        .iter()
        .map(|c| c.to_string().trim().to_owned())
        .collect::<Vec<_>>();
    if headers.iter().all(|h| h.is_empty()) {
        return Err(ImportApplicationError::MissingHeaders);
    }
    let rows = iter
        .map(|row| {
            row.iter()
                .map(|c| c.to_string().trim().to_owned())
                .collect()
        })
        .collect();
    Ok((
        ParsedTable {
            format,
            sheet_name: Some(selected),
            headers,
            rows,
        },
        sheets,
    ))
}
fn detect_delimiter(bytes: &[u8]) -> u8 {
    let end = bytes
        .iter()
        .position(|b| *b == b'\n')
        .unwrap_or(bytes.len());
    let first = &bytes[..end];
    [
        (b',', first.iter().filter(|b| **b == b',').count()),
        (b';', first.iter().filter(|b| **b == b';').count()),
        (b'\t', first.iter().filter(|b| **b == b'\t').count()),
    ]
    .into_iter()
    .max_by_key(|(_, n)| *n)
    .map(|(d, _)| d)
    .unwrap_or(b',')
}
fn file_name(path: &Path) -> String {
    path.file_name()
        .and_then(|v| v.to_str())
        .map(str::to_owned)
        .unwrap_or_else(|| PathBuf::from(path).display().to_string())
}
