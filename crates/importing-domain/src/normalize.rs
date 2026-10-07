use std::collections::HashMap;

use ledgeria_accounting_domain::AccountingDate;
use ledgeria_banking_domain::BankDirection;

use crate::{
    BankColumnMapping, DecimalSeparator, ImportRowStatus, NormalizedBankRow, ParsedTable,
};

pub fn suggest_bank_mapping(headers: &[String]) -> BankColumnMapping {
    let mut mapping = BankColumnMapping::default();

    for header in headers {
        let key = normalize_header(header);

        if mapping.date.is_none()
            && matches_any(
                &key,
                &["fecha", "date", "transactiondate", "fechatransaccion"],
            )
        {
            mapping.date = Some(header.clone());
            continue;
        }

        if mapping.description.is_none()
            && matches_any(
                &key,
                &["descripcion", "description", "detalle", "concepto", "memo"],
            )
        {
            mapping.description = Some(header.clone());
            continue;
        }

        if mapping.debit.is_none()
            && matches_any(&key, &["debito", "debit", "retiro", "withdrawal", "cargo"])
        {
            mapping.debit = Some(header.clone());
            continue;
        }

        if mapping.credit.is_none()
            && matches_any(
                &key,
                &["credito", "credit", "deposito", "deposit", "abono"],
            )
        {
            mapping.credit = Some(header.clone());
            continue;
        }

        if mapping.amount.is_none()
            && matches_any(&key, &["monto", "amount", "importe", "valor"])
        {
            mapping.amount = Some(header.clone());
            continue;
        }

        if mapping.balance.is_none() && matches_any(&key, &["saldo", "balance"]) {
            mapping.balance = Some(header.clone());
            continue;
        }

        if mapping.reference.is_none()
            && matches_any(
                &key,
                &["referencia", "reference", "ref", "documento", "idtransaccion"],
            )
        {
            mapping.reference = Some(header.clone());
        }
    }

    mapping
}

pub fn normalize_bank_table(
    table: &ParsedTable,
    mapping: &BankColumnMapping,
) -> Vec<NormalizedBankRow> {
    let header_index: HashMap<&str, usize> = table
        .headers
        .iter()
        .enumerate()
        .map(|(index, header)| (header.as_str(), index))
        .collect();

    table
        .rows
        .iter()
        .enumerate()
        .map(|(row_index, row)| {
            normalize_row(row_index as i64 + 2, row, &header_index, mapping)
        })
        .collect()
}

