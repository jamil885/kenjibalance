import { invoke } from "@tauri-apps/api/core";

export type FoundationStatus = {
  status: "ready";
  schemaVersion: number;
  appVersion: string;
  accountingEngine: "phase_2";
  operationsEngine: "phase_3";
  bankingEngine: "phase_4";
  importingEngine: "phase_4";
  reportingEngine: "phase_5";
  fiscalEngine: "phase_6";
  reliabilityEngine: "phase_7";
};

export type AccountingImportSourceType = "general_journal" | "general_ledger" | "trial_balance" | "chart_of_accounts";

export type AccountingImportMapping = {
  entryKey: string | null;
  date: string | null;
  description: string | null;
  accountCode: string | null;
  accountName: string | null;
  accountType: string | null;
  normalBalance: string | null;
  debit: string | null;
  credit: string | null;
  balance: string | null;
  decimalSeparator: "dot" | "comma" | null;
  dateOrder: "dmy" | "mdy" | "ymd" | null;
};

export type ImportFileInspection = {
  fileName: string;
  format: "csv" | "xlsx" | "xls" | "xlsb" | "ods";
  availableSheets: string[];
  sheetName: string | null;
  headers: string[];
  sampleRows: string[][];
  suggestedMapping: {
    date: string | null; description: string | null; amount: string | null;
    debit: string | null; credit: string | null; balance: string | null;
    reference: string | null; decimalSeparator: "dot" | "comma" | null;
  };
};

export type AccountingImportFileInspection = Omit<ImportFileInspection, "suggestedMapping"> & {
  suggestedMapping: AccountingImportMapping;
};

export type LocalWorkspace = {
  userId: string;
  organizationId: string;
  organizationName: string;
  baseCurrency: string;
};

export type AccountType = "asset" | "liability" | "equity" | "income" | "cost" | "expense";
export type NormalBalance = "debit" | "credit";
export type PeriodStatus = "open" | "adjustment_only" | "closed";
export type EntryKind = "ordinary" | "adjustment" | "reversal" | "opening" | "closing";
export type EntryStatus = "draft" | "posted" | "reversed";

export type Account = {
  id: string;
  organizationId: string;
  code: string;
  name: string;
  parentAccountId: string | null;
  accountType: AccountType;
  normalBalance: NormalBalance;
  isPostable: boolean;
  isActive: boolean;
};

export type AccountingPeriod = {
  id: string;
  organizationId: string;
  name: string;
  startsOn: string;
  endsOn: string;
  status: PeriodStatus;
};

export type JournalEntryLine = {
  id: string;
  accountId: string;
  description: string | null;
  debitMinor: number;
  creditMinor: number;
  currencyCode: string;
};

export type JournalEntry = {
  id: string;
  organizationId: string;
  periodId: string;
  entryNumber: number | null;
  date: string;
  description: string;
  kind: EntryKind;
  status: EntryStatus;
  baseCurrency: string;
  reversalOfEntryId: string | null;
  createdBy: string;
  lines: JournalEntryLine[];
};

export type TrialBalanceRow = {
  accountId: string;
  accountCode: string;
  accountName: string;
  debitMinor: number;
  creditMinor: number;
  balanceMinor: number;
};

export type GeneralLedgerRow = {
  entryId: string;
  entryNumber: number;
  date: string;
  description: string;
  lineDescription: string | null;
  debitMinor: number;
  creditMinor: number;
  runningBalanceMinor: number;
};

export type GeneralLedgerReport = {
  openingBalanceMinor: number;
  rows: GeneralLedgerRow[];
  closingBalanceMinor: number;
};

export type CreateAccountCommand = {
  organizationId: string;
  code: string;
  name: string;
  parentAccountId: string | null;
  accountType: AccountType;
  normalBalance: NormalBalance;
  isPostable: boolean;
};

export type UpdateAccountCommand = CreateAccountCommand & {
  accountId: string;
  isActive: boolean;
};

export type CreatePeriodCommand = {
  organizationId: string;
  name: string;
  startsOn: string;
  endsOn: string;
};

export type DraftLineInput = {
  accountId: string;
  description: string | null;
  debitMinor: number;
  creditMinor: number;
};

export type CreateJournalEntryCommand = {
  organizationId: string;
  date: string;
  description: string;
  kind: EntryKind;
  createdBy: string;
  lines: DraftLineInput[];
};

export type ReportRange = {
  organizationId: string;
  fromDate: string;
  toDate: string;
};

export async function getFoundationStatus(): Promise<FoundationStatus> {
  return invoke<FoundationStatus>("get_foundation_status");
}

