use std::path::PathBuf;

use ledgeria_accounting_domain::{
    Account, AccountType, AccountingDate, AccountingPeriod, JournalEntry, NormalBalance,
    PeriodStatus,
};
use ledgeria_operations_application::{
    OperationsRepository, OperationsRepositoryError, PartyCommand, PayableDraft, ReceivableDraft,
};
use ledgeria_operations_domain::{
    AssetDepreciationRecord, AssetRecord, DepreciationMethod, EquityMovementRecord,
    EquityMovementType, LiabilityRecord, LiabilityType, OpenItemRecord, OpenItemStatus,
    OperationKind, OperationRecord, Party,
};
use rusqlite::{Connection, OptionalExtension, TransactionBehavior, params};

use crate::{
    accounting::{insert_entry_draft, insert_lines, take_next_entry_number},
    open_configured,
};

type AccountRowRaw = (
    String,
    String,
    String,
    String,
    Option<String>,
    String,
    String,
    i64,
    i64,
);
type AssetRowRaw = (
    String,
    String,
    String,
    String,
    i64,
    i64,
    i64,
    String,
    String,
    String,
    String,
    String,
    Option<String>,
    Option<String>,
    String,
);

pub struct SqliteOperationsRepository {
    path: PathBuf,
}
impl SqliteOperationsRepository {
    pub fn new(path: PathBuf) -> Self {
        Self { path }
    }
    fn connection(&self) -> Result<Connection, OperationsRepositoryError> {
        open_configured(&self.path).map_err(op_error)
    }

    fn commit_with_journal<F>(
        &self,
        entry: &JournalEntry,
        insert_business: F,
    ) -> Result<(), OperationsRepositoryError>
    where
        F: FnOnce(&Connection) -> Result<(), OperationsRepositoryError>,
    {
        let mut connection = self.connection()?;
        let tx = connection
            .transaction_with_behavior(TransactionBehavior::Immediate)
            .map_err(op_error)?;
        insert_entry_draft(&tx, entry)
            .map_err(|e| OperationsRepositoryError::new(e.to_string()))?;
        insert_lines(&tx, entry).map_err(|e| OperationsRepositoryError::new(e.to_string()))?;
        let number = take_next_entry_number(&tx, &entry.organization_id)
            .map_err(|e| OperationsRepositoryError::new(e.to_string()))?;
        let changed = tx.execute(
            "UPDATE journal_entries SET entry_number=?1, status='posted', posted_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'), updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE organization_id=?2 AND id=?3 AND status='draft'",
            params![number, entry.organization_id, entry.id],
        ).map_err(op_error)?;
        if changed != 1 {
            return Err(OperationsRepositoryError::new(
                "no se pudo contabilizar el asiento operativo",
            ));
        }
        insert_business(&tx)?;
        tx.commit().map_err(op_error)?;
        Ok(())
    }
}

impl OperationsRepository for SqliteOperationsRepository {
    fn new_id(&self, prefix: &str) -> Result<String, OperationsRepositoryError> {
        self.connection()?
            .query_row(
                "SELECT ?1 || '_' || lower(hex(randomblob(16)))",
                params![prefix],
                |r| r.get(0),
            )
            .map_err(op_error)
    }

    fn organization_base_currency(
        &self,
        organization_id: &str,
    ) -> Result<String, OperationsRepositoryError> {
        self.connection()?
            .query_row(
                "SELECT base_currency FROM organizations WHERE id=?1",
                params![organization_id],
                |r| r.get(0),
            )
            .map_err(op_error)
    }