fn normalize_row(
    source_row_number: i64,
    row: &[String],
    index: &HashMap<&str, usize>,
    mapping: &BankColumnMapping,
) -> NormalizedBankRow {
    let raw_json = serde_json_like(row);
    let value = |name: &Option<String>| -> Option<String> {
        name.as_ref()
            .and_then(|header| index.get(header.as_str()))
            .and_then(|index| row.get(*index))
            .map(|value| value.trim().to_owned())
            .filter(|value| !value.is_empty())
    };

    let date_raw = value(&mapping.date);
    let description = value(&mapping.description);
    let reference = value(&mapping.reference);
    let date = date_raw.as_deref().and_then(parse_date);
    let decimal = mapping
        .decimal_separator
        .unwrap_or_else(|| infer_decimal_separator(row));

    let balance = value(&mapping.balance).and_then(|value| parse_money_minor(&value, decimal).ok());
    let amount_column =
        value(&mapping.amount).and_then(|value| parse_money_minor_signed(&value, decimal).ok());
    let debit = value(&mapping.debit)
        .and_then(|value| parse_money_minor(&value, decimal).ok())
        .filter(|value| *value != 0);
    let credit = value(&mapping.credit)
        .and_then(|value| parse_money_minor(&value, decimal).ok())
        .filter(|value| *value != 0);

    let (direction, amount) = if let Some(signed) = amount_column {
        if signed > 0 {
            (Some(BankDirection::Inflow), Some(signed))
        } else if signed < 0 {
            (Some(BankDirection::Outflow), Some(-signed))
        } else {
            (None, None)
        }
    } else {
        match (debit, credit) {
            (Some(debit), None) => (Some(BankDirection::Outflow), Some(debit)),
            (None, Some(credit)) => (Some(BankDirection::Inflow), Some(credit)),
            _ => (None, None),
        }
    };

    let mut errors = Vec::new();

    if date.is_none() {
        errors.push("fecha inválida o no mapeada");
    }

    if description
        .as_deref()
        .map(str::trim)
        .unwrap_or("")
        .is_empty()
    {
        errors.push("descripción vacía o no mapeada");
    }

    if amount.unwrap_or(0) <= 0 || direction.is_none() {
        errors.push("importe/dirección inválidos; mapea Monto o Débito/Crédito");
    }

    let fingerprint = match (&date, &description, direction, amount) {
        (Some(date), Some(description), Some(direction), Some(amount)) => Some(fingerprint(
            date,
            description,
            direction,
            amount,
            reference.as_deref(),
        )),
        _ => None,
    };

    NormalizedBankRow {
        source_row_number,
        raw_json,
        transaction_date: date,
        description,
        direction,
        amount_minor: amount,
        balance_minor: balance,
        reference,
        fingerprint,
        validation_status: if errors.is_empty() {
            ImportRowStatus::Valid
        } else {
            ImportRowStatus::Invalid
        },
        validation_message: if errors.is_empty() {
            None
        } else {
            Some(errors.join("; "))
        },
    }
}

pub fn parse_money_minor(input: &str, separator: DecimalSeparator) -> Result<i64, String> {
    let value = parse_money_minor_signed(input, separator)?;
    Ok(value.abs())
}

pub fn parse_money_minor_signed(
    input: &str,
    separator: DecimalSeparator,
) -> Result<i64, String> {
    let mut value = input.trim().replace(['\u{00a0}', ' '], "");

    if value.is_empty() {
        return Err("importe vacío".into());
    }

    let mut negative = false;

    if value.starts_with('(') && value.ends_with(')') {
        negative = true;
        value = value[1..value.len() - 1].to_owned();
    }

    value = value.trim_start_matches(['$', 'B', '/']).to_owned();

    if value.starts_with('-') {
        negative = true;
        value = value[1..].to_owned();
    } else if value.starts_with('+') {
        value = value[1..].to_owned();
    }

    let (decimal, thousands) = match separator {
        DecimalSeparator::Dot => ('.', ','),
        DecimalSeparator::Comma => (',', '.'),
    };

    value = value.replace(thousands, "");

    let mut parts = value.split(decimal);
    let whole = parts.next().unwrap_or("");
    let fraction = parts.next();

    if parts.next().is_some() {
        return Err(format!("importe inválido: {input}"));
    }

    if whole.is_empty() || !whole.bytes().all(|byte| byte.is_ascii_digit()) {
        return Err(format!("importe inválido: {input}"));
    }

    let whole_minor = whole
        .parse::<i64>()
        .map_err(|_| "importe fuera de rango".to_owned())?
        .checked_mul(100)
        .ok_or_else(|| "importe fuera de rango".to_owned())?;

    let fraction_minor = match fraction {
        None | Some("") => 0,
        Some(fraction) => {
            if !fraction.bytes().all(|byte| byte.is_ascii_digit()) || fraction.len() > 2 {
                return Err(format!("decimales inválidos: {input}"));
            }

            match fraction.len() {
                1 => fraction.parse::<i64>().unwrap() * 10,
                2 => fraction.parse::<i64>().unwrap(),
                _ => 0,
            }
        }
    };

    let mut minor = whole_minor
        .checked_add(fraction_minor)
        .ok_or_else(|| "importe fuera de rango".to_owned())?;

    if negative {
        minor = -minor;
    }

    Ok(minor)
}