export async function inspectAccountingImportFile(filePath: string, sourceType: AccountingImportSourceType, sheetName?: string | null): Promise<AccountingImportFileInspection> {
  return invoke<AccountingImportFileInspection>("inspect_accounting_import_file", { filePath, sheetName: sheetName ?? null, sourceType });
}

export type AccountingImportBatch = {
  id: string;
  organizationId: string;
  sourceType: string;
  fileName: string;
  sourceFileHash: string;
  status: string;
  totalRows: number;
  validRows: number;
  invalidRows: number;
  duplicateRows: number;
  createdAt: string;
};

export type AccountingImportStagedRow = {
  id: string;
  sourceRowNumber: number;
  rawJson: string;
  normalizedJson: string;
  fingerprint: string | null;
  validationStatus: "valid" | "invalid" | "possible_duplicate";
  validationMessage: string | null;
};

export type AccountingImportStaging = {
  batch: AccountingImportBatch;
  rows: AccountingImportStagedRow[];
};

export type AccountingImportConfirmation = {
  batch: AccountingImportBatch;
  createdAccountIds: string[];
  createdJournalEntryIds: string[];
};

export type PreparedAccountingImport = {
  fileName: string;
  sourceFileHash: string;
  format: "csv" | "xlsx" | "xls" | "xlsb" | "ods";
  sheetName: string | null;
  sourceType: AccountingImportSourceType;
  headers: string[];
  rows: Array<{
    sourceRowNumber: number;
    rawJson: string;
    entryKey: string | null;
    date: string | null;
    description: string | null;
    accountCode: string | null;
    accountName: string | null;
    accountType: AccountType | null;
    normalBalance: NormalBalance | null;
    debitMinor: number | null;
    creditMinor: number | null;
    balanceMinor: number | null;
    fingerprint: string;
    validationStatus: "valid" | "invalid" | "possible_duplicate";
    validationMessage: string | null;
  }>;
};

export async function previewAccountingImport(
  filePath: string,
  sourceType: AccountingImportSourceType,
  mapping: AccountingImportMapping,
  sheetName?: string | null,
): Promise<PreparedAccountingImport> {
  return invoke<PreparedAccountingImport>("preview_accounting_import", {
    filePath, sourceType, mapping, sheetName: sheetName ?? null,
  });
}

export async function stageAccountingImport(
  filePath: string,
  sourceType: AccountingImportSourceType,
  mapping: AccountingImportMapping,
  organizationId: string,
  createdBy: string,
  expectedSourceFileHash: string,
  sheetName?: string | null,
): Promise<AccountingImportStaging> {
  return invoke<AccountingImportStaging>("stage_accounting_import", {
    filePath, sourceType, mapping, organizationId, createdBy,
    expectedSourceFileHash, sheetName: sheetName ?? null,
  });
}

export async function getAccountingImportStaging(organizationId: string, batchId: string, requestedBy: string): Promise<AccountingImportStaging> {
  return invoke<AccountingImportStaging>("get_accounting_import_staging", { organizationId, batchId, requestedBy });
}

export async function listAccountingImportBatches(organizationId: string, requestedBy: string): Promise<AccountingImportBatch[]> {
  return invoke<AccountingImportBatch[]>("list_accounting_import_batches", { organizationId, requestedBy });
}

export async function abortAccountingImport(organizationId: string, batchId: string, abortedBy: string): Promise<void> {
  return invoke<void>("abort_accounting_import", { organizationId, batchId, abortedBy });
}

export async function confirmAccountingImport(
  organizationId: string,
  batchId: string,
  confirmedBy: string,
): Promise<AccountingImportConfirmation> {
  return invoke<AccountingImportConfirmation>("confirm_accounting_import", {
    organizationId, batchId, confirmedBy,
  });
}

export async function revertAccountingImport(
  organizationId: string,
  batchId: string,
  revertedBy: string,
): Promise<AccountingImportBatch> {
  return invoke<AccountingImportBatch>("revert_accounting_import", {
    organizationId, batchId, revertedBy,
  });
}

export async function getLocalWorkspace(): Promise<LocalWorkspace | null> {
  return invoke<LocalWorkspace | null>("get_local_workspace");
}

export async function createLocalWorkspace(legalName: string): Promise<LocalWorkspace> {
  return invoke<LocalWorkspace>("create_local_workspace", { legalName });
}

export async function listAccounts(organizationId: string): Promise<Account[]> {
  return invoke<Account[]>("list_accounts", { organizationId });
}

