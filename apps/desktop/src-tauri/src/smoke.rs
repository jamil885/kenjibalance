use std::{
    fs,
    path::{Path, PathBuf},
    time::{SystemTime, UNIX_EPOCH},
};

use ledgeria_accounting_application::{
    AccountingService, CreateJournalEntryCommand, CreatePeriodCommand, DraftLineInput,
};
use ledgeria_accounting_domain::EntryKind;
use ledgeria_persistence_sqlite::{
    Database, SqliteAccountingRepository, SqliteReliabilityRepository, SqliteReportingRepository,
};
use ledgeria_reliability_application::ReliabilityService;
use ledgeria_reporting_application::{ReportRange, ReportingService};

const SMOKE_AMOUNT_MINOR: i64 = 50_000;
const SMOKE_DATE: &str = "2026-01-15";
const SMOKE_PASSPHRASE: &str = "KenjiBalance-Smoke-2026!";

pub fn run_smoke_test() -> Result<String, String> {
    let root = smoke_root();
    if root.exists() {
        fs::remove_dir_all(&root).map_err(|error| error.to_string())?;
    }
    fs::create_dir_all(&root).map_err(|error| error.to_string())?;

    let outcome = run_smoke_test_at(&root);
    let cleanup = fs::remove_dir_all(&root);

    match (outcome, cleanup) {
        (Ok(summary), Ok(())) => Ok(summary),
        (Ok(_), Err(error)) => Err(format!(
            "smoke test OK, pero no se pudo limpiar el temporal: {error}"
        )),
        (Err(error), _) => Err(error),
    }
}

fn run_smoke_test_at(root: &Path) -> Result<String, String> {
    let database_path = root.join("kenjibalance-smoke.sqlite3");
    let document_root = root.join("documents");
    let backup_path = root.join("kenjibalance-smoke.kenjibackup");

    let mut database = Database::open(&database_path).map_err(|error| error.to_string())?;
    require(
        database
            .schema_version()
            .map_err(|error| error.to_string())?
            == 10,
        "schema_version != 10",
    )?;
    let workspace = database
        .create_local_workspace("KenjiBalance Smoke Test")
        .map_err(|error| error.to_string())?;
    drop(database);

    let accounting = AccountingService::new(SqliteAccountingRepository::new(database_path.clone()));
    let chart = accounting
        .initialize_default_chart(&workspace.organization_id)
        .map_err(|error| error.to_string())?;
    let bank_account_id = account_id(&chart, "1.1.02")?;
    let income_account_id = account_id(&chart, "4.1")?;

    accounting
        .create_period(CreatePeriodCommand {
            organization_id: workspace.organization_id.clone(),
            name: "2026".to_owned(),
            starts_on: "2026-01-01".to_owned(),
            ends_on: "2026-12-31".to_owned(),
        })
        .map_err(|error| error.to_string())?;

    let draft = accounting
        .create_journal_entry(CreateJournalEntryCommand {
            organization_id: workspace.organization_id.clone(),
            date: SMOKE_DATE.to_owned(),
            description: "Smoke test: ingreso por servicios".to_owned(),
            kind: EntryKind::Ordinary,
            created_by: workspace.user_id.clone(),
            lines: vec![
                DraftLineInput {
                    account_id: bank_account_id,
                    description: Some("Banco".to_owned()),
                    debit_minor: SMOKE_AMOUNT_MINOR,
                    credit_minor: 0,
                },
                DraftLineInput {
                    account_id: income_account_id,
                    description: Some("Servicios profesionales".to_owned()),
                    debit_minor: 0,
                    credit_minor: SMOKE_AMOUNT_MINOR,
                },
            ],
        })
        .map_err(|error| error.to_string())?;

    let posted = accounting
        .post_journal_entry(&workspace.organization_id, &draft.id)
        .map_err(|error| error.to_string())?;
    require(
        posted.entry_number.is_some(),
        "el asiento contabilizado no recibió número",
    )?;

    let reporting = ReportingService::new(SqliteReportingRepository::new(database_path.clone()));
    let reports = reporting
        .bundle(&ReportRange {
            organization_id: workspace.organization_id.clone(),
            from_date: "2026-01-01".to_owned(),
            to_date: "2026-12-31".to_owned(),
        })
        .map_err(|error| error.to_string())?;
    require(
        reports.income_statement.total_income_minor == SMOKE_AMOUNT_MINOR,
        "el estado de resultados no refleja el ingreso del ledger",
    )?;
    require(
        reports.income_statement.result_minor == SMOKE_AMOUNT_MINOR,
        "el resultado del período es incorrecto",
    )?;
    require(
        reports.financial_position.total_assets_minor == SMOKE_AMOUNT_MINOR,
        "el estado de situación financiera no refleja el activo",
    )?;
    require(
        reports.financial_position.equation_difference_minor == 0,
        "ACTIVOS != PASIVOS + PATRIMONIO",
    )?;

    fs::create_dir_all(&document_root).map_err(|error| error.to_string())?;
    let reliability = ReliabilityService::new(
        SqliteReliabilityRepository::new(database_path.clone()),
        document_root.clone(),
    );
    reliability
        .set_local_password(&workspace.user_id, SMOKE_PASSPHRASE)
        .map_err(|error| error.to_string())?;
    require(
        reliability
            .verify_local_password(&workspace.user_id, SMOKE_PASSPHRASE)
            .map_err(|error| error.to_string())?,
        "la autenticación local rechazó la contraseña correcta",
    )?;
    require(
        !reliability
            .verify_local_password(&workspace.user_id, "incorrect-password")
            .map_err(|error| error.to_string())?,
        "la autenticación local aceptó una contraseña incorrecta",
    )?;

    reliability
        .create_backup(
            &workspace.organization_id,
            &workspace.user_id,
            &backup_path,
            SMOKE_PASSPHRASE,
            env!("CARGO_PKG_VERSION"),
        )
        .map_err(|error| error.to_string())?;
    ReliabilityService::<SqliteReliabilityRepository>::verify_backup(
        &backup_path,
        SMOKE_PASSPHRASE,
    )
    .map_err(|error| error.to_string())?;
    reliability
        .restore_backup(&backup_path, SMOKE_PASSPHRASE)
        .map_err(|error| error.to_string())?;

    let restored = Database::open(&database_path).map_err(|error| error.to_string())?;
    require(
        restored
            .schema_version()
            .map_err(|error| error.to_string())?
            == 10,
        "restore cambió la versión del schema",
    )?;
    let restored_workspace = restored
        .local_workspace()
        .map_err(|error| error.to_string())?
        .ok_or_else(|| "restore perdió el workspace local".to_owned())?;
    require(
        restored_workspace.organization_id == workspace.organization_id,
        "restore cambió la organización",
    )?;

    Ok(format!(
        "KENJIBALANCE_SMOKE_TEST_OK schema=10 organization={} amount_minor={} backup=verified_restored",
        workspace.organization_id, SMOKE_AMOUNT_MINOR
    ))
}

fn smoke_root() -> PathBuf {
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_nanos())
        .unwrap_or(0);
    std::env::temp_dir().join(format!("kenjibalance-smoke-{}-{nanos}", std::process::id()))
}

fn account_id(
    accounts: &[ledgeria_accounting_domain::Account],
    code: &str,
) -> Result<String, String> {
    accounts
        .iter()
        .find(|account| account.code == code)
        .map(|account| account.id.clone())
        .ok_or_else(|| format!("cuenta requerida no encontrada: {code}"))
}

fn require(condition: bool, message: &str) -> Result<(), String> {
    if condition {
        Ok(())
    } else {
        Err(message.to_owned())
    }
}
