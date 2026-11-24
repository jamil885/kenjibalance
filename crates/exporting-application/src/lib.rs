use ledgeria_exporting_domain::{ExportFormat, ExportResult};
use ledgeria_reporting_domain::{FinancialReportBundle, StatementRow};
use rust_xlsxwriter::Workbook;
use std::{fs, path::Path};
use thiserror::Error;

#[derive(Debug, Error)]
pub enum ExportError {
    #[error("io: {0}")]
    Io(#[from] std::io::Error),
    #[error("json: {0}")]
    Json(#[from] serde_json::Error),
    #[error("csv: {0}")]
    Csv(#[from] csv::Error),
    #[error("xlsx: {0}")]
    Xlsx(#[from] rust_xlsxwriter::XlsxError),
    #[error("ruta de exportación vacía")]
    EmptyPath,
}

pub struct ExportService;
impl ExportService {
    pub fn export_bundle(
        bundle: &FinancialReportBundle,
        format: ExportFormat,
        path: &str,
    ) -> Result<ExportResult, ExportError> {
        if path.trim().is_empty() {
            return Err(ExportError::EmptyPath);
        }
        let bytes = match format {
            ExportFormat::Json => serde_json::to_vec_pretty(bundle)?,
            ExportFormat::Csv => csv_bytes(bundle)?,
            ExportFormat::Xlsx => xlsx_bytes(bundle)?,
            ExportFormat::Pdf => pdf_bytes(bundle),
        };
        fs::write(Path::new(path), &bytes)?;
        Ok(ExportResult {
            path: path.to_owned(),
            format,
            bytes_written: bytes.len() as u64,
        })
    }
}
fn csv_bytes(b: &FinancialReportBundle) -> Result<Vec<u8>, ExportError> {
    let mut w = csv::Writer::from_writer(vec![]);
    w.write_record([
        "statement",
        "section",
        "account_code",
        "account_name",
        "amount_minor",
    ])?;
    for (s, section, rows) in [
        ("financial_position", "assets", &b.financial_position.assets),
        (
            "financial_position",
            "liabilities",
            &b.financial_position.liabilities,
        ),
        ("financial_position", "equity", &b.financial_position.equity),
        ("income_statement", "income", &b.income_statement.income),
        ("income_statement", "costs", &b.income_statement.costs),
        ("income_statement", "expenses", &b.income_statement.expenses),
    ] {
        for r in rows {
            w.write_record([
                s,
                section,
                &r.account_code,
                &r.account_name,
                &r.amount_minor.to_string(),
            ])?;
        }
    }
    Ok(w.into_inner().map_err(|e| e.into_error())?)
}
fn write_rows(
    ws: &mut rust_xlsxwriter::Worksheet,
    start: u32,
    title: &str,
    rows: &[StatementRow],
) -> Result<u32, rust_xlsxwriter::XlsxError> {
    let mut row = start;
    ws.write_string(row, 0, title)?;
    row += 1;
    ws.write_string(row, 0, "Código")?;
    ws.write_string(row, 1, "Cuenta")?;
    ws.write_string(row, 2, "Importe (minor units)")?;
    row += 1;
    for r in rows {
        ws.write_string(row, 0, &r.account_code)?;
        ws.write_string(row, 1, &r.account_name)?;
        ws.write_number(row, 2, r.amount_minor as f64)?;
        row += 1;
    }
    Ok(row + 1)
}
fn xlsx_bytes(b: &FinancialReportBundle) -> Result<Vec<u8>, ExportError> {
    let mut wb = Workbook::new();
    {
        let ws = wb.add_worksheet();
        ws.set_name("Resumen")?;
        ws.write_string(0, 0, "Ledgeria - Resumen financiero")?;
        ws.write_string(2, 0, "Activos")?;
        ws.write_number(2, 1, b.financial_position.total_assets_minor as f64)?;
        ws.write_string(3, 0, "Pasivos")?;
        ws.write_number(3, 1, b.financial_position.total_liabilities_minor as f64)?;
        ws.write_string(4, 0, "Patrimonio")?;
        ws.write_number(4, 1, b.financial_position.total_equity_minor as f64)?;
        ws.write_string(5, 0, "Resultado")?;
        ws.write_number(5, 1, b.income_statement.result_minor as f64)?;
        ws.write_string(6, 0, "Flujo neto")?;
        ws.write_number(6, 1, b.cash_flow.net_change_minor as f64)?;
    }
    {
        let ws = wb.add_worksheet();
        ws.set_name("Resultados")?;
        let r = write_rows(ws, 0, "Ingresos", &b.income_statement.income)?;
        let r = write_rows(ws, r, "Costos", &b.income_statement.costs)?;
        let _ = write_rows(ws, r, "Gastos", &b.income_statement.expenses)?;
    }
    {
        let ws = wb.add_worksheet();
        ws.set_name("Balance")?;
        let r = write_rows(ws, 0, "Activos", &b.financial_position.assets)?;
        let r = write_rows(ws, r, "Pasivos", &b.financial_position.liabilities)?;
        let _ = write_rows(ws, r, "Patrimonio", &b.financial_position.equity)?;
    }
    Ok(wb.save_to_buffer()?)
}
fn pdf_bytes(b: &FinancialReportBundle) -> Vec<u8> {
    let lines = vec![
        "LEDGERIA - REPORTE FINANCIERO".to_owned(),
        format!(
            "Período: {} a {}",
            b.financial_position.from_date, b.financial_position.to_date
        ),
        format!("Activos: {}", b.financial_position.total_assets_minor),
        format!("Pasivos: {}", b.financial_position.total_liabilities_minor),
        format!("Patrimonio: {}", b.financial_position.total_equity_minor),
        format!("Resultado: {}", b.income_statement.result_minor),
        format!("Flujo neto: {}", b.cash_flow.net_change_minor),
        "Valores expresados en unidades monetarias menores.".to_owned(),
    ];
    minimal_pdf(&lines)
}
fn pdf_escape(v: &str) -> String {
    v.replace('\\', "\\\\")
        .replace('(', "\\(")
        .replace(')', "\\)")
}
fn minimal_pdf(lines: &[String]) -> Vec<u8> {
    let mut content = String::from("BT /F1 11 Tf 50 790 Td 14 TL ");
    for (l_i, l) in lines.iter().enumerate() {
        if l_i > 0 {
            content.push_str("T* ");
        }
        content.push_str(&format!("({}) Tj ", pdf_escape(l)));
    }
    content.push_str("ET");
    let objs=["<< /Type /Catalog /Pages 2 0 R >>".to_owned(),"<< /Type /Pages /Kids [3 0 R] /Count 1 >>".to_owned(),"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>".to_owned(),format!("<< /Length {} >>\nstream\n{}\nendstream",content.len(),content),"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>".to_owned()];
    let mut out = b"%PDF-1.4\n".to_vec();
    let mut offsets = vec![0usize];
    for (i, o) in objs.iter().enumerate() {
        offsets.push(out.len());
        out.extend_from_slice(format!("{} 0 obj\n{}\nendobj\n", i + 1, o).as_bytes());
    }
    let xref = out.len();
    out.extend_from_slice(format!("xref\n0 {}\n0000000000 65535 f \n", objs.len() + 1).as_bytes());
    for off in offsets.iter().skip(1) {
        out.extend_from_slice(format!("{:010} 00000 n \n", off).as_bytes());
    }
    out.extend_from_slice(
        format!(
            "trailer << /Size {} /Root 1 0 R >>\nstartxref\n{}\n%%EOF",
            objs.len() + 1,
            xref
        )
        .as_bytes(),
    );
    out
}
