use std::collections::HashMap;

use ledgeria_accounting_domain::{
    Account, AccountType, AccountingDate, AccountingError, AccountingPeriod, EntryKind,
    EntryStatus, JournalEntry, JournalEntryLine, NormalBalance,
};
use ledgeria_operations_domain::{
    AssetDepreciationRecord, AssetRecord, DepreciationMethod, EquityMovementRecord,
    EquityMovementType, LiabilityRecord, OpenItemRecord, OperationKind, OperationRecord,
    OperationsError, Party, validate_positive, validate_tax, validate_text,
};
use thiserror::Error;

use crate::{
    CreatePayableCommand, CreateReceivableCommand, OperationsRepository, OperationsRepositoryError,
    PartyCommand, PayableDraft, ReceivableDraft, RecordDepreciationCommand,
    RecordEquityMovementCommand, RecordOperationCommand, RecordPayablePaymentCommand,
    RecordReceivablePaymentCommand, RegisterAssetCommand, RegisterLiabilityCommand,
};

#[derive(Debug, Error)]
pub enum OperationsApplicationError {
    #[error(transparent)]
    Domain(#[from] OperationsError),
    #[error(transparent)]
    Accounting(#[from] AccountingError),
    #[error(transparent)]
    Repository(#[from] OperationsRepositoryError),
    #[error("cuenta no encontrada: {0}")]
    AccountMissing(String),
    #[error("la cuenta de contrapartida no tiene un tipo permitido")]
    InvalidCounterpartAccount,
}

pub struct OperationsService<R> {
    repository: R,
}

impl<R: OperationsRepository> OperationsService<R> {
    pub fn new(repository: R) -> Self {
        Self { repository }
    }

    pub fn create_customer(
        &self,
        command: PartyCommand,
    ) -> Result<Party, OperationsApplicationError> {
        validate_text(&command.name, "customer.name")?;
        Ok(self.repository.create_customer(command)?)
    }

    pub fn list_customers(
        &self,
        organization_id: &str,
    ) -> Result<Vec<Party>, OperationsApplicationError> {
        Ok(self.repository.list_customers(organization_id)?)
    }

    pub fn create_supplier(
        &self,
        command: PartyCommand,
    ) -> Result<Party, OperationsApplicationError> {
        validate_text(&command.name, "supplier.name")?;
        Ok(self.repository.create_supplier(command)?)
    }

    pub fn list_suppliers(
        &self,
        organization_id: &str,
    ) -> Result<Vec<Party>, OperationsApplicationError> {
        Ok(self.repository.list_suppliers(organization_id)?)
    }

    pub fn record_operation(
        &self,
        command: RecordOperationCommand,
    ) -> Result<OperationRecord, OperationsApplicationError> {
        validate_positive(command.amount_minor)?;
        validate_tax(command.tax_minor, command.tax_account_id.as_deref())?;
        validate_text(&command.concept, "operation.concept")?;
        let date = AccountingDate::parse(command.date.clone())?;
        let currency = self
            .repository
            .organization_base_currency(&command.organization_id)?;

        let mut ids = vec![
            command.primary_account_id.clone(),
            command.settlement_account_id.clone(),
        ];
        if let Some(id) = &command.tax_account_id {
            ids.push(id.clone());
        }
        let accounts = self
            .repository
            .load_accounts(&command.organization_id, &ids)?;
        let map = account_map(&accounts);
        let primary = get_account(&map, &command.primary_account_id)?;
        let settlement = get_account(&map, &command.settlement_account_id)?;
        ensure_available(primary)?;
        ensure_available(settlement)?;

        let expected_primary = match command.kind {
            OperationKind::Income => AccountType::Income,
            OperationKind::Cost => AccountType::Cost,
            OperationKind::Expense => AccountType::Expense,
        };
        ensure_type(primary, expected_primary)?;
        match command.kind {
            OperationKind::Income => ensure_type(settlement, AccountType::Asset)?,
            OperationKind::Cost | OperationKind::Expense => {
                if !matches!(
                    settlement.account_type,
                    AccountType::Asset | AccountType::Liability
                ) {
                    return Err(OperationsApplicationError::InvalidCounterpartAccount);
                }
            }
        }
        if let Some(tax_id) = &command.tax_account_id {
            let tax = get_account(&map, tax_id)?;
            ensure_available(tax)?;
            match command.kind {
                OperationKind::Income => ensure_type(tax, AccountType::Liability)?,
                OperationKind::Cost | OperationKind::Expense => {
                    ensure_type(tax, AccountType::Asset)?
                }
            }
        }

        let total = command
            .amount_minor
            .checked_add(command.tax_minor)
            .ok_or(AccountingError::AmountOverflow)?;
        let mut postings = Vec::new();
        match command.kind {
            OperationKind::Income => {
                postings.push((
                    command.settlement_account_id.clone(),
                    total,
                    0,
                    Some("Cobro/entrada".to_owned()),
                ));
                postings.push((
                    command.primary_account_id.clone(),
                    0,
                    command.amount_minor,
                    Some("Ingreso".to_owned()),
                ));
                if command.tax_minor > 0 {
                    postings.push((
                        command.tax_account_id.clone().unwrap(),
                        0,
                        command.tax_minor,
                        Some("Impuesto generado".to_owned()),
                    ));
                }
            }
            OperationKind::Cost | OperationKind::Expense => {
                postings.push((
                    command.primary_account_id.clone(),
                    command.amount_minor,
                    0,
                    Some("Costo/gasto".to_owned()),
                ));
                if command.tax_minor > 0 {
                    postings.push((
                        command.tax_account_id.clone().unwrap(),
                        command.tax_minor,
                        0,
                        Some("Impuesto acreditable".to_owned()),
                    ));
                }
                postings.push((
                    command.settlement_account_id.clone(),
                    0,
                    total,
                    Some("Pago/obligación".to_owned()),
                ));
            }
        }
        let period = self
            .repository
            .find_period_for_date(&command.organization_id, date.as_str())?;
        let entry = self.build_entry(
            &command.organization_id,
            &command.created_by,
            date.clone(),
            &command.concept,
            &currency,
            period,
            &accounts,
            postings,
        )?;
        let operation = OperationRecord {
            id: self.repository.new_id("op")?,
            organization_id: command.organization_id,
            kind: command.kind,
            date,
            counterparty_name: command.counterparty_name,
            concept: command.concept,
            amount_minor: command.amount_minor,
            tax_minor: command.tax_minor,
            total_minor: total,
            currency_code: currency,
            primary_account_id: command.primary_account_id,
            settlement_account_id: command.settlement_account_id,
            tax_account_id: command.tax_account_id,
            journal_entry_id: entry.id.clone(),
            document_reference: command.document_reference,
            notes: command.notes,
            created_by: command.created_by,
        };
        operation.validate()?;
        Ok(self.repository.commit_operation(&operation, &entry)?)
    }

    pub fn list_operations(
        &self,
        organization_id: &str,
    ) -> Result<Vec<OperationRecord>, OperationsApplicationError> {
        Ok(self.repository.list_operations(organization_id)?)
    }

    pub fn register_asset(
        &self,
        command: RegisterAssetCommand,
    ) -> Result<AssetRecord, OperationsApplicationError> {
        let date = AccountingDate::parse(command.acquisition_date.clone())?;
        validate_positive(command.cost_minor)?;
        let currency = self
            .repository
            .organization_base_currency(&command.organization_id)?;
        let ids = vec![
            command.asset_account_id.clone(),
            command.accumulated_depreciation_account_id.clone(),
            command.settlement_account_id.clone(),
        ];
        let accounts = self
            .repository
            .load_accounts(&command.organization_id, &ids)?;
        let map = account_map(&accounts);
        let asset_account = get_account(&map, &command.asset_account_id)?;
        let accum = get_account(&map, &command.accumulated_depreciation_account_id)?;
        let settlement = get_account(&map, &command.settlement_account_id)?;
        ensure_available(asset_account)?;
        ensure_available(accum)?;
        ensure_available(settlement)?;
        ensure_type(asset_account, AccountType::Asset)?;
        ensure_type(accum, AccountType::Asset)?;
        if asset_account.normal_balance != NormalBalance::Debit
            || accum.normal_balance != NormalBalance::Credit
        {
            return Err(OperationsError::AccountTypeMismatch {
                account_id: command.accumulated_depreciation_account_id.clone(),
                expected: "asset contra-account",
            }
            .into());
        }
        if !matches!(
            settlement.account_type,
            AccountType::Asset | AccountType::Liability
        ) {
            return Err(OperationsApplicationError::InvalidCounterpartAccount);
        }
        let period = self
            .repository
            .find_period_for_date(&command.organization_id, date.as_str())?;
        let entry = self.build_entry(
            &command.organization_id,
            &command.created_by,
            date.clone(),
            &format!("Compra de activo: {}", command.description),
            &currency,
            period,
            &accounts,
            vec![
                (
                    command.asset_account_id.clone(),
                    command.cost_minor,
                    0,
                    None,
                ),
                (
                    command.settlement_account_id.clone(),
                    0,
                    command.cost_minor,
                    None,
                ),
            ],
        )?;
        let asset = AssetRecord {
            id: self.repository.new_id("asset")?,
            organization_id: command.organization_id,
            acquisition_date: date,
            description: command.description,
            cost_minor: command.cost_minor,
            residual_value_minor: command.residual_value_minor,
            useful_life_months: command.useful_life_months,
            depreciation_method: DepreciationMethod::StraightLine,
            asset_account_id: command.asset_account_id,
            accumulated_depreciation_account_id: command.accumulated_depreciation_account_id,
            settlement_account_id: command.settlement_account_id,
            acquisition_journal_entry_id: entry.id.clone(),
            document_reference: command.document_reference,
            notes: command.notes,
            created_by: command.created_by,
        };
        asset.validate()?;
        Ok(self.repository.commit_asset(&asset, &entry)?)
    }

    pub fn list_assets(
        &self,
        organization_id: &str,
    ) -> Result<Vec<AssetRecord>, OperationsApplicationError> {
        Ok(self.repository.list_assets(organization_id)?)
    }

    pub fn record_asset_depreciation(
        &self,
        command: RecordDepreciationCommand,
    ) -> Result<AssetDepreciationRecord, OperationsApplicationError> {
        let asset = self
            .repository
            .load_asset(&command.organization_id, &command.asset_id)?;
        let (posted_count, posted_minor) = self
            .repository
            .asset_depreciation_totals(&command.organization_id, &command.asset_id)?;
        let amount = asset.next_straight_line_amount(posted_count, posted_minor)?;
        let date = AccountingDate::parse(command.date.clone())?;
        if date < asset.acquisition_date {
            return Err(OperationsRepositoryError::new(
                "la depreciación no puede preceder a la adquisición",
            )
            .into());
        }
        let currency = self
            .repository
            .organization_base_currency(&command.organization_id)?;
        let ids = vec![
            command.depreciation_expense_account_id.clone(),
            asset.accumulated_depreciation_account_id.clone(),
        ];
        let accounts = self
            .repository
            .load_accounts(&command.organization_id, &ids)?;
        let map = account_map(&accounts);
        let expense = get_account(&map, &command.depreciation_expense_account_id)?;
        let accum = get_account(&map, &asset.accumulated_depreciation_account_id)?;
        ensure_available(expense)?;
        ensure_available(accum)?;
        ensure_type(expense, AccountType::Expense)?;
        ensure_type(accum, AccountType::Asset)?;
        let period = self
            .repository
            .find_period_for_date(&command.organization_id, date.as_str())?;
        let entry = self.build_entry(
            &command.organization_id,
            &command.created_by,
            date.clone(),
            &format!("Depreciación: {}", asset.description),
            &currency,
            period,
            &accounts,
            vec![
                (
                    command.depreciation_expense_account_id.clone(),
                    amount,
                    0,
                    None,
                ),
                (
                    asset.accumulated_depreciation_account_id.clone(),
                    0,
                    amount,
                    None,
                ),
            ],
        )?;
        let record = AssetDepreciationRecord {
            id: self.repository.new_id("dep")?,
            organization_id: command.organization_id,
            asset_id: command.asset_id,
            date,
            amount_minor: amount,
            depreciation_expense_account_id: command.depreciation_expense_account_id,
            journal_entry_id: entry.id.clone(),
            notes: command.notes,
            created_by: command.created_by,
        };
        Ok(self.repository.commit_asset_depreciation(&record, &entry)?)
    }

    pub fn register_liability(
        &self,
        command: RegisterLiabilityCommand,
    ) -> Result<LiabilityRecord, OperationsApplicationError> {
        validate_positive(command.principal_minor)?;
        validate_text(&command.description, "liability.description")?;
        let date = AccountingDate::parse(command.date.clone())?;
        let currency = self
            .repository
            .organization_base_currency(&command.organization_id)?;
        let ids = vec![
            command.liability_account_id.clone(),
            command.settlement_account_id.clone(),
        ];
        let accounts = self
            .repository
            .load_accounts(&command.organization_id, &ids)?;
        let map = account_map(&accounts);
        let liability_account = get_account(&map, &command.liability_account_id)?;
        let settlement = get_account(&map, &command.settlement_account_id)?;
        ensure_available(liability_account)?;
        ensure_available(settlement)?;
        ensure_type(liability_account, AccountType::Liability)?;
        ensure_type(settlement, AccountType::Asset)?;
        let period = self
            .repository
            .find_period_for_date(&command.organization_id, date.as_str())?;
        let entry = self.build_entry(
            &command.organization_id,
            &command.created_by,
            date.clone(),
            &command.description,
            &currency,
            period,
            &accounts,
            vec![
                (
                    command.settlement_account_id.clone(),
                    command.principal_minor,
                    0,
                    None,
                ),
                (
                    command.liability_account_id.clone(),
                    0,
                    command.principal_minor,
                    None,
                ),
            ],
        )?;
        let record = LiabilityRecord {
            id: self.repository.new_id("liab")?,
            organization_id: command.organization_id,
            liability_type: command.liability_type,
            date,
            lender: command.lender,
            description: command.description,
            principal_minor: command.principal_minor,
            liability_account_id: command.liability_account_id,
            settlement_account_id: command.settlement_account_id,
            journal_entry_id: entry.id.clone(),
            document_reference: command.document_reference,
            notes: command.notes,
            created_by: command.created_by,
        };
        Ok(self.repository.commit_liability(&record, &entry)?)
    }

    pub fn list_liabilities(
        &self,
        organization_id: &str,
    ) -> Result<Vec<LiabilityRecord>, OperationsApplicationError> {
        Ok(self.repository.list_liabilities(organization_id)?)
    }

    pub fn record_equity_movement(
        &self,
        command: RecordEquityMovementCommand,
    ) -> Result<EquityMovementRecord, OperationsApplicationError> {
        validate_positive(command.amount_minor)?;
        validate_text(&command.description, "equity.description")?;
        let date = AccountingDate::parse(command.date.clone())?;
        let currency = self
            .repository
            .organization_base_currency(&command.organization_id)?;
        let ids = vec![
            command.equity_account_id.clone(),
            command.counterpart_account_id.clone(),
        ];
        let accounts = self
            .repository
            .load_accounts(&command.organization_id, &ids)?;
        let map = account_map(&accounts);
        let equity = get_account(&map, &command.equity_account_id)?;
        let counterpart = get_account(&map, &command.counterpart_account_id)?;
        ensure_available(equity)?;
        ensure_available(counterpart)?;
        ensure_type(equity, AccountType::Equity)?;
        match command.movement_type {
            EquityMovementType::Contribution
            | EquityMovementType::Capital
            | EquityMovementType::Withdrawal => ensure_type(counterpart, AccountType::Asset)?,
            EquityMovementType::ProfitAllocation => ensure_type(counterpart, AccountType::Equity)?,
        }
        let postings = match command.movement_type {
            EquityMovementType::Withdrawal => vec![
                (
                    command.equity_account_id.clone(),
                    command.amount_minor,
                    0,
                    None,
                ),
                (
                    command.counterpart_account_id.clone(),
                    0,
                    command.amount_minor,
                    None,
                ),
            ],
            _ => vec![
                (
                    command.counterpart_account_id.clone(),
                    command.amount_minor,
                    0,
                    None,
                ),
                (
                    command.equity_account_id.clone(),
                    0,
                    command.amount_minor,
                    None,
                ),
            ],
        };
        let period = self
            .repository
            .find_period_for_date(&command.organization_id, date.as_str())?;
        let entry = self.build_entry(
            &command.organization_id,
            &command.created_by,
            date.clone(),
            &command.description,
            &currency,
            period,
            &accounts,
            postings,
        )?;
        let record = EquityMovementRecord {
            id: self.repository.new_id("eq")?,
            organization_id: command.organization_id,
            movement_type: command.movement_type,
            date,
            description: command.description,
            amount_minor: command.amount_minor,
            equity_account_id: command.equity_account_id,
            counterpart_account_id: command.counterpart_account_id,
            journal_entry_id: entry.id.clone(),
            document_reference: command.document_reference,
            notes: command.notes,
            created_by: command.created_by,
        };
        Ok(self.repository.commit_equity_movement(&record, &entry)?)
    }

    pub fn list_equity_movements(
        &self,
        organization_id: &str,
    ) -> Result<Vec<EquityMovementRecord>, OperationsApplicationError> {
        Ok(self.repository.list_equity_movements(organization_id)?)
    }

    pub fn create_receivable(
        &self,
        command: CreateReceivableCommand,
    ) -> Result<OpenItemRecord, OperationsApplicationError> {
        validate_positive(command.amount_minor)?;
        validate_tax(
            command.tax_minor,
            command.tax_liability_account_id.as_deref(),
        )?;
        validate_text(&command.concept, "receivable.concept")?;
        let issue = AccountingDate::parse(command.issue_date.clone())?;
        let due = AccountingDate::parse(command.due_date.clone())?;
        if due < issue {
            return Err(OperationsError::DueDateBeforeIssueDate.into());
        }
        let currency = self
            .repository
            .organization_base_currency(&command.organization_id)?;
        let mut ids = vec![
            command.receivable_account_id.clone(),
            command.income_account_id.clone(),
        ];
        if let Some(id) = &command.tax_liability_account_id {
            ids.push(id.clone());
        }
        let accounts = self
            .repository
            .load_accounts(&command.organization_id, &ids)?;
        let map = account_map(&accounts);
        ensure_type(
            get_account(&map, &command.receivable_account_id)?,
            AccountType::Asset,
        )?;
        ensure_type(
            get_account(&map, &command.income_account_id)?,
            AccountType::Income,
        )?;
        if let Some(id) = &command.tax_liability_account_id {
            ensure_type(get_account(&map, id)?, AccountType::Liability)?;
        }
        for account in &accounts {
            ensure_available(account)?;
        }
        let total = command
            .amount_minor
            .checked_add(command.tax_minor)
            .ok_or(AccountingError::AmountOverflow)?;
        let mut postings = vec![
            (command.receivable_account_id.clone(), total, 0, None),
            (
                command.income_account_id.clone(),
                0,
                command.amount_minor,
                None,
            ),
        ];
        if command.tax_minor > 0 {
            postings.push((
                command.tax_liability_account_id.clone().unwrap(),
                0,
                command.tax_minor,
                None,
            ));
        }
        let period = self
            .repository
            .find_period_for_date(&command.organization_id, issue.as_str())?;
        let entry = self.build_entry(
            &command.organization_id,
            &command.created_by,
            issue.clone(),
            &command.concept,
            &currency,
            period,
            &accounts,
            postings,
        )?;
        let draft = ReceivableDraft {
            id: self.repository.new_id("ar")?,
            organization_id: command.organization_id,
            customer_id: command.customer_id,
            document_reference: command.document_reference,
            issue_date: command.issue_date,
            due_date: command.due_date,
            concept: command.concept,
            amount_minor: command.amount_minor,
            tax_minor: command.tax_minor,
            receivable_account_id: command.receivable_account_id,
            income_account_id: command.income_account_id,
            tax_liability_account_id: command.tax_liability_account_id,
            notes: command.notes,
            created_by: command.created_by,
        };
        Ok(self.repository.commit_receivable(&draft, &entry)?)
    }

    pub fn list_receivables(
        &self,
        organization_id: &str,
    ) -> Result<Vec<OpenItemRecord>, OperationsApplicationError> {
        Ok(self.repository.list_receivables(organization_id)?)
    }

    pub fn record_receivable_payment(
        &self,
        command: RecordReceivablePaymentCommand,
    ) -> Result<OpenItemRecord, OperationsApplicationError> {
        validate_positive(command.amount_minor)?;
        let item = self
            .repository
            .load_receivable(&command.organization_id, &command.receivable_id)?;
        if command.amount_minor > item.pending_minor {
            return Err(OperationsError::PaymentExceedsOpenBalance.into());
        }
        let date = AccountingDate::parse(command.payment_date.clone())?;
        let currency = self
            .repository
            .organization_base_currency(&command.organization_id)?;
        let receivable_account_id = self
            .repository
            .receivable_account_id(&command.organization_id, &command.receivable_id)?;
        let ids = vec![
            receivable_account_id.clone(),
            command.settlement_account_id.clone(),
        ];
        let accounts = self
            .repository
            .load_accounts(&command.organization_id, &ids)?;
        let map = account_map(&accounts);
        ensure_type(
            get_account(&map, &receivable_account_id)?,
            AccountType::Asset,
        )?;
        ensure_type(
            get_account(&map, &command.settlement_account_id)?,
            AccountType::Asset,
        )?;
        for account in &accounts {
            ensure_available(account)?;
        }
        let period = self
            .repository
            .find_period_for_date(&command.organization_id, date.as_str())?;
        let entry = self.build_entry(
            &command.organization_id,
            &command.created_by,
            date,
            &format!("Cobro: {}", item.concept),
            &currency,
            period,
            &accounts,
            vec![
                (
                    command.settlement_account_id.clone(),
                    command.amount_minor,
                    0,
                    None,
                ),
                (receivable_account_id, 0, command.amount_minor, None),
            ],
        )?;
        Ok(self.repository.commit_receivable_payment(
            &self.repository.new_id("arp")?,
            &item,
            &command.payment_date,
            command.amount_minor,
            &command.settlement_account_id,
            command.reference.as_deref(),
            command.notes.as_deref(),
            &command.created_by,
            &entry,
        )?)
    }

    pub fn create_payable(
        &self,
        command: CreatePayableCommand,
    ) -> Result<OpenItemRecord, OperationsApplicationError> {
        validate_positive(command.amount_minor)?;
        validate_tax(command.tax_minor, command.tax_asset_account_id.as_deref())?;
        validate_text(&command.concept, "payable.concept")?;
        let issue = AccountingDate::parse(command.issue_date.clone())?;
        let due = AccountingDate::parse(command.due_date.clone())?;
        if due < issue {
            return Err(OperationsError::DueDateBeforeIssueDate.into());
        }
        let currency = self
            .repository
            .organization_base_currency(&command.organization_id)?;
        let mut ids = vec![
            command.payable_account_id.clone(),
            command.source_account_id.clone(),
        ];
        if let Some(id) = &command.tax_asset_account_id {
            ids.push(id.clone());
        }
        let accounts = self
            .repository
            .load_accounts(&command.organization_id, &ids)?;
        let map = account_map(&accounts);
        ensure_type(
            get_account(&map, &command.payable_account_id)?,
            AccountType::Liability,
        )?;
        let expected = match command.source_kind {
            ledgeria_operations_domain::PayableSourceKind::Cost => AccountType::Cost,
            ledgeria_operations_domain::PayableSourceKind::Expense => AccountType::Expense,
            ledgeria_operations_domain::PayableSourceKind::Asset => AccountType::Asset,
        };
        ensure_type(get_account(&map, &command.source_account_id)?, expected)?;
        if let Some(id) = &command.tax_asset_account_id {
            ensure_type(get_account(&map, id)?, AccountType::Asset)?;
        }
        for account in &accounts {
            ensure_available(account)?;
        }
        let total = command
            .amount_minor
            .checked_add(command.tax_minor)
            .ok_or(AccountingError::AmountOverflow)?;
        let mut postings = vec![(
            command.source_account_id.clone(),
            command.amount_minor,
            0,
            None,
        )];
        if command.tax_minor > 0 {
            postings.push((
                command.tax_asset_account_id.clone().unwrap(),
                command.tax_minor,
                0,
                None,
            ));
        }
        postings.push((command.payable_account_id.clone(), 0, total, None));
        let period = self
            .repository
            .find_period_for_date(&command.organization_id, issue.as_str())?;
        let entry = self.build_entry(
            &command.organization_id,
            &command.created_by,
            issue.clone(),
            &command.concept,
            &currency,
            period,
            &accounts,
            postings,
        )?;
        let draft = PayableDraft {
            id: self.repository.new_id("ap")?,
            organization_id: command.organization_id,
            supplier_id: command.supplier_id,
            document_reference: command.document_reference,
            issue_date: command.issue_date,
            due_date: command.due_date,
            concept: command.concept,
            source_kind: command.source_kind,
            amount_minor: command.amount_minor,
            tax_minor: command.tax_minor,
            payable_account_id: command.payable_account_id,
            source_account_id: command.source_account_id,
            tax_asset_account_id: command.tax_asset_account_id,
            notes: command.notes,
            created_by: command.created_by,
        };
        Ok(self.repository.commit_payable(&draft, &entry)?)
    }

    pub fn list_payables(
        &self,
        organization_id: &str,
    ) -> Result<Vec<OpenItemRecord>, OperationsApplicationError> {
        Ok(self.repository.list_payables(organization_id)?)
    }

    pub fn record_payable_payment(
        &self,
        command: RecordPayablePaymentCommand,
    ) -> Result<OpenItemRecord, OperationsApplicationError> {
        validate_positive(command.amount_minor)?;
        let item = self
            .repository
            .load_payable(&command.organization_id, &command.payable_id)?;
        if command.amount_minor > item.pending_minor {
            return Err(OperationsError::PaymentExceedsOpenBalance.into());
        }
        let date = AccountingDate::parse(command.payment_date.clone())?;
        let currency = self
            .repository
            .organization_base_currency(&command.organization_id)?;
        let payable_account_id = self
            .repository
            .payable_account_id(&command.organization_id, &command.payable_id)?;
        let ids = vec![
            payable_account_id.clone(),
            command.settlement_account_id.clone(),
        ];
        let accounts = self
            .repository
            .load_accounts(&command.organization_id, &ids)?;
        let map = account_map(&accounts);
        ensure_type(
            get_account(&map, &payable_account_id)?,
            AccountType::Liability,
        )?;
        ensure_type(
            get_account(&map, &command.settlement_account_id)?,
            AccountType::Asset,
        )?;
        for account in &accounts {
            ensure_available(account)?;
        }
        let period = self
            .repository
            .find_period_for_date(&command.organization_id, date.as_str())?;
        let entry = self.build_entry(
            &command.organization_id,
            &command.created_by,
            date,
            &format!("Pago: {}", item.concept),
            &currency,
            period,
            &accounts,
            vec![
                (payable_account_id, command.amount_minor, 0, None),
                (
                    command.settlement_account_id.clone(),
                    0,
                    command.amount_minor,
                    None,
                ),
            ],
        )?;
        Ok(self.repository.commit_payable_payment(
            &self.repository.new_id("app")?,
            &item,
            &command.payment_date,
            command.amount_minor,
            &command.settlement_account_id,
            command.reference.as_deref(),
            command.notes.as_deref(),
            &command.created_by,
            &entry,
        )?)
    }

    #[allow(clippy::too_many_arguments)]
    fn build_entry(
        &self,
        organization_id: &str,
        created_by: &str,
        date: AccountingDate,
        description: &str,
        currency: &str,
        period: AccountingPeriod,
        accounts: &[Account],
        postings: Vec<(String, i64, i64, Option<String>)>,
    ) -> Result<JournalEntry, OperationsApplicationError> {
        let mut lines = Vec::with_capacity(postings.len());
        for (account_id, debit_minor, credit_minor, line_description) in postings {
            lines.push(JournalEntryLine {
                id: self.repository.new_id("jel")?,
                account_id,
                description: line_description,
                debit_minor,
                credit_minor,
                currency_code: currency.to_owned(),
            });
        }
        let entry = JournalEntry {
            id: self.repository.new_id("je")?,
            organization_id: organization_id.to_owned(),
            period_id: period.id.clone(),
            entry_number: None,
            date,
            description: description.trim().to_owned(),
            kind: EntryKind::Ordinary,
            status: EntryStatus::Draft,
            base_currency: currency.to_owned(),
            reversal_of_entry_id: None,
            created_by: created_by.to_owned(),
            lines,
        };
        entry.validate_for_posting(&period, accounts)?;
        Ok(entry)
    }
}

fn account_map(accounts: &[Account]) -> HashMap<&str, &Account> {
    accounts.iter().map(|a| (a.id.as_str(), a)).collect()
}
fn get_account<'a>(
    map: &HashMap<&str, &'a Account>,
    id: &str,
) -> Result<&'a Account, OperationsApplicationError> {
    map.get(id)
        .copied()
        .ok_or_else(|| OperationsApplicationError::AccountMissing(id.to_owned()))
}
fn ensure_available(account: &Account) -> Result<(), OperationsApplicationError> {
    if account.is_active && account.is_postable {
        Ok(())
    } else {
        Err(OperationsError::AccountUnavailable(account.id.clone()).into())
    }
}
fn ensure_type(account: &Account, expected: AccountType) -> Result<(), OperationsApplicationError> {
    if account.account_type == expected {
        Ok(())
    } else {
        Err(OperationsError::AccountTypeMismatch {
            account_id: account.id.clone(),
            expected: expected.as_str(),
        }
        .into())
    }
}