    fn find_period_for_date(
        &self,
        organization_id: &str,
        date: &str,
    ) -> Result<AccountingPeriod, OperationsRepositoryError> {
        let raw: (String,String,String,String,String,String) = self.connection()?.query_row(
            "SELECT id, organization_id, name, starts_on, ends_on, status FROM accounting_periods WHERE organization_id=?1 AND starts_on<=?2 AND ?2<=ends_on LIMIT 1",
            params![organization_id,date], |r| Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?,r.get(5)?)),
        ).map_err(op_error)?;
        Ok(AccountingPeriod {
            id: raw.0,
            organization_id: raw.1,
            name: raw.2,
            starts_on: AccountingDate::parse(raw.3).map_err(op_domain_error)?,
            ends_on: AccountingDate::parse(raw.4).map_err(op_domain_error)?,
            status: parse_period_status(&raw.5)?,
        })
    }

    fn load_accounts(
        &self,
        organization_id: &str,
        account_ids: &[String],
    ) -> Result<Vec<Account>, OperationsRepositoryError> {
        let connection = self.connection()?;
        let mut result = Vec::new();
        for id in account_ids {
            if result.iter().any(|a: &Account| &a.id == id) {
                continue;
            }
            let raw: Option<AccountRowRaw> = connection.query_row(
                "SELECT id,organization_id,code,name,parent_account_id,account_type,normal_balance,is_postable,is_active FROM accounts WHERE organization_id=?1 AND id=?2",
                params![organization_id,id], |r| Ok((r.get(0)?,r.get(1)?,r.get(2)?,r.get(3)?,r.get(4)?,r.get(5)?,r.get(6)?,r.get(7)?,r.get(8)?)),
            ).optional().map_err(op_error)?;
            if let Some(r) = raw {
                result.push(Account {
                    id: r.0,
                    organization_id: r.1,
                    code: r.2,
                    name: r.3,
                    parent_account_id: r.4,
                    account_type: parse_account_type(&r.5)?,
                    normal_balance: parse_normal_balance(&r.6)?,
                    is_postable: r.7 != 0,
                    is_active: r.8 != 0,
                });
            }
        }
        Ok(result)
    }

    fn create_customer(&self, command: PartyCommand) -> Result<Party, OperationsRepositoryError> {
        create_party(self, "customers", command, "cust")
    }
    fn list_customers(
        &self,
        organization_id: &str,
    ) -> Result<Vec<Party>, OperationsRepositoryError> {
        list_parties(self, "customers", organization_id)
    }
    fn create_supplier(&self, command: PartyCommand) -> Result<Party, OperationsRepositoryError> {
        create_party(self, "suppliers", command, "sup")
    }
    fn list_suppliers(
        &self,
        organization_id: &str,
    ) -> Result<Vec<Party>, OperationsRepositoryError> {
        list_parties(self, "suppliers", organization_id)
    }

    fn commit_operation(
        &self,
        operation: &OperationRecord,
        entry: &JournalEntry,
    ) -> Result<OperationRecord, OperationsRepositoryError> {
        self.commit_with_journal(entry, |c| {
            c.execute("INSERT INTO operations(id,organization_id,operation_kind,operation_date,counterparty_name,concept,currency_code,amount_minor,tax_minor,total_minor,base_amount_minor,base_tax_minor,base_total_minor,primary_account_id,settlement_account_id,tax_account_id,journal_entry_id,document_reference,notes,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?8,?9,?10,?11,?12,?13,?14,?15,?16,?17)", params![operation.id,operation.organization_id,operation.kind.as_str(),operation.date.as_str(),operation.counterparty_name,operation.concept,operation.currency_code,operation.amount_minor,operation.tax_minor,operation.total_minor,operation.primary_account_id,operation.settlement_account_id,operation.tax_account_id,operation.journal_entry_id,operation.document_reference,operation.notes,operation.created_by]).map_err(op_error)?; Ok(())
        })?;
        Ok(operation.clone())
    }

    fn list_operations(
        &self,
        organization_id: &str,
    ) -> Result<Vec<OperationRecord>, OperationsRepositoryError> {
        let c = self.connection()?;
        let mut st=c.prepare("SELECT id,organization_id,operation_kind,operation_date,counterparty_name,concept,amount_minor,tax_minor,total_minor,currency_code,primary_account_id,settlement_account_id,tax_account_id,journal_entry_id,document_reference,notes,created_by FROM operations WHERE organization_id=?1 ORDER BY operation_date DESC, created_at DESC").map_err(op_error)?;
        let rows = st
            .query_map(params![organization_id], |r| {
                Ok((
                    r.get::<_, String>(0)?,
                    r.get::<_, String>(1)?,
                    r.get::<_, String>(2)?,
                    r.get::<_, String>(3)?,
                    r.get::<_, Option<String>>(4)?,
                    r.get::<_, String>(5)?,
                    r.get::<_, i64>(6)?,
                    r.get::<_, i64>(7)?,
                    r.get::<_, i64>(8)?,
                    r.get::<_, String>(9)?,
                    r.get::<_, String>(10)?,
                    r.get::<_, String>(11)?,
                    r.get::<_, Option<String>>(12)?,
                    r.get::<_, String>(13)?,
                    r.get::<_, Option<String>>(14)?,
                    r.get::<_, Option<String>>(15)?,
                    r.get::<_, String>(16)?,
                ))
            })
            .map_err(op_error)?;
        rows.map(|row| {
            let r = row.map_err(op_error)?;
            Ok(OperationRecord {
                id: r.0,
                organization_id: r.1,
                kind: parse_operation_kind(&r.2)?,
                date: AccountingDate::parse(r.3).map_err(op_domain_error)?,
                counterparty_name: r.4,
                concept: r.5,
                amount_minor: r.6,
                tax_minor: r.7,
                total_minor: r.8,
                currency_code: r.9,
                primary_account_id: r.10,
                settlement_account_id: r.11,
                tax_account_id: r.12,
                journal_entry_id: r.13,
                document_reference: r.14,
                notes: r.15,
                created_by: r.16,
            })
        })
        .collect()
    }

    fn commit_asset(
        &self,
        asset: &AssetRecord,
        entry: &JournalEntry,
    ) -> Result<AssetRecord, OperationsRepositoryError> {
        let currency = self.organization_base_currency(&asset.organization_id)?;
        self.commit_with_journal(entry,|c|{c.execute("INSERT INTO assets(id,organization_id,acquisition_date,description,currency_code,cost_minor,base_cost_minor,residual_value_minor,useful_life_months,depreciation_method,asset_account_id,accumulated_depreciation_account_id,settlement_account_id,acquisition_journal_entry_id,document_reference,notes,created_by) VALUES (?1,?2,?3,?4,?5,?6,?6,?7,?8,?9,?10,?11,?12,?13,?14,?15,?16)",params![asset.id,asset.organization_id,asset.acquisition_date.as_str(),asset.description,currency,asset.cost_minor,asset.residual_value_minor,asset.useful_life_months,asset.depreciation_method.as_str(),asset.asset_account_id,asset.accumulated_depreciation_account_id,asset.settlement_account_id,asset.acquisition_journal_entry_id,asset.document_reference,asset.notes,asset.created_by]).map_err(op_error)?;Ok(())})?;
        Ok(asset.clone())
    }
    fn load_asset(
        &self,
        organization_id: &str,
        asset_id: &str,
    ) -> Result<AssetRecord, OperationsRepositoryError> {
        load_asset_row(&self.connection()?, organization_id, asset_id)
    }
    fn list_assets(
        &self,
        organization_id: &str,
    ) -> Result<Vec<AssetRecord>, OperationsRepositoryError> {
        let c = self.connection()?;
        let mut st=c.prepare("SELECT id FROM assets WHERE organization_id=?1 ORDER BY acquisition_date DESC,created_at DESC").map_err(op_error)?;
        let ids = st
            .query_map(params![organization_id], |r| r.get::<_, String>(0))
            .map_err(op_error)?
            .collect::<Result<Vec<_>, _>>()
            .map_err(op_error)?;
        ids.iter()
            .map(|id| load_asset_row(&c, organization_id, id))
            .collect()
    }
    fn asset_depreciation_totals(
        &self,
        organization_id: &str,
        asset_id: &str,
    ) -> Result<(i64, i64), OperationsRepositoryError> {
        self.connection()?.query_row("SELECT COUNT(*),COALESCE(SUM(amount_minor),0) FROM asset_depreciations WHERE organization_id=?1 AND asset_id=?2",params![organization_id,asset_id],|r|Ok((r.get(0)?,r.get(1)?))).map_err(op_error)
    }
    fn commit_asset_depreciation(
        &self,
        d: &AssetDepreciationRecord,
        entry: &JournalEntry,
    ) -> Result<AssetDepreciationRecord, OperationsRepositoryError> {
        self.commit_with_journal(entry,|c|{c.execute("INSERT INTO asset_depreciations(id,organization_id,asset_id,depreciation_date,amount_minor,depreciation_expense_account_id,journal_entry_id,notes,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9)",params![d.id,d.organization_id,d.asset_id,d.date.as_str(),d.amount_minor,d.depreciation_expense_account_id,d.journal_entry_id,d.notes,d.created_by]).map_err(op_error)?;Ok(())})?;
        Ok(d.clone())
    }

    fn commit_liability(
        &self,
        l: &LiabilityRecord,
        entry: &JournalEntry,
    ) -> Result<LiabilityRecord, OperationsRepositoryError> {
        let currency = self.organization_base_currency(&l.organization_id)?;
        self.commit_with_journal(entry,|c|{c.execute("INSERT INTO liabilities(id,organization_id,liability_type,inception_date,lender,description,currency_code,principal_minor,base_principal_minor,liability_account_id,settlement_account_id,journal_entry_id,document_reference,notes,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?8,?9,?10,?11,?12,?13,?14)",params![l.id,l.organization_id,l.liability_type.as_str(),l.date.as_str(),l.lender,l.description,currency,l.principal_minor,l.liability_account_id,l.settlement_account_id,l.journal_entry_id,l.document_reference,l.notes,l.created_by]).map_err(op_error)?;Ok(())})?;
        Ok(l.clone())
    }
    fn list_liabilities(
        &self,
        organization_id: &str,
    ) -> Result<Vec<LiabilityRecord>, OperationsRepositoryError> {
        let c = self.connection()?;
        let mut st=c.prepare("SELECT id,organization_id,liability_type,inception_date,lender,description,principal_minor,liability_account_id,settlement_account_id,journal_entry_id,document_reference,notes,created_by FROM liabilities WHERE organization_id=?1 ORDER BY inception_date DESC,created_at DESC").map_err(op_error)?;
        let rows = st
            .query_map(params![organization_id], |r| {
                Ok((
                    r.get::<_, String>(0)?,
                    r.get::<_, String>(1)?,
                    r.get::<_, String>(2)?,
                    r.get::<_, String>(3)?,
                    r.get::<_, Option<String>>(4)?,
                    r.get::<_, String>(5)?,
                    r.get::<_, i64>(6)?,
                    r.get::<_, String>(7)?,
                    r.get::<_, String>(8)?,
                    r.get::<_, String>(9)?,
                    r.get::<_, Option<String>>(10)?,
                    r.get::<_, Option<String>>(11)?,
                    r.get::<_, String>(12)?,
                ))
            })
            .map_err(op_error)?;
        rows.map(|x| {
            let r = x.map_err(op_error)?;
            Ok(LiabilityRecord {
                id: r.0,
                organization_id: r.1,
                liability_type: parse_liability_type(&r.2)?,
                date: AccountingDate::parse(r.3).map_err(op_domain_error)?,
                lender: r.4,
                description: r.5,
                principal_minor: r.6,
                liability_account_id: r.7,
                settlement_account_id: r.8,
                journal_entry_id: r.9,
                document_reference: r.10,
                notes: r.11,
                created_by: r.12,
            })
        })
        .collect()
    }
    fn commit_equity_movement(
        &self,
        m: &EquityMovementRecord,
        entry: &JournalEntry,
    ) -> Result<EquityMovementRecord, OperationsRepositoryError> {
        self.commit_with_journal(entry,|c|{c.execute("INSERT INTO equity_movements(id,organization_id,movement_type,movement_date,description,amount_minor,equity_account_id,counterpart_account_id,journal_entry_id,document_reference,notes,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12)",params![m.id,m.organization_id,m.movement_type.as_str(),m.date.as_str(),m.description,m.amount_minor,m.equity_account_id,m.counterpart_account_id,m.journal_entry_id,m.document_reference,m.notes,m.created_by]).map_err(op_error)?;Ok(())})?;
        Ok(m.clone())
    }
    fn list_equity_movements(
        &self,
        organization_id: &str,
    ) -> Result<Vec<EquityMovementRecord>, OperationsRepositoryError> {
        let c = self.connection()?;
        let mut st=c.prepare("SELECT id,organization_id,movement_type,movement_date,description,amount_minor,equity_account_id,counterpart_account_id,journal_entry_id,document_reference,notes,created_by FROM equity_movements WHERE organization_id=?1 ORDER BY movement_date DESC,created_at DESC").map_err(op_error)?;
        let rows = st
            .query_map(params![organization_id], |r| {
                Ok((
                    r.get::<_, String>(0)?,
                    r.get::<_, String>(1)?,
                    r.get::<_, String>(2)?,
                    r.get::<_, String>(3)?,
                    r.get::<_, String>(4)?,
                    r.get::<_, i64>(5)?,
                    r.get::<_, String>(6)?,
                    r.get::<_, String>(7)?,
                    r.get::<_, String>(8)?,
                    r.get::<_, Option<String>>(9)?,
                    r.get::<_, Option<String>>(10)?,
                    r.get::<_, String>(11)?,
                ))
            })
            .map_err(op_error)?;
        rows.map(|x| {
            let r = x.map_err(op_error)?;
            Ok(EquityMovementRecord {
                id: r.0,
                organization_id: r.1,
                movement_type: parse_equity_type(&r.2)?,
                date: AccountingDate::parse(r.3).map_err(op_domain_error)?,
                description: r.4,
                amount_minor: r.5,
                equity_account_id: r.6,
                counterpart_account_id: r.7,
                journal_entry_id: r.8,
                document_reference: r.9,
                notes: r.10,
                created_by: r.11,
            })
        })
        .collect()
    }

    fn commit_receivable(
        &self,
        d: &ReceivableDraft,
        entry: &JournalEntry,
    ) -> Result<OpenItemRecord, OperationsRepositoryError> {
        let currency = self.organization_base_currency(&d.organization_id)?;
        let total = d.amount_minor + d.tax_minor;
        self.commit_with_journal(entry,|c|{c.execute("INSERT INTO receivables(id,organization_id,customer_id,document_reference,issue_date,due_date,concept,currency_code,amount_minor,tax_minor,total_minor,base_amount_minor,base_tax_minor,base_total_minor,receivable_account_id,income_account_id,tax_liability_account_id,journal_entry_id,notes,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?9,?10,?11,?12,?13,?14,?15,?16,?17)",params![d.id,d.organization_id,d.customer_id,d.document_reference,d.issue_date,d.due_date,d.concept,currency,d.amount_minor,d.tax_minor,total,d.receivable_account_id,d.income_account_id,d.tax_liability_account_id,entry.id,d.notes,d.created_by]).map_err(op_error)?;Ok(())})?;
        self.load_receivable(&d.organization_id, &d.id)
    }
    fn list_receivables(
        &self,
        organization_id: &str,
    ) -> Result<Vec<OpenItemRecord>, OperationsRepositoryError> {
        list_open_items(
            &self.connection()?,
            "receivables_summary",
            "customers",
            "customer_id",
            organization_id,
        )
    }
    fn load_receivable(
        &self,
        organization_id: &str,
        receivable_id: &str,
    ) -> Result<OpenItemRecord, OperationsRepositoryError> {
        load_open_item(
            &self.connection()?,
            "receivables_summary",
            "customers",
            "customer_id",
            organization_id,
            receivable_id,
        )
    }
    fn receivable_account_id(
        &self,
        organization_id: &str,
        receivable_id: &str,
    ) -> Result<String, OperationsRepositoryError> {
        self.connection()?
            .query_row(
                "SELECT receivable_account_id FROM receivables WHERE organization_id=?1 AND id=?2",
                params![organization_id, receivable_id],
                |r| r.get(0),
            )
            .map_err(op_error)
    }
    #[allow(clippy::too_many_arguments)]
    fn commit_receivable_payment(
        &self,
        payment_id: &str,
        receivable: &OpenItemRecord,
        payment_date: &str,
        amount_minor: i64,
        settlement_account_id: &str,
        reference: Option<&str>,
        notes: Option<&str>,
        created_by: &str,
        entry: &JournalEntry,
    ) -> Result<OpenItemRecord, OperationsRepositoryError> {
        self.commit_with_journal(entry,|c|{c.execute("INSERT INTO receivable_payments(id,organization_id,receivable_id,payment_date,amount_minor,settlement_account_id,journal_entry_id,reference,notes,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10)",params![payment_id,receivable.organization_id,receivable.id,payment_date,amount_minor,settlement_account_id,entry.id,reference,notes,created_by]).map_err(op_error)?;Ok(())})?;
        self.load_receivable(&receivable.organization_id, &receivable.id)
    }

    fn commit_payable(
        &self,
        d: &PayableDraft,
        entry: &JournalEntry,
    ) -> Result<OpenItemRecord, OperationsRepositoryError> {
        let currency = self.organization_base_currency(&d.organization_id)?;
        let total = d.amount_minor + d.tax_minor;
        self.commit_with_journal(entry,|c|{c.execute("INSERT INTO payables(id,organization_id,supplier_id,document_reference,issue_date,due_date,concept,source_kind,currency_code,amount_minor,tax_minor,total_minor,base_amount_minor,base_tax_minor,base_total_minor,payable_account_id,source_account_id,tax_asset_account_id,journal_entry_id,notes,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?10,?11,?12,?13,?14,?15,?16,?17,?18)",params![d.id,d.organization_id,d.supplier_id,d.document_reference,d.issue_date,d.due_date,d.concept,d.source_kind.as_str(),currency,d.amount_minor,d.tax_minor,total,d.payable_account_id,d.source_account_id,d.tax_asset_account_id,entry.id,d.notes,d.created_by]).map_err(op_error)?;Ok(())})?;
        self.load_payable(&d.organization_id, &d.id)
    }
    fn list_payables(
        &self,
        organization_id: &str,
    ) -> Result<Vec<OpenItemRecord>, OperationsRepositoryError> {
        list_open_items(
            &self.connection()?,
            "payables_summary",
            "suppliers",
            "supplier_id",
            organization_id,
        )
    }
    fn load_payable(
        &self,
        organization_id: &str,
        payable_id: &str,
    ) -> Result<OpenItemRecord, OperationsRepositoryError> {
        load_open_item(
            &self.connection()?,
            "payables_summary",
            "suppliers",
            "supplier_id",
            organization_id,
            payable_id,
        )
    }
    fn payable_account_id(
        &self,
        organization_id: &str,
        payable_id: &str,
    ) -> Result<String, OperationsRepositoryError> {
        self.connection()?
            .query_row(
                "SELECT payable_account_id FROM payables WHERE organization_id=?1 AND id=?2",
                params![organization_id, payable_id],
                |r| r.get(0),
            )
            .map_err(op_error)
    }
    #[allow(clippy::too_many_arguments)]
    fn commit_payable_payment(
        &self,
        payment_id: &str,
        payable: &OpenItemRecord,
        payment_date: &str,
        amount_minor: i64,
        settlement_account_id: &str,
        reference: Option<&str>,
        notes: Option<&str>,
        created_by: &str,
        entry: &JournalEntry,
    ) -> Result<OpenItemRecord, OperationsRepositoryError> {
        self.commit_with_journal(entry,|c|{c.execute("INSERT INTO payable_payments(id,organization_id,payable_id,payment_date,amount_minor,settlement_account_id,journal_entry_id,reference,notes,created_by) VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10)",params![payment_id,payable.organization_id,payable.id,payment_date,amount_minor,settlement_account_id,entry.id,reference,notes,created_by]).map_err(op_error)?;Ok(())})?;
        self.load_payable(&payable.organization_id, &payable.id)
    }
}

