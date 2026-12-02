mod licensing;
mod smoke;
pub use smoke::run_smoke_test;

use std::path::PathBuf;

use ledgeria_accounting_application::{
    AccountingService, ChangePeriodStatusCommand, CreateAccountCommand, CreateJournalEntryCommand,
    CreatePeriodCommand, LedgerQuery, ReportRange, ReverseJournalEntryCommand,
    UpdateAccountCommand,
};
use ledgeria_accounting_domain::{
    Account, AccountingPeriod, GeneralLedgerReport, JournalEntry, TrialBalanceRow,
};
use ledgeria_banking_application::{
    BankImportPreview, BankingService, ConfirmBankImportCommand, CreateBankAccountCommand,
    CreateManualBankTransactionCommand, MatchBankTransactionCommand, StageBankImportCommand,
    StartReconciliationCommand,
};
use ledgeria_banking_domain::{
    BankAccount, BankAccountSummary, BankTransaction, MatchCandidate, Reconciliation,
};
use ledgeria_exporting_application::ExportService;
use ledgeria_exporting_domain::{ExportFormat, ExportResult};
use ledgeria_fiscal_application::FiscalService;
use ledgeria_fiscal_domain::{
    FiscalObligation, FiscalProfile, ItbmsPreparation, TaxAccountMapping, TaxPreparation,
};
use ledgeria_importing_application::{ImportingService, PreparedAccountingImport};
use ledgeria_importing_domain::{
    AccountingImportFileInspection, AccountingImportMapping, AccountingImportSourceType,
    BankColumnMapping, ImportFileInspection,
};
use ledgeria_operations_application::{
    CreatePayableCommand, CreateReceivableCommand, OperationsService, PartyCommand,
    RecordDepreciationCommand, RecordEquityMovementCommand, RecordOperationCommand,
    RecordPayablePaymentCommand, RecordReceivablePaymentCommand, RegisterAssetCommand,
    RegisterLiabilityCommand,
};
use ledgeria_operations_domain::{
    AssetDepreciationRecord, AssetRecord, EquityMovementRecord, LiabilityRecord, OpenItemRecord,
    OperationRecord, Party,
};
use ledgeria_persistence_sqlite::{
    AccountingImportConfirmation, AccountingImportStaging, Database, LocalWorkspace,
    SqliteAccountingImportRepository, SqliteAccountingRepository, SqliteBankingRepository,
    SqliteFiscalRepository, SqliteOperationsRepository, SqliteReliabilityRepository,
    SqliteReportingRepository, StageAccountingImportCommand,
};
use ledgeria_reliability_application::ReliabilityService;
use ledgeria_reliability_domain::{AuditEvent, BackupRecord, DocumentRecord};
use ledgeria_reporting_application::{ReportRange as ReportingRange, ReportingService};
use ledgeria_reporting_domain::{
    CashFlowRole, CashFlowStatement, EquityStatement, FinancialReportBundle, IncomeStatement,
    StatementOfFinancialPosition,
};
use ledgeria_shared_kernel::APP_NAME;
use serde::{Deserialize, Serialize};
use tauri::{Manager, State};

