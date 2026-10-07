use std::collections::HashMap;

use ledgeria_accounting_domain::AccountingDate;
use ledgeria_banking_domain::BankDirection;

use crate::{BankColumnMapping, DecimalSeparator, ImportRowStatus, NormalizedBankRow, ParsedTable};

pub fn suggest_bank_mapping(headers:&[String])->BankColumnMapping{
    let mut mapping=BankColumnMapping::default();
    for header in headers {
        let k=normalize_header(header);
        if mapping.date.is_none() && matches_any(&k,&["fecha","date","transactiondate","fechatransaccion"]){mapping.date=Some(header.clone());continue}
        if mapping.description.is_none() && matches_any(&k,&["descripcion","description","detalle","concepto","memo"]){mapping.description=Some(header.clone());continue}
        if mapping.debit.is_none() && matches_any(&k,&["debito","debit","retiro","withdrawal","cargo"]){mapping.debit=Some(header.clone());continue}
        if mapping.credit.is_none() && matches_any(&k,&["credito","credit","deposito","deposit","abono"]){mapping.credit=Some(header.clone());continue}
        if mapping.amount.is_none() && matches_any(&k,&["monto","amount","importe","valor"]){mapping.amount=Some(header.clone());continue}
        if mapping.balance.is_none() && matches_any(&k,&["saldo","balance"]){mapping.balance=Some(header.clone());continue}
        if mapping.reference.is_none() && matches_any(&k,&["referencia","reference","ref","documento","idtransaccion"]){mapping.reference=Some(header.clone());}
    }
    mapping
}

pub fn normalize_bank_table(table:&ParsedTable,mapping:&BankColumnMapping)->Vec<NormalizedBankRow>{
    let index:HashMap<&str,usize>=table.headers.iter().enumerate().map(|(i,h)|(h.as_str(),i)).collect();
    table.rows.iter().enumerate().map(|(i,row)|normalize_row(i as i64+2,row,&index,mapping)).collect()
}

fn normalize_row(source_row_number:i64,row:&[String],index:&HashMap<&str,usize>,mapping:&BankColumnMapping)->NormalizedBankRow{
    let raw_json=serde_json_like(row);
    let value=|name:&Option<String>|->Option<String>{name.as_ref().and_then(|h|index.get(h.as_str())).and_then(|i|row.get(*i)).map(|v|v.trim().to_owned()).filter(|v|!v.is_empty())};
    let date_raw=value(&mapping.date); let description=value(&mapping.description); let reference=value(&mapping.reference);
    let date=date_raw.as_deref().and_then(parse_date);
    let decimal=mapping.decimal_separator.unwrap_or_else(||infer_decimal_separator(row));
    let balance=value(&mapping.balance).and_then(|v|parse_money_minor(&v,decimal).ok());
    let amount_col=value(&mapping.amount).and_then(|v|parse_money_minor_signed(&v,decimal).ok());
    let debit=value(&mapping.debit).and_then(|v|parse_money_minor(&v,decimal).ok()).filter(|v|*v!=0);
    let credit=value(&mapping.credit).and_then(|v|parse_money_minor(&v,decimal).ok()).filter(|v|*v!=0);
    let (direction,amount)=if let Some(signed)=amount_col { if signed>0 {(Some(BankDirection::Inflow),Some(signed))} else if signed<0 {(Some(BankDirection::Outflow),Some(-signed))} else {(None,None)} }
        else { match(debit,credit){(Some(d),None)=>(Some(BankDirection::Outflow),Some(d)),(None,Some(c))=>(Some(BankDirection::Inflow),Some(c)),_=>(None,None)} };
    let mut errors=Vec::new();
    if date.is_none(){errors.push("fecha inválida o no mapeada")}
    if description.as_deref().map(str::trim).unwrap_or("").is_empty(){errors.push("descripción vacía o no mapeada")}
    if amount.unwrap_or(0)<=0 || direction.is_none(){errors.push("importe/dirección inválidos; mapea Monto o Débito/Crédito")}
    let fingerprint=match(&date,&description,direction,amount){(Some(d),Some(desc),Some(dir),Some(amt))=>Some(fingerprint(d,desc,dir,amt,reference.as_deref())),_=>None};
    NormalizedBankRow{source_row_number,raw_json,transaction_date:date,description,direction,amount_minor:amount,balance_minor:balance,reference,fingerprint,validation_status:if errors.is_empty(){ImportRowStatus::Valid}else{ImportRowStatus::Invalid},validation_message:if errors.is_empty(){None}else{Some(errors.join("; "))}}
}