fn create_party(
    repo: &SqliteOperationsRepository,
    table: &str,
    command: PartyCommand,
    prefix: &str,
) -> Result<Party, OperationsRepositoryError> {
    let id = repo.new_id(prefix)?;
    let c = repo.connection()?;
    let sql = format!(
        "INSERT INTO {table}(id,organization_id,name,tax_id,email,phone,notes) VALUES (?1,?2,?3,?4,?5,?6,?7)"
    );
    c.execute(
        &sql,
        params![
            id,
            command.organization_id,
            command.name.trim(),
            command.tax_id,
            command.email,
            command.phone,
            command.notes
        ],
    )
    .map_err(op_error)?;
    Ok(Party {
        id,
        organization_id: command.organization_id,
        name: command.name.trim().to_owned(),
        tax_id: command.tax_id,
        email: command.email,
        phone: command.phone,
        notes: command.notes,
        is_active: true,
    })
}
fn list_parties(
    repo: &SqliteOperationsRepository,
    table: &str,
    organization_id: &str,
) -> Result<Vec<Party>, OperationsRepositoryError> {
    let c = repo.connection()?;
    let sql = format!(
        "SELECT id,organization_id,name,tax_id,email,phone,notes,is_active FROM {table} WHERE organization_id=?1 ORDER BY name COLLATE NOCASE"
    );
    let mut st = c.prepare(&sql).map_err(op_error)?;
    let rows = st
        .query_map(params![organization_id], |r| {
            Ok(Party {
                id: r.get(0)?,
                organization_id: r.get(1)?,
                name: r.get(2)?,
                tax_id: r.get(3)?,
                email: r.get(4)?,
                phone: r.get(5)?,
                notes: r.get(6)?,
                is_active: r.get::<_, i64>(7)? != 0,
            })
        })
        .map_err(op_error)?;
    rows.map(|r| r.map_err(op_error)).collect()
}