#[derive(Clone)]
struct AppState {
    database_path: PathBuf,
    document_root: PathBuf,
    license_state_path: PathBuf,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct FoundationStatus {
    status: &'static str,
    schema_version: i64,
    app_version: &'static str,
    accounting_engine: &'static str,
    operations_engine: &'static str,
    banking_engine: &'static str,
    importing_engine: &'static str,
    reporting_engine: &'static str,
    fiscal_engine: &'static str,
    reliability_engine: &'static str,
}

fn open_database(state: &State<'_, AppState>) -> Result<Database, String> {
    Database::open(&state.database_path).map_err(|error| error.to_string())
}

fn accounting_service(
    state: &State<'_, AppState>,
) -> AccountingService<SqliteAccountingRepository> {
    AccountingService::new(SqliteAccountingRepository::new(state.database_path.clone()))
}

fn operations_service(
    state: &State<'_, AppState>,
) -> OperationsService<SqliteOperationsRepository> {
    OperationsService::new(SqliteOperationsRepository::new(state.database_path.clone()))
}

fn banking_service(state: &State<'_, AppState>) -> BankingService<SqliteBankingRepository> {
    BankingService::new(SqliteBankingRepository::new(state.database_path.clone()))
}

fn reporting_service(state: &State<'_, AppState>) -> ReportingService<SqliteReportingRepository> {
    ReportingService::new(SqliteReportingRepository::new(state.database_path.clone()))
}

fn fiscal_service(
    state: &State<'_, AppState>,
) -> Result<FiscalService<SqliteFiscalRepository>, String> {
    FiscalService::new(SqliteFiscalRepository::new(state.database_path.clone()))
        .map_err(|e| e.to_string())
}

fn reliability_service(
    state: &State<'_, AppState>,
) -> ReliabilityService<SqliteReliabilityRepository> {
    ReliabilityService::new(
        SqliteReliabilityRepository::new(state.database_path.clone()),
        state.document_root.clone(),
    )
}

#[tauri::command]
fn get_access_status(state: State<'_, AppState>) -> licensing::AccessStatus {
    licensing::access_status(&state.license_state_path)
}

#[tauri::command]
async fn request_trial_code(email: String) -> Result<licensing::RequestCodeResult, String> {
    licensing::request_trial_code(&email).await
}

#[tauri::command]
async fn start_trial_access(
    verification_id: String,
    email: String,
    code: String,
    state: State<'_, AppState>,
) -> Result<licensing::AccessStatus, String> {
    let state_path = state.license_state_path.clone();
    licensing::start_trial(&state_path, &verification_id, &email, &code).await
}

#[tauri::command]
async fn refresh_trial_access(
    state: State<'_, AppState>,
) -> Result<licensing::AccessStatus, String> {
    let state_path = state.license_state_path.clone();
    licensing::refresh_trial(&state_path).await
}

#[tauri::command]
async fn activate_paid_license(
    email: String,
    license_key: String,
    device_name: Option<String>,
    state: State<'_, AppState>,
) -> Result<licensing::PaidActivationResult, String> {
    let state_path = state.license_state_path.clone();
    licensing::activate_paid_license(&state_path, &email, &license_key, device_name.as_deref())
        .await
}

#[tauri::command]
async fn validate_paid_license(
    state: State<'_, AppState>,
) -> Result<licensing::AccessStatus, String> {
    let state_path = state.license_state_path.clone();
    licensing::validate_paid_license(&state_path).await
}

#[tauri::command]
async fn deactivate_current_paid_license(
    state: State<'_, AppState>,
) -> Result<licensing::AccessStatus, String> {
    let state_path = state.license_state_path.clone();
    licensing::deactivate_current_paid_license(&state_path).await
}

#[tauri::command]
async fn create_purchase_checkout(email: Option<String>) -> Result<String, String> {
    licensing::create_purchase_checkout(email.as_deref()).await
}

#[tauri::command]
async fn create_extra_device_checkout(
    email: String,
    license_key: String,
) -> Result<String, String> {
    licensing::create_extra_device_checkout(&email, &license_key).await
}

#[tauri::command]
fn open_checkout_url(url: String) -> Result<(), String> {
    licensing::open_external_url(&url)
}

#[tauri::command]
async fn request_license_management_code(
    email: String,
    license_key: String,
) -> Result<licensing::RequestCodeResult, String> {
    licensing::request_license_management_code(&email, &license_key).await
}

#[tauri::command]
async fn verify_license_management_code(
    verification_id: String,
    email: String,
    code: String,
) -> Result<licensing::ManagementSessionResult, String> {
    licensing::verify_license_management_code(&verification_id, &email, &code).await
}

#[tauri::command]
async fn list_managed_license_devices(
    session: String,
) -> Result<Vec<licensing::DeviceSummary>, String> {
    licensing::list_managed_devices(&session).await
}

#[tauri::command]
async fn deactivate_managed_license_device(
    session: String,
    device_id: String,
) -> Result<Vec<licensing::DeviceSummary>, String> {
    licensing::deactivate_managed_device(&session, &device_id).await
}

#[tauri::command]
fn get_foundation_status(state: State<'_, AppState>) -> Result<FoundationStatus, String> {
    let database = open_database(&state)?;
    let schema_version = database
        .schema_version()
        .map_err(|error| error.to_string())?;

    Ok(FoundationStatus {
        status: "ready",
        schema_version,
        app_version: env!("CARGO_PKG_VERSION"),
        accounting_engine: "phase_2",
        operations_engine: "phase_3",
        banking_engine: "phase_4",
        importing_engine: "phase_4",
        reporting_engine: "phase_5",
        fiscal_engine: "phase_6",
        reliability_engine: "phase_7",
    })
}

#[tauri::command]
fn get_local_workspace(state: State<'_, AppState>) -> Result<Option<LocalWorkspace>, String> {
    open_database(&state)?
        .local_workspace()
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn create_local_workspace(
    legal_name: String,
    state: State<'_, AppState>,
) -> Result<LocalWorkspace, String> {
    let mut database = open_database(&state)?;
    database
        .create_local_workspace(&legal_name)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn list_accounts(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<Account>, String> {
    accounting_service(&state)
        .list_accounts(&organization_id)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn create_account(
    command: CreateAccountCommand,
    state: State<'_, AppState>,
) -> Result<Account, String> {
    accounting_service(&state)
        .create_account(command)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn initialize_default_chart(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<Account>, String> {
    accounting_service(&state)
        .initialize_default_chart(&organization_id)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn update_account(
    command: UpdateAccountCommand,
    state: State<'_, AppState>,
) -> Result<Account, String> {
    accounting_service(&state)
        .update_account(command)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn list_accounting_periods(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<AccountingPeriod>, String> {
    accounting_service(&state)
        .list_periods(&organization_id)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn create_accounting_period(
    command: CreatePeriodCommand,
    state: State<'_, AppState>,
) -> Result<AccountingPeriod, String> {
    accounting_service(&state)
        .create_period(command)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn change_accounting_period_status(
    command: ChangePeriodStatusCommand,
    state: State<'_, AppState>,
) -> Result<AccountingPeriod, String> {
    accounting_service(&state)
        .change_period_status(command)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn create_journal_entry(
    command: CreateJournalEntryCommand,
    state: State<'_, AppState>,
) -> Result<JournalEntry, String> {
    accounting_service(&state)
        .create_journal_entry(command)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn list_draft_journal_entries(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<JournalEntry>, String> {
    accounting_service(&state)
        .list_drafts(&organization_id)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn post_journal_entry(
    organization_id: String,
    entry_id: String,
    state: State<'_, AppState>,
) -> Result<JournalEntry, String> {
    accounting_service(&state)
        .post_journal_entry(&organization_id, &entry_id)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn delete_draft_journal_entry(
    organization_id: String,
    entry_id: String,
    state: State<'_, AppState>,
) -> Result<(), String> {
    accounting_service(&state)
        .delete_draft(&organization_id, &entry_id)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn reverse_journal_entry(
    command: ReverseJournalEntryCommand,
    state: State<'_, AppState>,
) -> Result<JournalEntry, String> {
    accounting_service(&state)
        .reverse_journal_entry(command)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn list_journal(
    range: ReportRange,
    state: State<'_, AppState>,
) -> Result<Vec<JournalEntry>, String> {
    accounting_service(&state)
        .list_journal(&range)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn get_trial_balance(
    range: ReportRange,
    state: State<'_, AppState>,
) -> Result<Vec<TrialBalanceRow>, String> {
    accounting_service(&state)
        .trial_balance(&range)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn get_general_ledger(
    query: LedgerQuery,
    state: State<'_, AppState>,
) -> Result<GeneralLedgerReport, String> {
    accounting_service(&state)
        .general_ledger(&query)
        .map_err(|error| error.to_string())
}

#[tauri::command]
fn create_customer(command: PartyCommand, state: State<'_, AppState>) -> Result<Party, String> {
    operations_service(&state)
        .create_customer(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_customers(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<Party>, String> {
    operations_service(&state)
        .list_customers(&organization_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn create_supplier(command: PartyCommand, state: State<'_, AppState>) -> Result<Party, String> {
    operations_service(&state)
        .create_supplier(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_suppliers(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<Party>, String> {
    operations_service(&state)
        .list_suppliers(&organization_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn record_operation(
    command: RecordOperationCommand,
    state: State<'_, AppState>,
) -> Result<OperationRecord, String> {
    operations_service(&state)
        .record_operation(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_operations(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<OperationRecord>, String> {
    operations_service(&state)
        .list_operations(&organization_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn register_asset(
    command: RegisterAssetCommand,
    state: State<'_, AppState>,
) -> Result<AssetRecord, String> {
    operations_service(&state)
        .register_asset(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_assets(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<AssetRecord>, String> {
    operations_service(&state)
        .list_assets(&organization_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn record_asset_depreciation(
    command: RecordDepreciationCommand,
    state: State<'_, AppState>,
) -> Result<AssetDepreciationRecord, String> {
    operations_service(&state)
        .record_asset_depreciation(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn register_liability(
    command: RegisterLiabilityCommand,
    state: State<'_, AppState>,
) -> Result<LiabilityRecord, String> {
    operations_service(&state)
        .register_liability(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_liabilities(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<LiabilityRecord>, String> {
    operations_service(&state)
        .list_liabilities(&organization_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn record_equity_movement(
    command: RecordEquityMovementCommand,
    state: State<'_, AppState>,
) -> Result<EquityMovementRecord, String> {
    operations_service(&state)
        .record_equity_movement(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_equity_movements(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<EquityMovementRecord>, String> {
    operations_service(&state)
        .list_equity_movements(&organization_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn create_receivable(
    command: CreateReceivableCommand,
    state: State<'_, AppState>,
) -> Result<OpenItemRecord, String> {
    operations_service(&state)
        .create_receivable(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_receivables(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<OpenItemRecord>, String> {
    operations_service(&state)
        .list_receivables(&organization_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn record_receivable_payment(
    command: RecordReceivablePaymentCommand,
    state: State<'_, AppState>,
) -> Result<OpenItemRecord, String> {
    operations_service(&state)
        .record_receivable_payment(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn create_payable(
    command: CreatePayableCommand,
    state: State<'_, AppState>,
) -> Result<OpenItemRecord, String> {
    operations_service(&state)
        .create_payable(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_payables(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<OpenItemRecord>, String> {
    operations_service(&state)
        .list_payables(&organization_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn record_payable_payment(
    command: RecordPayablePaymentCommand,
    state: State<'_, AppState>,
) -> Result<OpenItemRecord, String> {
    operations_service(&state)
        .record_payable_payment(command)
        .map_err(|e| e.to_string())
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct PreviewBankImportFileCommand {
    organization_id: String,
    bank_account_id: String,
    file_path: String,
    sheet_name: Option<String>,
    mapping: BankColumnMapping,
    created_by: String,
}

#[tauri::command]
fn create_bank_account(
    command: CreateBankAccountCommand,
    state: State<'_, AppState>,
) -> Result<BankAccount, String> {
    banking_service(&state)
        .create_bank_account(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_bank_accounts(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<BankAccount>, String> {
    banking_service(&state)
        .list_bank_accounts(&organization_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn get_bank_account_summary(
    organization_id: String,
    bank_account_id: String,
    state: State<'_, AppState>,
) -> Result<BankAccountSummary, String> {
    banking_service(&state)
        .account_summary(&organization_id, &bank_account_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn create_manual_bank_transaction(
    command: CreateManualBankTransactionCommand,
    state: State<'_, AppState>,
) -> Result<BankTransaction, String> {
    banking_service(&state)
        .create_manual_transaction(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_bank_transactions(
    organization_id: String,
    bank_account_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<BankTransaction>, String> {
    banking_service(&state)
        .list_transactions(&organization_id, &bank_account_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn inspect_bank_import_file(
    file_path: String,
    sheet_name: Option<String>,
) -> Result<ImportFileInspection, String> {
    ImportingService
        .inspect(&file_path, sheet_name.as_deref())
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn inspect_accounting_import_file(
    file_path: String,
    sheet_name: Option<String>,
    source_type: AccountingImportSourceType,
) -> Result<AccountingImportFileInspection, String> {
    ImportingService
        .suggest_accounting_mapping(&file_path, sheet_name.as_deref(), source_type)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn preview_accounting_import(
    file_path: String,
    sheet_name: Option<String>,
    source_type: AccountingImportSourceType,
    mapping: AccountingImportMapping,
) -> Result<PreparedAccountingImport, String> {
    ImportingService
        .prepare_accounting_import(&file_path, sheet_name.as_deref(), source_type, &mapping)
        .map_err(|error| error.to_string())
}

// Tauri commands expose each input as a named invoke argument; keep this boundary explicit.
#[allow(clippy::too_many_arguments)]
#[tauri::command]
fn stage_accounting_import(
    file_path: String,
    sheet_name: Option<String>,
    source_type: AccountingImportSourceType,
    mapping: AccountingImportMapping,
    organization_id: String,
    created_by: String,
    expected_source_file_hash: String,
    state: State<'_, AppState>,
) -> Result<AccountingImportStaging, String> {
    let prepared = ImportingService
        .prepare_accounting_import(&file_path, sheet_name.as_deref(), source_type, &mapping)
        .map_err(|error| error.to_string())?;
    if !prepared
        .source_file_hash
        .eq_ignore_ascii_case(&expected_source_file_hash)
    {
        return Err("el archivo cambió desde que se generó la vista previa; vuelve a generar la vista previa antes de guardar".to_owned());
    }
    let mapping_json = serde_json::to_string(&mapping).map_err(|error| error.to_string())?;
    SqliteAccountingImportRepository::new(state.database_path.clone()).stage(
        StageAccountingImportCommand {
            organization_id,
            created_by,
            source_type,
            file_name: prepared.file_name,
            source_file_hash: prepared.source_file_hash,
            source_format: prepared.format.as_str().to_owned(),
            sheet_name: prepared.sheet_name,
            mapping_json,
            rows: prepared.rows,
        },
    )
}

#[tauri::command]
fn get_accounting_import_staging(
    organization_id: String,
    batch_id: String,
    requested_by: String,
    state: State<'_, AppState>,
) -> Result<AccountingImportStaging, String> {
    SqliteAccountingImportRepository::new(state.database_path.clone()).get(
        &organization_id,
        &batch_id,
        &requested_by,
    )
}

#[tauri::command]
fn list_accounting_import_batches(
    organization_id: String,
    requested_by: String,
    state: State<'_, AppState>,
) -> Result<Vec<ledgeria_persistence_sqlite::AccountingImportBatch>, String> {
    SqliteAccountingImportRepository::new(state.database_path.clone())
        .list(&organization_id, &requested_by)
}

#[tauri::command]
fn abort_accounting_import(
    organization_id: String,
    batch_id: String,
    aborted_by: String,
    state: State<'_, AppState>,
) -> Result<(), String> {
    SqliteAccountingImportRepository::new(state.database_path.clone()).abort(
        &organization_id,
        &batch_id,
        &aborted_by,
    )
}

#[tauri::command]
fn revert_accounting_import(
    organization_id: String,
    batch_id: String,
    reverted_by: String,
    state: State<'_, AppState>,
) -> Result<ledgeria_persistence_sqlite::AccountingImportBatch, String> {
    SqliteAccountingImportRepository::new(state.database_path.clone()).revert(
        &organization_id,
        &batch_id,
        &reverted_by,
    )
}

#[tauri::command]
fn confirm_accounting_import(
    organization_id: String,
    batch_id: String,
    confirmed_by: String,
    state: State<'_, AppState>,
) -> Result<AccountingImportConfirmation, String> {
    SqliteAccountingImportRepository::new(state.database_path.clone()).confirm(
        &organization_id,
        &batch_id,
        &confirmed_by,
    )
}

#[tauri::command]
fn preview_bank_import(
    command: PreviewBankImportFileCommand,
    state: State<'_, AppState>,
) -> Result<BankImportPreview, String> {
    let prepared = ImportingService
        .prepare_bank_import(
            &command.file_path,
            command.sheet_name.as_deref(),
            &command.mapping,
        )
        .map_err(|e| e.to_string())?;
    banking_service(&state)
        .stage_import(StageBankImportCommand {
            organization_id: command.organization_id,
            bank_account_id: command.bank_account_id,
            file_name: prepared.file_name,
            source_file_hash: prepared.source_file_hash,
            format: prepared.format,
            sheet_name: prepared.sheet_name,
            mapping: command.mapping,
            rows: prepared.rows,
            created_by: command.created_by,
        })
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn confirm_bank_import(
    command: ConfirmBankImportCommand,
    state: State<'_, AppState>,
) -> Result<Vec<BankTransaction>, String> {
    banking_service(&state)
        .confirm_import(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_bank_match_candidates(
    organization_id: String,
    bank_transaction_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<MatchCandidate>, String> {
    banking_service(&state)
        .match_candidates(&organization_id, &bank_transaction_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn match_bank_transaction(
    command: MatchBankTransactionCommand,
    state: State<'_, AppState>,
) -> Result<BankTransaction, String> {
    banking_service(&state)
        .match_transaction(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn unmatch_bank_transaction(
    organization_id: String,
    bank_transaction_id: String,
    state: State<'_, AppState>,
) -> Result<BankTransaction, String> {
    banking_service(&state)
        .unmatch_transaction(&organization_id, &bank_transaction_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn start_reconciliation(
    command: StartReconciliationCommand,
    state: State<'_, AppState>,
) -> Result<Reconciliation, String> {
    banking_service(&state)
        .start_reconciliation(command)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn complete_reconciliation(
    organization_id: String,
    reconciliation_id: String,
    state: State<'_, AppState>,
) -> Result<Reconciliation, String> {
    banking_service(&state)
        .complete_reconciliation(&organization_id, &reconciliation_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_reconciliations(
    organization_id: String,
    bank_account_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<Reconciliation>, String> {
    banking_service(&state)
        .list_reconciliations(&organization_id, &bank_account_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn get_financial_position(
    range: ReportingRange,
    state: State<'_, AppState>,
) -> Result<StatementOfFinancialPosition, String> {
    reporting_service(&state)
        .financial_position(&range)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn get_income_statement(
    range: ReportingRange,
    state: State<'_, AppState>,
) -> Result<IncomeStatement, String> {
    reporting_service(&state)
        .income_statement(&range)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn get_cash_flow_statement(
    range: ReportingRange,
    state: State<'_, AppState>,
) -> Result<CashFlowStatement, String> {
    reporting_service(&state)
        .cash_flow(&range)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn get_equity_statement(
    range: ReportingRange,
    state: State<'_, AppState>,
) -> Result<EquityStatement, String> {
    reporting_service(&state)
        .equity_statement(&range)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn get_financial_report_bundle(
    range: ReportingRange,
    state: State<'_, AppState>,
) -> Result<FinancialReportBundle, String> {
    reporting_service(&state)
        .bundle(&range)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn set_cash_flow_role(
    organization_id: String,
    account_id: String,
    role: CashFlowRole,
    notes: Option<String>,
    state: State<'_, AppState>,
) -> Result<(), String> {
    reporting_service(&state)
        .set_cash_flow_role(&organization_id, &account_id, role, notes.as_deref())
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn export_financial_report(
    range: ReportingRange,
    format: ExportFormat,
    path: String,
    state: State<'_, AppState>,
) -> Result<ExportResult, String> {
    let bundle = reporting_service(&state)
        .bundle(&range)
        .map_err(|e| e.to_string())?;
    ExportService::export_bundle(&bundle, format, &path).map_err(|e| e.to_string())
}

#[tauri::command]
fn get_fiscal_profile(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Option<FiscalProfile>, String> {
    use ledgeria_fiscal_application::FiscalRepository;
    SqliteFiscalRepository::new(state.database_path.clone())
        .fiscal_profile(&organization_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn save_fiscal_profile(profile: FiscalProfile, state: State<'_, AppState>) -> Result<(), String> {
    fiscal_service(&state)?
        .save_profile(profile)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn save_tax_account_mapping(
    mapping: TaxAccountMapping,
    state: State<'_, AppState>,
) -> Result<(), String> {
    fiscal_service(&state)?
        .save_account_mapping(&mapping)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_tax_account_mappings(
    organization_id: String,
    tax_year: i32,
    state: State<'_, AppState>,
) -> Result<Vec<TaxAccountMapping>, String> {
    fiscal_service(&state)?
        .list_account_mappings(&organization_id, tax_year)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_fiscal_obligations(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<FiscalObligation>, String> {
    fiscal_service(&state)?
        .obligations(&organization_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn prepare_income_tax(
    organization_id: String,
    from_date: String,
    to_date: String,
    state: State<'_, AppState>,
) -> Result<TaxPreparation, String> {
    fiscal_service(&state)?
        .prepare_income_tax(&organization_id, &from_date, &to_date)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn prepare_itbms(
    organization_id: String,
    from_date: String,
    to_date: String,
    state: State<'_, AppState>,
) -> Result<ItbmsPreparation, String> {
    fiscal_service(&state)?
        .prepare_itbms(&organization_id, &from_date, &to_date)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_audit_events(
    organization_id: String,
    limit: i64,
    state: State<'_, AppState>,
) -> Result<Vec<AuditEvent>, String> {
    reliability_service(&state)
        .list_audit(&organization_id, limit)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn register_document(
    organization_id: String,
    user_id: String,
    document_type: String,
    source_path: String,
    state: State<'_, AppState>,
) -> Result<DocumentRecord, String> {
    reliability_service(&state)
        .register_document(
            &organization_id,
            &user_id,
            &document_type,
            std::path::Path::new(&source_path),
        )
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn create_encrypted_backup(
    organization_id: String,
    user_id: String,
    destination_path: String,
    passphrase: String,
    state: State<'_, AppState>,
) -> Result<BackupRecord, String> {
    reliability_service(&state)
        .create_backup(
            &organization_id,
            &user_id,
            std::path::Path::new(&destination_path),
            &passphrase,
            env!("CARGO_PKG_VERSION"),
        )
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn verify_encrypted_backup(path: String, passphrase: String) -> Result<(), String> {
    ReliabilityService::<SqliteReliabilityRepository>::verify_backup(
        std::path::Path::new(&path),
        &passphrase,
    )
    .map_err(|e| e.to_string())
}

#[tauri::command]
fn has_local_password(user_id: String, state: State<'_, AppState>) -> Result<bool, String> {
    reliability_service(&state)
        .has_local_password(&user_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn list_documents(
    organization_id: String,
    state: State<'_, AppState>,
) -> Result<Vec<DocumentRecord>, String> {
    reliability_service(&state)
        .list_documents(&organization_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn link_document(
    organization_id: String,
    document_id: String,
    target_kind: String,
    target_id: String,
    state: State<'_, AppState>,
) -> Result<(), String> {
    reliability_service(&state)
        .link_document(&organization_id, &document_id, &target_kind, &target_id)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn restore_encrypted_backup(
    path: String,
    passphrase: String,
    state: State<'_, AppState>,
) -> Result<(), String> {
    reliability_service(&state)
        .restore_backup(std::path::Path::new(&path), &passphrase)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn set_local_password(
    user_id: String,
    password: String,
    state: State<'_, AppState>,
) -> Result<(), String> {
    reliability_service(&state)
        .set_local_password(&user_id, &password)
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn verify_local_password(
    user_id: String,
    password: String,
    state: State<'_, AppState>,
) -> Result<bool, String> {
    reliability_service(&state)
        .verify_local_password(&user_id, &password)
        .map_err(|e| e.to_string())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .setup(|app| {
            let app_data_dir = app
                .path()
                .app_data_dir()
                .map_err(|error| format!("No se pudo resolver el directorio de datos: {error}"))?;
            let database_path = app_data_dir.join("kenjibalance.sqlite3");

            Database::initialize(&database_path)
                .map_err(|error| format!("No se pudo inicializar la base de datos: {error}"))?;

            let document_root = app_data_dir.join("documents");
            std::fs::create_dir_all(&document_root)
                .map_err(|error| format!("No se pudo crear el directorio documental: {error}"))?;
            let license_state_path = app_data_dir.join("access-state.json");
            app.manage(AppState {
                database_path,
                document_root,
                license_state_path,
            });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_access_status,
            request_trial_code,
            start_trial_access,
            refresh_trial_access,
            activate_paid_license,
            validate_paid_license,
            deactivate_current_paid_license,
            create_purchase_checkout,
            create_extra_device_checkout,
            open_checkout_url,
            request_license_management_code,
            verify_license_management_code,
            list_managed_license_devices,
            deactivate_managed_license_device,
            get_foundation_status,
            get_local_workspace,
            create_local_workspace,
            list_accounts,
            create_account,
            initialize_default_chart,
            update_account,
            list_accounting_periods,
            create_accounting_period,
            change_accounting_period_status,
            create_journal_entry,
            list_draft_journal_entries,
            post_journal_entry,
            delete_draft_journal_entry,
            reverse_journal_entry,
            list_journal,
            get_trial_balance,
            get_general_ledger,
            create_customer,
            list_customers,
            create_supplier,
            list_suppliers,
            record_operation,
            list_operations,
            register_asset,
            list_assets,
            record_asset_depreciation,
            register_liability,
            list_liabilities,
            record_equity_movement,
            list_equity_movements,
            create_receivable,
            list_receivables,
            record_receivable_payment,
            create_payable,
            list_payables,
            record_payable_payment,
            create_bank_account,
            list_bank_accounts,
            get_bank_account_summary,
            create_manual_bank_transaction,
            list_bank_transactions,
            inspect_bank_import_file,
            inspect_accounting_import_file,
            preview_accounting_import,
            stage_accounting_import,
            get_accounting_import_staging,
            list_accounting_import_batches,
            abort_accounting_import,
            confirm_accounting_import,
            revert_accounting_import,
            preview_bank_import,
            confirm_bank_import,
            list_bank_match_candidates,
            match_bank_transaction,
            unmatch_bank_transaction,
            start_reconciliation,
            complete_reconciliation,
            list_reconciliations,
            get_financial_position,
            get_income_statement,
            get_cash_flow_statement,
            get_equity_statement,
            get_financial_report_bundle,
            set_cash_flow_role,
            export_financial_report,
            get_fiscal_profile,
            save_fiscal_profile,
            save_tax_account_mapping,
            list_tax_account_mappings,
            list_fiscal_obligations,
            prepare_income_tax,
            prepare_itbms,
            list_audit_events,
            register_document,
            create_encrypted_backup,
            verify_encrypted_backup,
            restore_encrypted_backup,
            has_local_password,
            list_documents,
            link_document,
            set_local_password,
            verify_local_password,
        ])
        .run(tauri::generate_context!())
        .unwrap_or_else(|error| panic!("{APP_NAME} no pudo iniciar: {error}"));
}