export async function createAccount(command: CreateAccountCommand): Promise<Account> {
  return invoke<Account>("create_account", { command });
}

export async function initializeDefaultChart(organizationId: string): Promise<Account[]> {
  return invoke<Account[]>("initialize_default_chart", { organizationId });
}

export async function updateAccount(command: UpdateAccountCommand): Promise<Account> {
  return invoke<Account>("update_account", { command });
}

export async function listAccountingPeriods(organizationId: string): Promise<AccountingPeriod[]> {
  return invoke<AccountingPeriod[]>("list_accounting_periods", { organizationId });
}

export async function createAccountingPeriod(command: CreatePeriodCommand): Promise<AccountingPeriod> {
  return invoke<AccountingPeriod>("create_accounting_period", { command });
}

export async function changeAccountingPeriodStatus(
  organizationId: string,
  periodId: string,
  status: PeriodStatus,
): Promise<AccountingPeriod> {
  return invoke<AccountingPeriod>("change_accounting_period_status", {
    command: { organizationId, periodId, status },
  });
}

export async function createJournalEntry(command: CreateJournalEntryCommand): Promise<JournalEntry> {
  return invoke<JournalEntry>("create_journal_entry", { command });
}

export async function listDraftJournalEntries(organizationId: string): Promise<JournalEntry[]> {
  return invoke<JournalEntry[]>("list_draft_journal_entries", { organizationId });
}

export async function postJournalEntry(organizationId: string, entryId: string): Promise<JournalEntry> {
  return invoke<JournalEntry>("post_journal_entry", { organizationId, entryId });
}

export async function deleteDraftJournalEntry(organizationId: string, entryId: string): Promise<void> {
  return invoke<void>("delete_draft_journal_entry", { organizationId, entryId });
}

export async function reverseJournalEntry(
  organizationId: string,
  entryId: string,
  date: string,
  description: string,
  createdBy: string,
): Promise<JournalEntry> {
  return invoke<JournalEntry>("reverse_journal_entry", {
    command: { organizationId, entryId, date, description, createdBy },
  });
}

export async function listJournal(range: ReportRange): Promise<JournalEntry[]> {
  return invoke<JournalEntry[]>("list_journal", { range });
}

export async function getTrialBalance(range: ReportRange): Promise<TrialBalanceRow[]> {
  return invoke<TrialBalanceRow[]>("get_trial_balance", { range });
}

export async function getGeneralLedger(
  organizationId: string,
  accountId: string,
  fromDate: string,
  toDate: string,
): Promise<GeneralLedgerReport> {
  return invoke<GeneralLedgerReport>("get_general_ledger", {
    query: { organizationId, accountId, fromDate, toDate },
  });
}

export type OperationKind = "income" | "cost" | "expense";
export type LiabilityType = "loan" | "credit_card" | "other";
export type EquityMovementType = "contribution" | "withdrawal" | "capital" | "profit_allocation";
export type PayableSourceKind = "cost" | "expense" | "asset";
export type OpenItemStatus = "pending" | "partially_paid" | "paid" | "overdue";

export type Party = {
  id: string;
  organizationId: string;
  name: string;
  taxId: string | null;
  email: string | null;
  phone: string | null;
  notes: string | null;
  isActive: boolean;
};

export type OperationRecord = {
  id: string;
  organizationId: string;
  kind: OperationKind;
  date: string;
  counterpartyName: string | null;
  concept: string;
  amountMinor: number;
  taxMinor: number;
  totalMinor: number;
  currencyCode: string;
  primaryAccountId: string;
  settlementAccountId: string;
  taxAccountId: string | null;
  journalEntryId: string;
  documentReference: string | null;
  notes: string | null;
  createdBy: string;
};

export type AssetRecord = {
  id: string;
  organizationId: string;
  acquisitionDate: string;
  description: string;
  costMinor: number;
  residualValueMinor: number;
  usefulLifeMonths: number;
  depreciationMethod: "straight_line";
  assetAccountId: string;
  accumulatedDepreciationAccountId: string;
  settlementAccountId: string;
  acquisitionJournalEntryId: string;
  documentReference: string | null;
  notes: string | null;
  createdBy: string;
};

export type AssetDepreciationRecord = {
  id: string;
  organizationId: string;
  assetId: string;
  date: string;
  amountMinor: number;
  depreciationExpenseAccountId: string;
  journalEntryId: string;
  notes: string | null;
  createdBy: string;
};