fn load_asset_row(
    c: &Connection,
    organization_id: &str,
    asset_id: &str,
) -> Result<AssetRecord, OperationsRepositoryError> {
    let r:AssetRowRaw=c.query_row("SELECT id,organization_id,acquisition_date,description,base_cost_minor,residual_value_minor,useful_life_months,depreciation_method,asset_account_id,accumulated_depreciation_account_id,settlement_account_id,acquisition_journal_entry_id,document_reference,notes,created_by FROM assets WHERE organization_id=?1 AND id=?2",params![organization_id,asset_id],|x|Ok((x.get(0)?,x.get(1)?,x.get(2)?,x.get(3)?,x.get(4)?,x.get(5)?,x.get(6)?,x.get(7)?,x.get(8)?,x.get(9)?,x.get(10)?,x.get(11)?,x.get(12)?,x.get(13)?,x.get(14)?))).map_err(op_error)?;
    Ok(AssetRecord {
        id: r.0,
        organization_id: r.1,
        acquisition_date: AccountingDate::parse(r.2).map_err(op_domain_error)?,
        description: r.3,
        cost_minor: r.4,
        residual_value_minor: r.5,
        useful_life_months: r.6,
        depreciation_method: if r.7 == "straight_line" {
            DepreciationMethod::StraightLine
        } else {
            return Err(OperationsRepositoryError::new(
                "método de depreciación inválido",
            ));
        },
        asset_account_id: r.8,
        accumulated_depreciation_account_id: r.9,
        settlement_account_id: r.10,
        acquisition_journal_entry_id: r.11,
        document_reference: r.12,
        notes: r.13,
        created_by: r.14,
    })
}