pub fn parse_date(input: &str) -> Option<String> {
    let value = input.trim();

    if AccountingDate::parse(value.to_owned()).is_ok() {
        return Some(value.to_owned());
    }

    for separator in ['/', '-', '.'] {
        let parts: Vec<&str> = value.split(separator).collect();

        if parts.len() != 3 {
            continue;
        }

        let (first, second, third) = (parts[0], parts[1], parts[2]);

        match (first.len(), second.len(), third.len()) {
            (1..=2, 1..=2, 4) => {
                if let Some(candidate) = parse_dmy(first, second, third) {
                    return Some(candidate);
                }
            }
            (4, 1..=2, 1..=2) => {
                if let Some(candidate) = parse_ymd(first, second, third) {
                    return Some(candidate);
                }
            }
            _ => {}
        }
    }

    None
}

fn parse_dmy(day: &str, month: &str, year: &str) -> Option<String> {
    canonical_date(
        year.parse::<u32>().ok()?,
        month.parse::<u32>().ok()?,
        day.parse::<u32>().ok()?,
    )
}

fn parse_ymd(year: &str, month: &str, day: &str) -> Option<String> {
    canonical_date(
        year.parse::<u32>().ok()?,
        month.parse::<u32>().ok()?,
        day.parse::<u32>().ok()?,
    )
}

fn canonical_date(year: u32, month: u32, day: u32) -> Option<String> {
    let candidate = format!("{year:04}-{month:02}-{day:02}");
    AccountingDate::parse(candidate.clone())
        .ok()
        .map(|_| candidate)
}

fn fingerprint(
    date: &str,
    description: &str,
    direction: BankDirection,
    amount: i64,
    reference: Option<&str>,
) -> String {
    let mut hash: u64 = 1469598103934665603;
    let text = format!(
        "{}|{}|{}|{}|{}",
        date,
        description.trim().to_lowercase(),
        direction.as_str(),
        amount,
        reference.unwrap_or("").trim().to_lowercase()
    );

    for byte in text.as_bytes() {
        hash ^= *byte as u64;
        hash = hash.wrapping_mul(1099511628211);
    }

    format!("fnv1a64:{hash:016x}")
}

fn normalize_header(value: &str) -> String {
    value
        .to_lowercase()
        .chars()
        .filter(|character| character.is_alphanumeric())
        .collect()
}

fn matches_any(value: &str, candidates: &[&str]) -> bool {
    candidates
        .iter()
        .any(|candidate| value == *candidate || value.contains(candidate))
}

fn infer_decimal_separator(row: &[String]) -> DecimalSeparator {
    let comma = row
        .iter()
        .filter(|value| {
            value
                .rfind(',')
                .zip(value.rfind('.'))
                .map(|(comma, dot)| comma > dot)
                .unwrap_or(value.contains(','))
        })
        .count();

    let dot = row.iter().filter(|value| value.contains('.')).count();

    if comma > dot {
        DecimalSeparator::Comma
    } else {
        DecimalSeparator::Dot
    }
}

fn serde_json_like(row: &[String]) -> String {
    let escaped: Vec<String> = row
        .iter()
        .map(|value| {
            format!(
                "\"{}\"",
                value.replace('\\', "\\\\").replace('"', "\\\"")
            )
        })
        .collect();

    format!("[{}]", escaped.join(","))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_panama_and_international_money_formats() {
        assert_eq!(
            parse_money_minor_signed("1,234.56", DecimalSeparator::Dot).unwrap(),
            123456
        );
        assert_eq!(
            parse_money_minor_signed("1.234,56", DecimalSeparator::Comma).unwrap(),
            123456
        );
        assert_eq!(
            parse_money_minor_signed("(12.50)", DecimalSeparator::Dot).unwrap(),
            -1250
        );
    }

    #[test]
    fn parses_common_statement_dates() {
        assert_eq!(
            parse_date("05/10/2026").as_deref(),
            Some("2026-10-05")
        );
        assert_eq!(
            parse_date("2026-10-05").as_deref(),
            Some("2026-10-05")
        );
    }
}