export type LiabilityRecord = {
  id: string;
  organizationId: string;
  liabilityType: LiabilityType;
  date: string;
  lender: string | null;
  description: string;
  principalMinor: number;
  liabilityAccountId: string;
  settlementAccountId: string;
  journalEntryId: string;
  documentReference: string | null;
  notes: string | null;
  createdBy: string;
};

export type EquityMovementRecord = {
  id: string;
  organizationId: string;
  movementType: EquityMovementType;
  date: string;
  description: string;
  amountMinor: number;
  equityAccountId: string;
  counterpartAccountId: string;
  journalEntryId: string;
  documentReference: string | null;
  notes: string | null;
  createdBy: string;
};

export type OpenItemRecord = {
  id: string;
  organizationId: string;
  partyId: string;
  partyName: string;
  documentReference: string | null;
  issueDate: string;
  dueDate: string;
  concept: string;
  amountMinor: number;
  taxMinor: number;
  totalMinor: number;
  paidMinor: number;
  pendingMinor: number;
  status: OpenItemStatus;
  journalEntryId: string;
};

export type PartyCommand = {
  organizationId: string;
  name: string;
  taxId: string | null;
  email: string | null;
  phone: string | null;
  notes: string | null;
};

export async function createCustomer(command: PartyCommand): Promise<Party> {
  return invoke<Party>("create_customer", { command });
}
export async function listCustomers(organizationId: string): Promise<Party[]> {
  return invoke<Party[]>("list_customers", { organizationId });
}
export async function createSupplier(command: PartyCommand): Promise<Party> {
  return invoke<Party>("create_supplier", { command });
}
export async function listSuppliers(organizationId: string): Promise<Party[]> {
  return invoke<Party[]>("list_suppliers", { organizationId });
}

export async function recordOperation(command: {
  organizationId: string; kind: OperationKind; date: string; counterpartyName: string | null; concept: string;
  amountMinor: number; taxMinor: number; primaryAccountId: string; settlementAccountId: string; taxAccountId: string | null;
  documentReference: string | null; notes: string | null; createdBy: string;
}): Promise<OperationRecord> {
  return invoke<OperationRecord>("record_operation", { command });
}
export async function listOperations(organizationId: string): Promise<OperationRecord[]> {
  return invoke<OperationRecord[]>("list_operations", { organizationId });
}

export async function registerAsset(command: {
  organizationId: string; acquisitionDate: string; description: string; costMinor: number; residualValueMinor: number; usefulLifeMonths: number;
  assetAccountId: string; accumulatedDepreciationAccountId: string; settlementAccountId: string; documentReference: string | null; notes: string | null; createdBy: string;
}): Promise<AssetRecord> { return invoke<AssetRecord>("register_asset", { command }); }
export async function listAssets(organizationId: string): Promise<AssetRecord[]> { return invoke<AssetRecord[]>("list_assets", { organizationId }); }
export async function recordAssetDepreciation(command: {
  organizationId: string; assetId: string; date: string; depreciationExpenseAccountId: string; notes: string | null; createdBy: string;
}): Promise<AssetDepreciationRecord> { return invoke<AssetDepreciationRecord>("record_asset_depreciation", { command }); }

export async function registerLiability(command: {
  organizationId: string; liabilityType: LiabilityType; date: string; lender: string | null; description: string; principalMinor: number;
  liabilityAccountId: string; settlementAccountId: string; documentReference: string | null; notes: string | null; createdBy: string;
}): Promise<LiabilityRecord> { return invoke<LiabilityRecord>("register_liability", { command }); }
export async function listLiabilities(organizationId: string): Promise<LiabilityRecord[]> { return invoke<LiabilityRecord[]>("list_liabilities", { organizationId }); }

export async function recordEquityMovement(command: {
  organizationId: string; movementType: EquityMovementType; date: string; description: string; amountMinor: number; equityAccountId: string;
  counterpartAccountId: string; documentReference: string | null; notes: string | null; createdBy: string;
}): Promise<EquityMovementRecord> { return invoke<EquityMovementRecord>("record_equity_movement", { command }); }
export async function listEquityMovements(organizationId: string): Promise<EquityMovementRecord[]> { return invoke<EquityMovementRecord[]>("list_equity_movements", { organizationId }); }

export async function createReceivable(command: {
  organizationId: string; customerId: string; documentReference: string | null; issueDate: string; dueDate: string; concept: string; amountMinor: number; taxMinor: number;
  receivableAccountId: string; incomeAccountId: string; taxLiabilityAccountId: string | null; notes: string | null; createdBy: string;
}): Promise<OpenItemRecord> { return invoke<OpenItemRecord>("create_receivable", { command }); }
export async function listReceivables(organizationId: string): Promise<OpenItemRecord[]> { return invoke<OpenItemRecord[]>("list_receivables", { organizationId }); }
export async function recordReceivablePayment(command: {
  organizationId: string; receivableId: string; paymentDate: string; amountMinor: number; settlementAccountId: string; reference: string | null; notes: string | null; createdBy: string;
}): Promise<OpenItemRecord> { return invoke<OpenItemRecord>("record_receivable_payment", { command }); }