pub fn parse_money_minor(input:&str,separator:DecimalSeparator)->Result<i64,String>{let v=parse_money_minor_signed(input,separator)?;Ok(v.abs())}
pub fn parse_money_minor_signed(input:&str,separator:DecimalSeparator)->Result<i64,String>{
    let mut s=input.trim().replace(['\u{00a0}', ' '],""); if s.is_empty(){return Err("importe vacío".into())}
    let mut negative=false; if s.starts_with('(')&&s.ends_with(')'){negative=true;s=s[1..s.len()-1].to_owned()}
    s=s.trim_start_matches(['.to_owned();
    if s.starts_with('-'){negative=true;s=s[1..].to_owned()} else if s.starts_with('+'){s=s[1..].to_owned()}
    let (decimal,thousands)=match separator{DecimalSeparator::Dot=>('.',','),DecimalSeparator::Comma=>(',','.')};
    s=s.replace(thousands,"");
    let mut parts=s.split(decimal); let whole=parts.next().unwrap_or(""); let fraction=parts.next(); if parts.next().is_some(){return Err(format!("importe inválido: {input}"))}
    if whole.is_empty() || !whole.bytes().all(|b|b.is_ascii_digit()){return Err(format!("importe inválido: {input}"))}
    let whole_minor:i64=whole.parse::<i64>().map_err(|_|"importe fuera de rango".to_owned())?.checked_mul(100).ok_or_else(||"importe fuera de rango".to_owned())?;
    let fraction_minor=match fraction { None=>0, Some("")=>0, Some(f)=>{ if !f.bytes().all(|b|b.is_ascii_digit())||f.len()>2{return Err(format!("decimales inválidos: {input}"))} match f.len(){1=>f.parse::<i64>().unwrap()*10,2=>f.parse::<i64>().unwrap(),_=>0} } };
    let mut value=whole_minor.checked_add(fraction_minor).ok_or_else(||"importe fuera de rango".to_owned())?; if negative{value=-value} Ok(value)
}

pub fn parse_date(input:&str)->Option<String>{
    let s=input.trim(); if AccountingDate::parse(s.to_owned()).is_ok(){return Some(s.to_owned())}
    for sep in ['/','-','.'] { let parts:Vec<&str>=s.split(sep).collect(); if parts.len()==3 { let (a,b,c)=(parts[0],parts[1],parts[2]);
        if a.len()<=2&&b.len()<=2&&c.len()==4
            && let (Ok(d),Ok(m),Ok(y))=(a.parse::<u32>(),b.parse::<u32>(),c.parse::<u32>())
        {let candidate=format!("{y:04}-{m:02}-{d:02}");if AccountingDate::parse(candidate.clone()).is_ok(){return Some(candidate)}}
        if a.len()==4&&b.len()<=2&&c.len()<=2
            && let (Ok(y),Ok(m),Ok(d))=(a.parse::<u32>(),b.parse::<u32>(),c.parse::<u32>())
        {let candidate=format!("{y:04}-{m:02}-{d:02}");if AccountingDate::parse(candidate.clone()).is_ok(){return Some(candidate)}}
    }} None
}

fn fingerprint(date:&str,description:&str,direction:BankDirection,amount:i64,reference:Option<&str>)->String{
    let mut h:u64=1469598103934665603; let text=format!("{}|{}|{}|{}|{}",date,description.trim().to_lowercase(),direction.as_str(),amount,reference.unwrap_or("").trim().to_lowercase());
    for b in text.as_bytes(){h^=*b as u64;h=h.wrapping_mul(1099511628211)} format!("fnv1a64:{h:016x}")
}
fn normalize_header(value:&str)->String{value.to_lowercase().chars().filter(|c|c.is_alphanumeric()).collect()}
fn matches_any(value:&str,candidates:&[&str])->bool{candidates.iter().any(|c|value==*c||value.contains(c))}
fn infer_decimal_separator(row:&[String])->DecimalSeparator{let comma=row.iter().filter(|v|v.rfind(',').zip(v.rfind('.')).map(|(c,d)|c>d).unwrap_or(v.contains(','))).count();let dot=row.iter().filter(|v|v.contains('.')).count();if comma>dot{DecimalSeparator::Comma}else{DecimalSeparator::Dot}}
fn serde_json_like(row:&[String])->String{let escaped:Vec<String>=row.iter().map(|v|format!("\"{}\"",v.replace('\\',"\\\\").replace('"',"\\\""))).collect();format!("[{}]",escaped.join(","))}

#[cfg(test)]
mod tests{
 use super::*;
 #[test] fn parses_panama_and_international_money_formats(){assert_eq!(parse_money_minor_signed("1,234.56",DecimalSeparator::Dot).unwrap(),123456);assert_eq!(parse_money_minor_signed("1.234,56",DecimalSeparator::Comma).unwrap(),123456);assert_eq!(parse_money_minor_signed("(12.50)",DecimalSeparator::Dot).unwrap(),-1250);}
 #[test] fn parses_common_statement_dates(){assert_eq!(parse_date("05/10/2026").as_deref(),Some("2026-10-05"));assert_eq!(parse_date("2026-10-05").as_deref(),Some("2026-10-05"));}
}
, 'B', '/']).to_owned();
    if s.starts_with('-'){negative=true;s=s[1..].to_owned()} else if s.starts_with('+'){s=s[1..].to_owned()}
    let (decimal,thousands)=match separator{DecimalSeparator::Dot=>('.',','),DecimalSeparator::Comma=>(',','.')};
    s=s.replace(thousands,"");
    let mut parts=s.split(decimal); let whole=parts.next().unwrap_or(""); let fraction=parts.next(); if parts.next().is_some(){return Err(format!("importe inválido: {input}"))}
    if whole.is_empty() || !whole.bytes().all(|b|b.is_ascii_digit()){return Err(format!("importe inválido: {input}"))}
    let whole_minor:i64=whole.parse::<i64>().map_err(|_|"importe fuera de rango".to_owned())?.checked_mul(100).ok_or_else(||"importe fuera de rango".to_owned())?;
    let fraction_minor=match fraction { None=>0, Some("")=>0, Some(f)=>{ if !f.bytes().all(|b|b.is_ascii_digit())||f.len()>2{return Err(format!("decimales inválidos: {input}"))} match f.len(){1=>f.parse::<i64>().unwrap()*10,2=>f.parse::<i64>().unwrap(),_=>0} } };
    let mut value=whole_minor.checked_add(fraction_minor).ok_or_else(||"importe fuera de rango".to_owned())?; if negative{value=-value} Ok(value)
}

