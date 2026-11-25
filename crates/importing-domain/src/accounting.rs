use std::collections::HashMap;

use ledgeria_accounting_domain::{AccountType, NormalBalance};

use crate::{DecimalSeparator, ImportRowStatus, ParsedTable, parse_money_minor_signed};

#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AccountingImportSourceType {
    GeneralJournal,
    GeneralLedger,
    TrialBalance,
    ChartOfAccounts,
}

impl AccountingImportSourceType {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::GeneralJournal => "general_journal",
            Self::GeneralLedger => "general_ledger",
            Self::TrialBalance => "trial_balance",
            Self::ChartOfAccounts => "chart_of_accounts",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ImportDateOrder {
    Dmy,
    Mdy,
    Ymd,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize, Default)]
#[serde(rename_all = "camelCase")]
pub struct AccountingImportMapping {
    pub entry_key: Option<String>,
    pub date: Option<String>,
    pub description: Option<String>,
    pub account_code: Option<String>,
    pub account_name: Option<String>,
    pub account_type: Option<String>,
    pub normal_balance: Option<String>,
    pub debit: Option<String>,
    pub credit: Option<String>,
    pub balance: Option<String>,
    pub decimal_separator: Option<DecimalSeparator>,
    pub date_order: Option<ImportDateOrder>,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AccountingImportFileInspection {
    pub file_name: String,
    pub format: crate::ImportFormat,
    pub available_sheets: Vec<String>,
    pub sheet_name: Option<String>,
    pub headers: Vec<String>,
    pub sample_rows: Vec<Vec<String>>,
    pub suggested_mapping: AccountingImportMapping,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct NormalizedAccountingImportRow {
    pub source_row_number: i64,
    pub raw_json: String,
    pub entry_key: Option<String>,
    pub date: Option<String>,
    pub description: Option<String>,
    pub account_code: Option<String>,
    pub account_name: Option<String>,
    pub account_type: Option<AccountType>,
    pub normal_balance: Option<NormalBalance>,
    pub debit_minor: Option<i64>,
    pub credit_minor: Option<i64>,
    pub balance_minor: Option<i64>,
    pub fingerprint: String,
    pub validation_status: ImportRowStatus,
    pub validation_message: Option<String>,
}

pub fn suggest_accounting_mapping(
    headers: &[String],
    source: AccountingImportSourceType,
) -> AccountingImportMapping {
    let mut mapping = AccountingImportMapping::default();
    for header in headers {
        let key = normalize_key(header);
        let target = match source {
            AccountingImportSourceType::ChartOfAccounts => {
                if mapping.account_code.is_none()
                    && has(&key, &["codigo", "code", "accountnumber", "numero"])
                {
                    Some(0)
                } else if mapping.account_name.is_none()
                    && has(
                        &key,
                        &["cuenta", "nombre", "name", "accountname", "descripcion"],
                    )
                {
                    Some(1)
                } else if mapping.account_type.is_none()
                    && has(&key, &["tipo", "accounttype", "clasificacion"])
                {
                    Some(2)
                } else if mapping.normal_balance.is_none()
                    && has(&key, &["naturaleza", "normalbalance", "saldo normal"])
                {
                    Some(3)
                } else {
                    None
                }
            }
            _ => {
                if mapping.entry_key.is_none()
                    && has(
                        &key,
                        &[
                            "asiento",
                            "entryid",
                            "entrynumber",
                            "numeroasiento",
                            "comprobante",
                        ],
                    )
                {
                    Some(4)
                } else if mapping.date.is_none() && has(&key, &["fecha", "date", "entrydate"]) {
                    Some(5)
                } else if mapping.description.is_none()
                    && has(&key, &["descripcion", "description", "concepto", "detalle"])
                {
                    Some(6)
                } else if mapping.account_code.is_none()
                    && has(&key, &["codigocuenta", "accountcode", "cuenta", "codigo"])
                {
                    Some(0)
                } else if mapping.account_name.is_none()
                    && has(&key, &["nombrecuenta", "accountname", "nombre"])
                {
                    Some(1)
                } else if mapping.debit.is_none() && has(&key, &["debito", "debit", "debe"]) {
                    Some(7)
                } else if mapping.credit.is_none() && has(&key, &["credito", "credit", "haber"]) {
                    Some(8)
                } else if mapping.balance.is_none() && has(&key, &["saldo", "balance"]) {
                    Some(9)
                } else {
                    None
                }
            }
        };
        match target {
            Some(0) => mapping.account_code = Some(header.clone()),
            Some(1) => mapping.account_name = Some(header.clone()),
            Some(2) => mapping.account_type = Some(header.clone()),
            Some(3) => mapping.normal_balance = Some(header.clone()),
            Some(4) => mapping.entry_key = Some(header.clone()),
            Some(5) => mapping.date = Some(header.clone()),
            Some(6) => mapping.description = Some(header.clone()),
            Some(7) => mapping.debit = Some(header.clone()),
            Some(8) => mapping.credit = Some(header.clone()),
            Some(9) => mapping.balance = Some(header.clone()),
            _ => {}
        }
    }
    mapping
}

pub fn normalize_accounting_table(
    table: &ParsedTable,
    mapping: &AccountingImportMapping,
    source: AccountingImportSourceType,
) -> Vec<NormalizedAccountingImportRow> {
    let indexes: HashMap<&str, usize> = table
        .headers
        .iter()
        .enumerate()
        .map(|(i, h)| (h.as_str(), i))
        .collect();
    table.rows.iter().enumerate().map(|(i, row)| {
        let get = |column: &Option<String>| -> Option<String> {
            column.as_ref().and_then(|h| indexes.get(h.as_str())).and_then(|idx| row.get(*idx))
                .map(|v| v.trim().to_owned()).filter(|v| !v.is_empty())
        };
        let entry_key = get(&mapping.entry_key);
        let date_raw = get(&mapping.date);
        let date = date_raw.as_deref().and_then(|v| normalize_date(v, mapping.date_order.unwrap_or(ImportDateOrder::Dmy)));
        let description = get(&mapping.description);
        let account_code = get(&mapping.account_code).map(|v| v.trim().to_uppercase());
        let account_name = get(&mapping.account_name);
        let account_type = get(&mapping.account_type).and_then(|v| parse_account_type(&v));
        let normal_balance = get(&mapping.normal_balance).and_then(|v| parse_normal_balance(&v));
        let separator = mapping.decimal_separator.unwrap_or(DecimalSeparator::Dot);
        let debit = get(&mapping.debit).and_then(|v| parse_money_minor_signed(&v, separator).ok()).filter(|v| *v >= 0);
        let credit = get(&mapping.credit).and_then(|v| parse_money_minor_signed(&v, separator).ok()).filter(|v| *v >= 0);
        let balance = get(&mapping.balance).and_then(|v| parse_money_minor_signed(&v, separator).ok());
        let mut errors = Vec::new();
        match source {
            AccountingImportSourceType::ChartOfAccounts => {
                if account_code.as_deref().unwrap_or("").is_empty() { errors.push("código de cuenta ausente"); }
                if account_name.as_deref().unwrap_or("").is_empty() { errors.push("nombre de cuenta ausente"); }
                if account_type.is_none() { errors.push("tipo de cuenta ausente o no reconocido"); }
                if normal_balance.is_none() { errors.push("naturaleza contable ausente o no reconocida"); }
            }
            AccountingImportSourceType::GeneralJournal | AccountingImportSourceType::GeneralLedger => {
                if date.is_none() { errors.push("fecha inválida o no mapeada"); }
                if account_code.as_deref().unwrap_or("").is_empty() { errors.push("código de cuenta ausente"); }
                if debit.is_none() || credit.is_none() { errors.push("débito/crédito inválido o no mapeado"); }
                if debit.unwrap_or(0) > 0 && credit.unwrap_or(0) > 0 { errors.push("una línea no puede tener débito y crédito simultáneamente"); }
                if source == AccountingImportSourceType::GeneralJournal && entry_key.as_deref().unwrap_or("").is_empty() {
                    errors.push("falta identificador para agrupar las líneas del asiento");
                }
                if source == AccountingImportSourceType::GeneralLedger && entry_key.as_deref().unwrap_or("").is_empty() {
                    errors.push("el libro mayor requiere identificador de asiento para reconstruir movimientos");
                }
            }
            AccountingImportSourceType::TrialBalance => {
                if account_code.as_deref().unwrap_or("").is_empty() { errors.push("código de cuenta ausente"); }
                if balance.is_none() && (debit.is_none() || credit.is_none()) { errors.push("se requiere saldo o columnas débito/crédito"); }
            }
        }
        let raw_json = serde_json::to_string(row).unwrap_or_else(|_| "[]".to_owned());
        let fingerprint = format!("{}|{}|{}|{}|{}|{}|{}|{}", entry_key.as_deref().unwrap_or(""), date.as_deref().unwrap_or(""), account_code.as_deref().unwrap_or(""), debit.unwrap_or(0), credit.unwrap_or(0), balance.unwrap_or(0), description.as_deref().unwrap_or("").to_lowercase(), account_name.as_deref().unwrap_or("").to_lowercase());
        NormalizedAccountingImportRow {
            source_row_number: i as i64 + 2, raw_json, entry_key, date, description, account_code,
            account_name, account_type, normal_balance, debit_minor: debit, credit_minor: credit,
            balance_minor: balance, fingerprint,
            validation_status: if errors.is_empty() { ImportRowStatus::Valid } else { ImportRowStatus::Invalid },
            validation_message: if errors.is_empty() { None } else { Some(errors.join("; ")) },
        }
    }).collect()
}

fn normalize_date(value: &str, order: ImportDateOrder) -> Option<String> {
    let parts = value.trim().split(['/', '-', '.']).collect::<Vec<_>>();
    if parts.len() != 3 || parts.iter().any(|part| part.is_empty()) {
        return None;
    }

    let (first, second, third) = (parts[0], parts[1], parts[2]);
    let (year, month, day) = if first.len() == 4 {
        // ISO/YMD dates are unambiguous and must not be reinterpreted by the
        // user-selected display order.
        (
            first.parse::<u32>().ok()?,
            second.parse::<u32>().ok()?,
            third.parse::<u32>().ok()?,
        )
    } else {
        if third.len() != 4 {
            return None;
        }
        let a = first.parse::<u32>().ok()?;
        let b = second.parse::<u32>().ok()?;
        let c = third.parse::<u32>().ok()?;
        match order {
            ImportDateOrder::Dmy => (c, b, a),
            ImportDateOrder::Mdy => (c, a, b),
            ImportDateOrder::Ymd => return None,
        }
    };

    let candidate = format!("{year:04}-{month:02}-{day:02}");
    ledgeria_accounting_domain::AccountingDate::parse(candidate.clone())
        .ok()
        .map(|_| candidate)
}

fn parse_account_type(value: &str) -> Option<AccountType> {
    match normalize_key(value).as_str() {
        "asset" | "activo" | "activos" => Some(AccountType::Asset),
        "liability" | "pasivo" | "pasivos" => Some(AccountType::Liability),
        "equity" | "patrimonio" | "capital" => Some(AccountType::Equity),
        "income" | "ingreso" | "ingresos" => Some(AccountType::Income),
        "cost" | "costo" | "costos" => Some(AccountType::Cost),
        "expense" | "gasto" | "gastos" => Some(AccountType::Expense),
        _ => None,
    }
}

fn parse_normal_balance(value: &str) -> Option<NormalBalance> {
    match normalize_key(value).as_str() {
        "debit" | "debito" | "debe" => Some(NormalBalance::Debit),
        "credit" | "credito" | "haber" => Some(NormalBalance::Credit),
        _ => None,
    }
}

fn normalize_key(value: &str) -> String {
    value
        .to_lowercase()
        .chars()
        .filter_map(|character| match character {
            'á' | 'à' | 'ä' => Some('a'),
            'é' | 'è' | 'ë' => Some('e'),
            'í' | 'ì' | 'ï' => Some('i'),
            'ó' | 'ò' | 'ö' => Some('o'),
            'ú' | 'ù' | 'ü' => Some('u'),
            'ñ' => Some('n'),
            character if character.is_alphanumeric() => Some(character),
            _ => None,
        })
        .collect()
}

fn has(value: &str, candidates: &[&str]) -> bool {
    candidates
        .iter()
        .any(|candidate| value.contains(&normalize_key(candidate)))
}

#[cfg(test)]
mod tests {
    use super::{
        AccountingImportMapping, AccountingImportSourceType, normalize_accounting_table,
        suggest_accounting_mapping,
    };
    use crate::{ImportFormat, ParsedTable};

    #[test]
    fn trial_balance_fingerprint_includes_the_balance_amount() {
        let mapping = AccountingImportMapping {
            account_code: Some("Cuenta".to_owned()),
            balance: Some("Saldo".to_owned()),
            ..AccountingImportMapping::default()
        };
        let first = ParsedTable {
            format: ImportFormat::Csv,
            sheet_name: None,
            headers: vec!["Cuenta".to_owned(), "Saldo".to_owned()],
            rows: vec![vec!["1000".to_owned(), "125.00".to_owned()]],
        };
        let second = ParsedTable {
            rows: vec![vec!["1000".to_owned(), "250.00".to_owned()]],
            ..first.clone()
        };

        let first_row =
            normalize_accounting_table(&first, &mapping, AccountingImportSourceType::TrialBalance);
        let second_row =
            normalize_accounting_table(&second, &mapping, AccountingImportSourceType::TrialBalance);

        assert_ne!(first_row[0].fingerprint, second_row[0].fingerprint);
    }

    #[test]
    fn recognizes_accented_spanish_accounting_headers() {
        let headers = vec![
            "N.º de asiento".to_owned(),
            "Fecha".to_owned(),
            "Código de cuenta".to_owned(),
            "Descripción".to_owned(),
            "Débito".to_owned(),
            "Crédito".to_owned(),
        ];

        let mapping =
            suggest_accounting_mapping(&headers, AccountingImportSourceType::GeneralJournal);

        assert_eq!(mapping.entry_key.as_deref(), Some("N.º de asiento"));
        assert_eq!(mapping.date.as_deref(), Some("Fecha"));
        assert_eq!(mapping.account_code.as_deref(), Some("Código de cuenta"));
        assert_eq!(mapping.description.as_deref(), Some("Descripción"));
        assert_eq!(mapping.debit.as_deref(), Some("Débito"));
        assert_eq!(mapping.credit.as_deref(), Some("Crédito"));
    }

    #[test]
    fn maps_chart_of_accounts_columns_independently() {
        let headers = vec![
            "Código".to_owned(),
            "Nombre de cuenta".to_owned(),
            "Tipo".to_owned(),
            "Naturaleza".to_owned(),
        ];

        let mapping =
            suggest_accounting_mapping(&headers, AccountingImportSourceType::ChartOfAccounts);

        assert_eq!(mapping.account_code.as_deref(), Some("Código"));
        assert_eq!(mapping.account_name.as_deref(), Some("Nombre de cuenta"));
        assert_eq!(mapping.account_type.as_deref(), Some("Tipo"));
        assert_eq!(mapping.normal_balance.as_deref(), Some("Naturaleza"));
    }
}

#[cfg(test)]
mod date_order_tests {
    use super::{ImportDateOrder, normalize_date};

    #[test]
    fn mdy_dates_with_hyphens_respect_selected_order() {
        assert_eq!(
            normalize_date("03-04-2026", ImportDateOrder::Mdy).as_deref(),
            Some("2026-03-04")
        );
    }

    #[test]
    fn dmy_dates_with_hyphens_respect_selected_order() {
        assert_eq!(
            normalize_date("03-04-2026", ImportDateOrder::Dmy).as_deref(),
            Some("2026-04-03")
        );
    }

    #[test]
    fn iso_dates_are_not_reinterpreted_by_mdy_setting() {
        assert_eq!(
            normalize_date("2026-03-04", ImportDateOrder::Mdy).as_deref(),
            Some("2026-03-04")
        );
    }

    #[test]
    fn invalid_calendar_dates_are_rejected() {
        assert_eq!(normalize_date("31-02-2026", ImportDateOrder::Dmy), None);
    }
}