export async function createPayable(command: {
  organizationId: string; supplierId: string; documentReference: string | null; issueDate: string; dueDate: string; concept: string; sourceKind: PayableSourceKind; amountMinor: number; taxMinor: number;
  payableAccountId: string; sourceAccountId: string; taxAssetAccountId: string | null; notes: string | null; createdBy: string;
}): Promise<OpenItemRecord> { return invoke<OpenItemRecord>("create_payable", { command }); }
export async function listPayables(organizationId: string): Promise<OpenItemRecord[]> { return invoke<OpenItemRecord[]>("list_payables", { organizationId }); }
export async function recordPayablePayment(command: {
  organizationId: string; payableId: string; paymentDate: string; amountMinor: number; settlementAccountId: string; reference: string | null; notes: string | null; createdBy: string;
}): Promise<OpenItemRecord> { return invoke<OpenItemRecord>("record_payable_payment", { command }); }


export type BankAccountType = "checking" | "savings" | "credit_card" | "cash" | "other";
export type BankDirection = "inflow" | "outflow";
export type BankTransactionSource = "import" | "manual";
export type ImportFormat = "csv" | "xlsx" | "xls" | "xlsb" | "ods";
export type DecimalSeparator = "dot" | "comma";
export type ReconciliationStatus = "draft" | "completed";

export type BankAccount = {
  id: string; organizationId: string; name: string; institutionName: string | null; accountType: BankAccountType;
  currencyCode: string; ledgerAccountId: string; openingBalanceMinor: number; openingBalanceDate: string;
  maskedIdentifier: string | null; isActive: boolean;
};
export type BankAccountSummary = { account: BankAccount; statementBalanceMinor: number; ledgerBalanceMinor: number; reconciledBalanceMinor: number; unmatchedCount: number };
export type BankTransaction = {
  id: string; organizationId: string; bankAccountId: string; date: string; description: string; direction: BankDirection;
  amountMinor: number; balanceMinor: number | null; reference: string | null; sourceKind: BankTransactionSource;
  importBatchId: string | null; fingerprint: string | null; isMatched: boolean; journalEntryLineId: string | null; isReconciled: boolean;
};
export type BankColumnMapping = {
  date: string | null; description: string | null; amount: string | null; debit: string | null; credit: string | null;
  balance: string | null; reference: string | null; decimalSeparator: DecimalSeparator | null;
};
export type BankImportFileInspection = {
  fileName: string; format: ImportFormat; availableSheets: string[]; sheetName: string | null; headers: string[]; sampleRows: string[][]; suggestedMapping: BankColumnMapping;
};
export type BankImportRowPreview = {
  id: string; sourceRowNumber: number; transactionDate: string | null; description: string | null; direction: BankDirection | null;
  amountMinor: number | null; balanceMinor: number | null; reference: string | null; validationStatus: "valid" | "invalid" | "possible_duplicate";
  validationMessage: string | null; duplicateOfTransactionId: string | null; selected: boolean;
};
export type BankImportPreview = { batchId: string; fileName: string; status: string; totalRows: number; validRows: number; duplicateRows: number; invalidRows: number; rows: BankImportRowPreview[] };
export type MatchCandidate = { journalEntryLineId: string; journalEntryId: string; entryNumber: number; date: string; entryDescription: string; lineDescription: string | null; amountMinor: number; dayDistance: number };
export type Reconciliation = { id: string; organizationId: string; bankAccountId: string; startsOn: string; endsOn: string; statementEndingBalanceMinor: number; ledgerEndingBalanceMinor: number; differenceMinor: number; status: ReconciliationStatus; matchedTransactionCount: number; unmatchedTransactionCount: number; notes: string | null };

export type CreateBankAccountCommand = { organizationId: string; name: string; institutionName: string | null; accountType: BankAccountType; currencyCode: string; ledgerAccountId: string; openingBalanceMinor: number; openingBalanceDate: string; maskedIdentifier: string | null };
export type CreateManualBankTransactionCommand = { organizationId: string; bankAccountId: string; date: string; description: string; direction: BankDirection; amountMinor: number; balanceMinor: number | null; reference: string | null; createdBy: string };
export type PreviewBankImportFileCommand = { organizationId: string; bankAccountId: string; filePath: string; sheetName: string | null; mapping: BankColumnMapping; createdBy: string };
export type StartReconciliationCommand = { organizationId: string; bankAccountId: string; startsOn: string; endsOn: string; statementEndingBalanceMinor: number; notes: string | null; createdBy: string };