fn list_open_items(
    c: &Connection,
    view: &str,
    party_table: &str,
    party_fk: &str,
    organization_id: &str,
) -> Result<Vec<OpenItemRecord>, OperationsRepositoryError> {
    let sql = format!(
        "SELECT v.id,v.organization_id,v.{party_fk},p.name,v.document_reference,v.issue_date,v.due_date,v.concept,v.base_amount_minor,v.base_tax_minor,v.base_total_minor,v.paid_minor,v.pending_minor,v.computed_status,v.journal_entry_id FROM {view} v JOIN {party_table} p ON p.organization_id=v.organization_id AND p.id=v.{party_fk} WHERE v.organization_id=?1 ORDER BY v.due_date,v.issue_date"
    );
    let mut st = c.prepare(&sql).map_err(op_error)?;
    let rows = st
        .query_map(params![organization_id], open_item_from_row)
        .map_err(op_error)?;
    rows.map(|r| r.map_err(op_error).and_then(open_item_from_raw))
        .collect()
}
fn load_open_item(
    c: &Connection,
    view: &str,
    party_table: &str,
    party_fk: &str,
    organization_id: &str,
    id: &str,
) -> Result<OpenItemRecord, OperationsRepositoryError> {
    let sql = format!(
        "SELECT v.id,v.organization_id,v.{party_fk},p.name,v.document_reference,v.issue_date,v.due_date,v.concept,v.base_amount_minor,v.base_tax_minor,v.base_total_minor,v.paid_minor,v.pending_minor,v.computed_status,v.journal_entry_id FROM {view} v JOIN {party_table} p ON p.organization_id=v.organization_id AND p.id=v.{party_fk} WHERE v.organization_id=?1 AND v.id=?2"
    );
    let raw = c
        .query_row(&sql, params![organization_id, id], open_item_from_row)
        .map_err(op_error)?;
    open_item_from_raw(raw)
}
type OpenRaw = (
    String,
    String,
    String,
    String,
    Option<String>,
    String,
    String,
    String,
    i64,
    i64,
    i64,
    i64,
    i64,
    String,
    String,
);
fn open_item_from_row(r: &rusqlite::Row<'_>) -> rusqlite::Result<OpenRaw> {
    Ok((
        r.get(0)?,
        r.get(1)?,
        r.get(2)?,
        r.get(3)?,
        r.get(4)?,
        r.get(5)?,
        r.get(6)?,
        r.get(7)?,
        r.get(8)?,
        r.get(9)?,
        r.get(10)?,
        r.get(11)?,
        r.get(12)?,
        r.get(13)?,
        r.get(14)?,
    ))
}
fn open_item_from_raw(r: OpenRaw) -> Result<OpenItemRecord, OperationsRepositoryError> {
    Ok(OpenItemRecord {
        id: r.0,
        organization_id: r.1,
        party_id: r.2,
        party_name: r.3,
        document_reference: r.4,
        issue_date: AccountingDate::parse(r.5).map_err(op_domain_error)?,
        due_date: AccountingDate::parse(r.6).map_err(op_domain_error)?,
        concept: r.7,
        amount_minor: r.8,
        tax_minor: r.9,
        total_minor: r.10,
        paid_minor: r.11,
        pending_minor: r.12,
        status: parse_open_status(&r.13)?,
        journal_entry_id: r.14,
    })
}