pub fn parse_date(input:&str)->Option<String>{
    let s=input.trim(); if AccountingDate::parse(s.to_owned()).is_ok(){return Some(s.to_owned())}
    for sep in ['/','-','.'] { let parts:Vec<&str>=s.split(sep).collect(); if parts.len()==3 { let (a,b,c)=(parts[0],parts[1],parts[2]);
        if a.len()<=2&&b.len()<=2&&c.len()==4 { if let(Ok(d),Ok(m),Ok(y))=(a.parse::<u32>(),b.parse::<u32>(),c.parse::<u32>()){let candidate=format!("{y:04}-{m:02}-{d:02}");if AccountingDate::parse(candidate.clone()).is_ok(){return Some(candidate)}} }
        if a.len()==4&&b.len()<=2&&c.len()<=2 { if let(Ok(y),Ok(m),Ok(d))=(a.parse::<u32>(),b.parse::<u32>(),c.parse::<u32>()){let candidate=format!("{y:04}-{m:02}-{d:02}");if AccountingDate::parse(candidate.clone()).is_ok(){return Some(candidate)}} }
    }} None
}

fn fingerprint(date:&str,description:&str,direction:BankDirection,amount:i64,reference:Option<&str>)->String{
    let mut h:u64=1469598103934665603; let text=format!("{}|{}|{}|{}|{}",date,description.trim().to_lowercase(),direction.as_str(),amount,reference.unwrap_or("").trim().to_lowercase());
    for b in text.as_bytes(){h^=*b as u64;h=h.wrapping_mul(1099511628211)} format!("fnv1a64:{h:016x}")
}
fn normalize_header(value:&str)->String{value.to_lowercase().chars().filter(|c|c.is_alphanumeric()).collect()}
fn matches_any(value:&str,candidates:&[&str])->bool{candidates.iter().any(|c|value==*c||value.contains(c))}
fn infer_decimal_separator(row:&[String])->DecimalSeparator{let comma=row.iter().filter(|v|v.rfind(',').zip(v.rfind('.')).map(|(c,d)|c>d).unwrap_or(v.contains(','))).count();let dot=row.iter().filter(|v|v.contains('.')).count();if comma>dot{DecimalSeparator::Comma}else{DecimalSeparator::Dot}}
fn serde_json_like(row:&[String])->String{let escaped:Vec<String>=row.iter().map(|v|format!("\"{}\"",v.replace('\\',"\\\\").replace('"',"\\\""))).collect();format!("[{}]",escaped.join(","))}

#[cfg(test)]
mod tests{
 use super::*;
 #[test] fn parses_panama_and_international_money_formats(){assert_eq!(parse_money_minor_signed("1,234.56",DecimalSeparator::Dot).unwrap(),123456);assert_eq!(parse_money_minor_signed("1.234,56",DecimalSeparator::Comma).unwrap(),123456);assert_eq!(parse_money_minor_signed("(12.50)",DecimalSeparator::Dot).unwrap(),-1250);}
 #[test] fn parses_common_statement_dates(){assert_eq!(parse_date("05/10/2026").as_deref(),Some("2026-10-05"));assert_eq!(parse_date("2026-10-05").as_deref(),Some("2026-10-05"));}
}
