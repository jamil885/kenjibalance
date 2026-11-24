use crate::open_configured;
use ledgeria_fiscal_application::{FiscalRepository, FiscalRepositoryError, MappingTotal};
use ledgeria_fiscal_domain::{FiscalProfile, ItbmsFrequency, TaxAccountMapping, TaxpayerType};
use rusqlite::{Connection, OptionalExtension, params};
use std::path::PathBuf;
pub struct SqliteFiscalRepository {
    path: PathBuf,
}
impl SqliteFiscalRepository {
    pub fn new(path: PathBuf) -> Self {
        Self { path }
    }
    fn c(&self) -> Result<Connection, FiscalRepositoryError> {
        open_configured(&self.path).map_err(e)
    }
}
fn e(v: impl std::fmt::Display) -> FiscalRepositoryError {
    FiscalRepositoryError::new(v.to_string())
}
impl FiscalRepository for SqliteFiscalRepository {
    fn fiscal_profile(&self, org: &str) -> Result<Option<FiscalProfile>, FiscalRepositoryError> {
        let raw=self.c()?.query_row("SELECT id,organization_id,taxpayer_type,ruc,itbms_applicable,itbms_frequency,fiscal_year_end,rule_set_version FROM fiscal_profiles WHERE organization_id=?1",params![org],|r|Ok((r.get::<_,String>(0)?,r.get::<_,String>(1)?,r.get::<_,String>(2)?,r.get::<_,Option<String>>(3)?,r.get::<_,i64>(4)?,r.get::<_,String>(5)?,r.get::<_,String>(6)?,r.get::<_,String>(7)?))).optional().map_err(e)?;
        Ok(raw.map(|r| FiscalProfile {
            id: r.0,
            organization_id: r.1,
            taxpayer_type: if r.2 == "legal_entity" {
                TaxpayerType::LegalEntity
            } else {
                TaxpayerType::NaturalPerson
            },
            ruc: r.3,
            itbms_applicable: r.4 != 0,
            itbms_frequency: match r.5.as_str() {
                "monthly" => ItbmsFrequency::Monthly,
                "quarterly" => ItbmsFrequency::Quarterly,
                _ => ItbmsFrequency::None,
            },
            fiscal_year_end: r.6,
            rule_set_version: r.7,
        }))
    }
    fn save_fiscal_profile(&self, p: &FiscalProfile) -> Result<(), FiscalRepositoryError> {
        let (tt, freq) = (
            match p.taxpayer_type {
                TaxpayerType::NaturalPerson => "natural_person",
                TaxpayerType::LegalEntity => "legal_entity",
            },
            match p.itbms_frequency {
                ItbmsFrequency::None => "none",
                ItbmsFrequency::Monthly => "monthly",
                ItbmsFrequency::Quarterly => "quarterly",
            },
        );
        self.c()?.execute("INSERT INTO fiscal_profiles(id,organization_id,taxpayer_type,ruc,itbms_applicable,itbms_frequency,fiscal_year_end,rule_set_version) VALUES(?1,?2,?3,?4,?5,?6,?7,?8) ON CONFLICT(organization_id) DO UPDATE SET taxpayer_type=excluded.taxpayer_type,ruc=excluded.ruc,itbms_applicable=excluded.itbms_applicable,itbms_frequency=excluded.itbms_frequency,fiscal_year_end=excluded.fiscal_year_end,rule_set_version=excluded.rule_set_version,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')",params![p.id,p.organization_id,tt,p.ruc,p.itbms_applicable as i64,freq,p.fiscal_year_end,p.rule_set_version]).map_err(e)?;
        Ok(())
    }

    fn save_account_mapping(&self, m: &TaxAccountMapping) -> Result<(), FiscalRepositoryError> {
        self.c()?.execute("INSERT INTO tax_account_mappings(id,organization_id,account_id,tax_year,category,notes) VALUES(?1,?2,?3,?4,?5,?6) ON CONFLICT(organization_id,account_id,tax_year,category) DO UPDATE SET notes=excluded.notes",params![m.id,m.organization_id,m.account_id,m.tax_year,m.category,m.notes]).map_err(e)?;
        Ok(())
    }
    fn list_account_mappings(
        &self,
        org: &str,
        year: i32,
    ) -> Result<Vec<TaxAccountMapping>, FiscalRepositoryError> {
        let c = self.c()?;
        let mut st=c.prepare("SELECT id,organization_id,account_id,tax_year,category,notes FROM tax_account_mappings WHERE organization_id=?1 AND tax_year=?2 ORDER BY category,account_id").map_err(e)?;
        let rows = st
            .query_map(params![org, year], |r| {
                Ok(TaxAccountMapping {
                    id: r.get(0)?,
                    organization_id: r.get(1)?,
                    account_id: r.get(2)?,
                    tax_year: r.get(3)?,
                    category: r.get(4)?,
                    notes: r.get(5)?,
                })
            })
            .map_err(e)?;
        rows.map(|x| x.map_err(e)).collect()
    }
    fn mapping_totals(
        &self,
        org: &str,
        year: i32,
        from: &str,
        to: &str,
    ) -> Result<Vec<MappingTotal>, FiscalRepositoryError> {
        let c = self.c()?;
        let mut st=c.prepare("SELECT m.category,a.id,a.normal_balance,COALESCE(SUM(l.debit_minor),0),COALESCE(SUM(l.credit_minor),0) FROM tax_account_mappings m JOIN accounts a ON a.organization_id=m.organization_id AND a.id=m.account_id LEFT JOIN journal_entry_lines l ON l.organization_id=a.organization_id AND l.account_id=a.id LEFT JOIN journal_entries je ON je.organization_id=l.organization_id AND je.id=l.journal_entry_id AND je.status IN('posted','reversed') AND je.entry_date BETWEEN ?3 AND ?4 WHERE m.organization_id=?1 AND m.tax_year=?2 GROUP BY m.category,a.id,a.normal_balance ORDER BY m.category,a.code").map_err(e)?;
        let rows = st
            .query_map(params![org, year, from, to], |r| {
                let cat: String = r.get(0)?;
                let id: String = r.get(1)?;
                let n: String = r.get(2)?;
                let d: i64 = r.get(3)?;
                let cr: i64 = r.get(4)?;
                Ok((cat, id, if n == "credit" { cr - d } else { d - cr }))
            })
            .map_err(e)?;
        let mut out: Vec<MappingTotal> = vec![];
        for row in rows {
            let (cat, id, amt) = row.map_err(e)?;
            if let Some(x) = out.iter_mut().find(|x| x.category == cat) {
                x.amount_minor += amt;
                x.account_ids.push(id)
            } else {
                out.push(MappingTotal {
                    category: cat,
                    amount_minor: amt,
                    account_ids: vec![id],
                })
            }
        }
        Ok(out)
    }
}