fn parse_account_type(v: &str) -> Result<AccountType, OperationsRepositoryError> {
    match v {
        "asset" => Ok(AccountType::Asset),
        "liability" => Ok(AccountType::Liability),
        "equity" => Ok(AccountType::Equity),
        "income" => Ok(AccountType::Income),
        "cost" => Ok(AccountType::Cost),
        "expense" => Ok(AccountType::Expense),
        _ => Err(OperationsRepositoryError::new("tipo de cuenta inválido")),
    }
}
fn parse_normal_balance(v: &str) -> Result<NormalBalance, OperationsRepositoryError> {
    match v {
        "debit" => Ok(NormalBalance::Debit),
        "credit" => Ok(NormalBalance::Credit),
        _ => Err(OperationsRepositoryError::new("naturaleza inválida")),
    }
}
fn parse_period_status(v: &str) -> Result<PeriodStatus, OperationsRepositoryError> {
    match v {
        "open" => Ok(PeriodStatus::Open),
        "adjustment_only" => Ok(PeriodStatus::AdjustmentOnly),
        "closed" => Ok(PeriodStatus::Closed),
        _ => Err(OperationsRepositoryError::new("estado de período inválido")),
    }
}
fn parse_operation_kind(v: &str) -> Result<OperationKind, OperationsRepositoryError> {
    match v {
        "income" => Ok(OperationKind::Income),
        "cost" => Ok(OperationKind::Cost),
        "expense" => Ok(OperationKind::Expense),
        _ => Err(OperationsRepositoryError::new("tipo de operación inválido")),
    }
}
fn parse_liability_type(v: &str) -> Result<LiabilityType, OperationsRepositoryError> {
    match v {
        "loan" => Ok(LiabilityType::Loan),
        "credit_card" => Ok(LiabilityType::CreditCard),
        "other" => Ok(LiabilityType::Other),
        _ => Err(OperationsRepositoryError::new("tipo de pasivo inválido")),
    }
}
fn parse_equity_type(v: &str) -> Result<EquityMovementType, OperationsRepositoryError> {
    match v {
        "contribution" => Ok(EquityMovementType::Contribution),
        "withdrawal" => Ok(EquityMovementType::Withdrawal),
        "capital" => Ok(EquityMovementType::Capital),
        "profit_allocation" => Ok(EquityMovementType::ProfitAllocation),
        _ => Err(OperationsRepositoryError::new(
            "tipo de movimiento patrimonial inválido",
        )),
    }
}
fn parse_open_status(v: &str) -> Result<OpenItemStatus, OperationsRepositoryError> {
    match v {
        "pending" => Ok(OpenItemStatus::Pending),
        "partially_paid" => Ok(OpenItemStatus::PartiallyPaid),
        "paid" => Ok(OpenItemStatus::Paid),
        "overdue" => Ok(OpenItemStatus::Overdue),
        _ => Err(OperationsRepositoryError::new(
            "estado de partida abierta inválido",
        )),
    }
}
fn op_error(e: impl std::fmt::Display) -> OperationsRepositoryError {
    OperationsRepositoryError::new(e.to_string())
}
fn op_domain_error(e: impl std::fmt::Display) -> OperationsRepositoryError {
    OperationsRepositoryError::new(e.to_string())
}