export async function createBankAccount(command: CreateBankAccountCommand): Promise<BankAccount> { return invoke<BankAccount>("create_bank_account", { command }); }
export async function listBankAccounts(organizationId: string): Promise<BankAccount[]> { return invoke<BankAccount[]>("list_bank_accounts", { organizationId }); }
export async function getBankAccountSummary(organizationId: string, bankAccountId: string): Promise<BankAccountSummary> { return invoke<BankAccountSummary>("get_bank_account_summary", { organizationId, bankAccountId }); }
export async function createManualBankTransaction(command: CreateManualBankTransactionCommand): Promise<BankTransaction> { return invoke<BankTransaction>("create_manual_bank_transaction", { command }); }
export async function listBankTransactions(organizationId: string, bankAccountId: string): Promise<BankTransaction[]> { return invoke<BankTransaction[]>("list_bank_transactions", { organizationId, bankAccountId }); }
export async function inspectBankImportFile(filePath: string, sheetName: string | null = null): Promise<BankImportFileInspection> { return invoke<BankImportFileInspection>("inspect_bank_import_file", { filePath, sheetName }); }
export async function previewBankImport(command: PreviewBankImportFileCommand): Promise<BankImportPreview> { return invoke<BankImportPreview>("preview_bank_import", { command }); }
export async function confirmBankImport(organizationId: string, batchId: string, selectedRowIds: string[], createdBy: string): Promise<BankTransaction[]> { return invoke<BankTransaction[]>("confirm_bank_import", { command: { organizationId, batchId, selectedRowIds, createdBy } }); }
export async function listBankMatchCandidates(organizationId: string, bankTransactionId: string): Promise<MatchCandidate[]> { return invoke<MatchCandidate[]>("list_bank_match_candidates", { organizationId, bankTransactionId }); }
export async function matchBankTransaction(organizationId: string, bankTransactionId: string, journalEntryLineId: string, matchedBy: string): Promise<BankTransaction> { return invoke<BankTransaction>("match_bank_transaction", { command: { organizationId, bankTransactionId, journalEntryLineId, matchedBy } }); }
export async function unmatchBankTransaction(organizationId: string, bankTransactionId: string): Promise<BankTransaction> { return invoke<BankTransaction>("unmatch_bank_transaction", { organizationId, bankTransactionId }); }
export async function startReconciliation(command: StartReconciliationCommand): Promise<Reconciliation> { return invoke<Reconciliation>("start_reconciliation", { command }); }
export async function completeReconciliation(organizationId: string, reconciliationId: string): Promise<Reconciliation> { return invoke<Reconciliation>("complete_reconciliation", { organizationId, reconciliationId }); }
export async function listReconciliations(organizationId: string, bankAccountId: string): Promise<Reconciliation[]> { return invoke<Reconciliation[]>("list_reconciliations", { organizationId, bankAccountId }); }


export type CashFlowRole = "operating" | "investing" | "financing" | "unclassified";
export type StatementRow = { accountId:string; accountCode:string; accountName:string; amountMinor:number };
export type StatementOfFinancialPosition = { organizationId:string; fromDate:string; toDate:string; assets:StatementRow[]; liabilities:StatementRow[]; equity:StatementRow[]; currentResultMinor:number; totalAssetsMinor:number; totalLiabilitiesMinor:number; totalEquityMinor:number; equationDifferenceMinor:number };
export type IncomeStatement = { organizationId:string; fromDate:string; toDate:string; income:StatementRow[]; costs:StatementRow[]; expenses:StatementRow[]; totalIncomeMinor:number; totalCostsMinor:number; grossProfitMinor:number; totalExpensesMinor:number; resultMinor:number };
export type CashFlowStatement = { organizationId:string; fromDate:string; toDate:string; operatingMinor:number; investingMinor:number; financingMinor:number; unclassifiedMinor:number; netChangeMinor:number };
export type EquityStatement = { organizationId:string; fromDate:string; toDate:string; accounts:StatementRow[]; openingEquityMinor:number; contributionsMinor:number; withdrawalsMinor:number; resultMinor:number; closingEquityMinor:number };
export type FinancialReportBundle = { financialPosition:StatementOfFinancialPosition; incomeStatement:IncomeStatement; cashFlow:CashFlowStatement; equityStatement:EquityStatement };
export type ExportFormat = "csv" | "xlsx" | "pdf" | "json";
export type ExportResult = { path:string; format:ExportFormat; bytesWritten:number };
export async function getFinancialReportBundle(range:ReportRange):Promise<FinancialReportBundle>{return invoke<FinancialReportBundle>("get_financial_report_bundle",{range});}
export async function setCashFlowRole(organizationId:string,accountId:string,role:CashFlowRole,notes:string|null=null):Promise<void>{return invoke("set_cash_flow_role",{organizationId,accountId,role,notes});}
export async function exportFinancialReport(range:ReportRange,format:ExportFormat,path:string):Promise<ExportResult>{return invoke<ExportResult>("export_financial_report",{range,format,path});}

export type TaxpayerType = "natural_person" | "legal_entity";
export type ItbmsFrequency = "none" | "monthly" | "quarterly";
export type FiscalProfile = { id:string; organizationId:string; taxpayerType:TaxpayerType; ruc:string|null; itbmsApplicable:boolean; itbmsFrequency:ItbmsFrequency; fiscalYearEnd:string; ruleSetVersion:string };
export type TaxLine = { label:string; amountMinor:number; ruleKey:string|null; sourceAccountIds:string[] };
export type TaxAccountMapping = { id:string; organizationId:string; accountId:string; taxYear:number; category:"taxable_income"|"deductible_cost"|"deductible_expense"|"deduction"|"non_deductible"|"itbms_output"|"itbms_input"|"itbms_withheld"; notes:string|null };
export type TaxPreparation = { taxType:string; taxYear:number; formCode:string; ruleSetVersion:string; grossIncomeMinor:number; deductibleCostsMinor:number; deductibleExpensesMinor:number; deductionsMinor:number; taxableBaseMinor:number; calculatedTaxMinor:number; lines:TaxLine[]; warnings:string[] };
export type ItbmsPreparation = { taxYear:number; formCode:string; generatedMinor:number; creditableMinor:number; withheldMinor:number; netPayableMinor:number; lines:TaxLine[]; warnings:string[] };

export type FiscalObligation = { taxType:string; label:string; formCode:string; periodLabel:string; dueRule:string; status:string; requiresCalendarVerification:boolean };
export async function listFiscalObligations(organizationId:string):Promise<FiscalObligation[]>{return invoke<FiscalObligation[]>("list_fiscal_obligations",{organizationId});}
export async function getFiscalProfile(organizationId:string):Promise<FiscalProfile|null>{return invoke<FiscalProfile|null>("get_fiscal_profile",{organizationId});}
export async function saveFiscalProfile(profile:FiscalProfile):Promise<void>{return invoke("save_fiscal_profile",{profile});}
export async function saveTaxAccountMapping(mapping:TaxAccountMapping):Promise<void>{return invoke("save_tax_account_mapping",{mapping});}
export async function listTaxAccountMappings(organizationId:string,taxYear:number):Promise<TaxAccountMapping[]>{return invoke<TaxAccountMapping[]>("list_tax_account_mappings",{organizationId,taxYear});}
export async function prepareIncomeTax(organizationId:string,fromDate:string,toDate:string):Promise<TaxPreparation>{return invoke<TaxPreparation>("prepare_income_tax",{organizationId,fromDate,toDate});}
export async function prepareItbms(organizationId:string,fromDate:string,toDate:string):Promise<ItbmsPreparation>{return invoke<ItbmsPreparation>("prepare_itbms",{organizationId,fromDate,toDate});}

export type AuditEvent = { id:string; organizationId:string|null; actorUserId:string|null; action:string; objectType:string; objectId:string; oldValueJson:string|null; newValueJson:string|null; source:string; occurredAt:string };
export type DocumentRecord = { id:string; organizationId:string; documentType:string; originalName:string; storagePath:string; sha256:string; mimeType:string|null; sizeBytes:number; createdBy:string };
export type BackupRecord = { id:string; organizationId:string; backupPath:string; sha256:string; encrypted:boolean; appVersion:string; schemaVersion:number; status:string; createdBy:string };
export async function listAuditEvents(organizationId:string,limit=200):Promise<AuditEvent[]>{return invoke<AuditEvent[]>("list_audit_events",{organizationId,limit});}
export async function registerDocument(organizationId:string,userId:string,documentType:string,sourcePath:string):Promise<DocumentRecord>{return invoke<DocumentRecord>("register_document",{organizationId,userId,documentType,sourcePath});}
export async function createEncryptedBackup(organizationId:string,userId:string,destinationPath:string,passphrase:string):Promise<BackupRecord>{return invoke<BackupRecord>("create_encrypted_backup",{organizationId,userId,destinationPath,passphrase});}
export async function verifyEncryptedBackup(path:string,passphrase:string):Promise<void>{return invoke("verify_encrypted_backup",{path,passphrase});}
export async function restoreEncryptedBackup(path:string,passphrase:string):Promise<void>{return invoke("restore_encrypted_backup",{path,passphrase});}
export async function hasLocalPassword(userId:string):Promise<boolean>{return invoke<boolean>("has_local_password",{userId});}
export async function listDocuments(organizationId:string):Promise<DocumentRecord[]>{return invoke<DocumentRecord[]>("list_documents",{organizationId});}
export async function linkDocument(organizationId:string,documentId:string,targetKind:string,targetId:string):Promise<void>{return invoke("link_document",{organizationId,documentId,targetKind,targetId});}
export async function setLocalPassword(userId:string,password:string):Promise<void>{return invoke("set_local_password",{userId,password});}
export async function verifyLocalPassword(userId:string,password:string):Promise<boolean>{return invoke<boolean>("verify_local_password",{userId,password});}


export type AccessStatusCode =
  | "TRIAL_REQUIRED"
  | "TRIAL_ACTIVE"
  | "TRIAL_EXPIRED"
  | "ONLINE_REQUIRED"
  | "CONFIGURATION_ERROR"
  | "LICENSE_ACTIVE"
  | "LICENSE_REACTIVATION_REQUIRED";

export type AccessStatus = {
  status: AccessStatusCode;
  trialExpiresAt: string | null;
  leaseExpiresAt: string | null;
  message: string | null;
};

export type TrialCodeRequest = {
  verificationId: string;
  expiresInSeconds: number;
};

export async function getAccessStatus(): Promise<AccessStatus> {
  return invoke<AccessStatus>("get_access_status");
}

export async function requestTrialCode(email: string): Promise<TrialCodeRequest> {
  return invoke<TrialCodeRequest>("request_trial_code", { email });
}

export async function startTrialAccess(
  verificationId: string,
  email: string,
  code: string,
): Promise<AccessStatus> {
  return invoke<AccessStatus>("start_trial_access", { verificationId, email, code });
}

export async function refreshTrialAccess(): Promise<AccessStatus> {
  return invoke<AccessStatus>("refresh_trial_access");
}


export type LicenseDeviceSummary = { id: string; name: string; platform: string };
export type PaidActivationResult = {
  status: "LICENSE_ACTIVE" | "DEVICE_LIMIT_REACHED";
  access: AccessStatus | null;
  active: number | null;
  limit: number | null;
  devices: LicenseDeviceSummary[];
};
export async function activatePaidLicense(email:string,licenseKey:string,deviceName?:string):Promise<PaidActivationResult>{return invoke<PaidActivationResult>("activate_paid_license",{email,licenseKey,deviceName:deviceName??null});}
export async function validatePaidLicense():Promise<AccessStatus>{return invoke<AccessStatus>("validate_paid_license");}
export async function deactivateCurrentPaidLicense():Promise<AccessStatus>{return invoke<AccessStatus>("deactivate_current_paid_license");}
export async function createPurchaseCheckout(email?:string):Promise<string>{return invoke<string>("create_purchase_checkout",{email:email??null});}
export async function createExtraDeviceCheckout(email:string,licenseKey:string):Promise<string>{return invoke<string>("create_extra_device_checkout",{email,licenseKey});}
export async function openCheckoutUrl(url:string):Promise<void>{return invoke("open_checkout_url",{url});}


export type LicenseManagementSession = { session:string; expiresAt:string };
export async function requestLicenseManagementCode(email:string,licenseKey:string):Promise<TrialCodeRequest>{return invoke<TrialCodeRequest>("request_license_management_code",{email,licenseKey});}
export async function verifyLicenseManagementCode(verificationId:string,email:string,code:string):Promise<LicenseManagementSession>{return invoke<LicenseManagementSession>("verify_license_management_code",{verificationId,email,code});}
export async function listManagedLicenseDevices(session:string):Promise<LicenseDeviceSummary[]>{return invoke<LicenseDeviceSummary[]>("list_managed_license_devices",{session});}
export async function deactivateManagedLicenseDevice(session:string,deviceId:string):Promise<LicenseDeviceSummary[]>{return invoke<LicenseDeviceSummary[]>("deactivate_managed_license_device",{session,deviceId});}
