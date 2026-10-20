import { ChartImportPanel } from "./ChartImportPanel";
import { AccountingImportPanel } from "./AccountingImportPanel";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  changeAccountingPeriodStatus,
  createAccount,
  createAccountingPeriod,
  createJournalEntry,
  createLocalWorkspace,
  getGeneralLedger,
  getLocalWorkspace,
  getTrialBalance,
  deleteDraftJournalEntry,
  initializeDefaultChart,
  listAccountingPeriods,
  listAccounts,
  listDraftJournalEntries,
  listJournal,
  postJournalEntry,
  reverseJournalEntry,
  updateAccount,
  type Account,
  type AccountType,
  type AccountingPeriod,
  type EntryKind,
  type GeneralLedgerReport,
  type JournalEntry,
  type LocalWorkspace,
  type NormalBalance,
  type PeriodStatus,
  type TrialBalanceRow,
} from "../services/backend";

type Tab = "catalog" | "periods" | "journal" | "trial" | "ledger" | "import" | "chartImport";
type LineDraft = { accountId: string; debit: string; credit: string; description: string };

const accountTypeLabels: Record<AccountType, string> = {
  asset: "Activo",
  liability: "Pasivo",
  equity: "Patrimonio",
  income: "Ingreso",
  cost: "Costo",
  expense: "Gasto",
};

const normalBalanceByType: Record<AccountType, NormalBalance> = {
  asset: "debit",
  liability: "credit",
  equity: "credit",
  income: "credit",
  cost: "debit",
  expense: "debit",
};

const periodStatusLabels: Record<PeriodStatus, string> = {
  open: "Abierto",
  adjustment_only: "Solo ajustes",
  closed: "Cerrado",
};

const entryStatusLabels = {
  draft: "Borrador",
  posted: "Contabilizado",
  reversed: "Revertido",
} as const;

function currentYearRange() {
  const year = new Date().getFullYear();
  return { fromDate: `${year}-01-01`, toDate: `${year}-12-31` };
}

function todayIsoLocal() {
  const date = new Date();
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function formatMoney(minor: number, currency = "USD") {
  return new Intl.NumberFormat("es-PA", { style: "currency", currency }).format(minor / 100);
}

function parseMoneyMinor(value: string): number {
  const normalized = value.trim().replace(",", ".");
  if (!/^\d+(\.\d{0,2})?$/.test(normalized)) {
    throw new Error(`Importe inválido: ${value || "vacío"}`);
  }
  const [whole, decimals = ""] = normalized.split(".");
  const minor = Number(whole) * 100 + Number(decimals.padEnd(2, "0"));
  if (!Number.isSafeInteger(minor)) {
    throw new Error("El importe excede el rango seguro de la interfaz.");
  }
  return minor;
}

export function AccountingPage() {
  const [workspace, setWorkspace] = useState<LocalWorkspace | null | undefined>(undefined);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [periods, setPeriods] = useState<AccountingPeriod[]>([]);
  const [journal, setJournal] = useState<JournalEntry[]>([]);
  const [drafts, setDrafts] = useState<JournalEntry[]>([]);
  const [trialBalance, setTrialBalance] = useState<TrialBalanceRow[]>([]);
  const [ledger, setLedger] = useState<GeneralLedgerReport>({ openingBalanceMinor: 0, rows: [], closingBalanceMinor: 0 });
  const [selectedLedgerAccount, setSelectedLedgerAccount] = useState("");
  const [tab, setTab] = useState<Tab>("catalog");
  const [range, setRange] = useState(currentYearRange);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const refresh = useCallback(async (activeWorkspace: LocalWorkspace) => {
    const reportRange = { organizationId: activeWorkspace.organizationId, ...range };
    const [nextAccounts, nextPeriods, nextJournal, nextDrafts, nextTrial] = await Promise.all([
      listAccounts(activeWorkspace.organizationId),
      listAccountingPeriods(activeWorkspace.organizationId),
      listJournal(reportRange),
      listDraftJournalEntries(activeWorkspace.organizationId),
      getTrialBalance(reportRange),
    ]);
    setAccounts(nextAccounts);
    setPeriods(nextPeriods);
    setJournal(nextJournal);
    setDrafts(nextDrafts);
    setTrialBalance(nextTrial);
  }, [range]);

  useEffect(() => {
    let cancelled = false;
    getLocalWorkspace()
      .then(async (result) => {
        if (cancelled) return;
        setWorkspace(result);
        if (result) await refresh(result);
      })
      .catch((reason) => !cancelled && setError(String(reason)));
    return () => { cancelled = true; };
  }, [refresh]);

  useEffect(() => {
    if (!workspace || !selectedLedgerAccount) {
      setLedger({ openingBalanceMinor: 0, rows: [], closingBalanceMinor: 0 });
      return;
    }
    getGeneralLedger(workspace.organizationId, selectedLedgerAccount, range.fromDate, range.toDate)
      .then(setLedger)
      .catch((reason) => setError(String(reason)));
  }, [workspace, selectedLedgerAccount, range]);

  async function runAction(action: () => Promise<void>, success?: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      if (workspace) await refresh(workspace);
      window.dispatchEvent(new Event("kenjibalance:context-changed"));
      if (success) setNotice(success);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  if (workspace === undefined) {
    return <section className="panel accounting-loading">Cargando motor contable…</section>;
  }

  if (!workspace) {
    return <WorkspaceSetup busy={busy} error={error} onCreate={async (legalName) => {
      setBusy(true);
      setError(null);
      try {
        const created = await createLocalWorkspace(legalName);
        setWorkspace(created);
        await refresh(created);
        window.dispatchEvent(new Event("kenjibalance:context-changed"));
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : String(reason));
      } finally {
        setBusy(false);
      }
    }} />;
  }

  const trialDebit = trialBalance.reduce((sum, row) => sum + row.debitMinor, 0);
  const trialCredit = trialBalance.reduce((sum, row) => sum + row.creditMinor, 0);

  return (
    <div className="page-stack accounting-page">
      <section className="page-heading">
        <div>
          <p className="section-kicker">Accounting Engine</p>
          <h2>Contabilidad</h2>
          <p>Catálogo, períodos y asientos construidos sobre un ledger de partida doble. Los asientos contabilizados son inmutables.</p>
        </div>
        <span className="phase-badge">Fase 2 · Accounting Engine</span>
      </section>

      <section className="accounting-summary">
        <SummaryCard label="Organización" value={workspace.organizationName} detail={workspace.baseCurrency} />
        <SummaryCard label="Cuentas" value={String(accounts.length)} detail={`${accounts.filter((account) => account.isPostable).length} imputables`} />
        <SummaryCard label="Períodos" value={String(periods.length)} detail={`${periods.filter((period) => period.status === "open").length} abiertos`} />
        <SummaryCard label="Asientos" value={String(journal.length)} detail={`${journal.filter((entry) => entry.status === "posted").length} contabilizados`} />
        <SummaryCard
          label="Balance de comprobación"
          value={trialDebit === trialCredit ? "Cuadrado" : "Revisar"}
          detail={`${formatMoney(trialDebit, workspace.baseCurrency)} = ${formatMoney(trialCredit, workspace.baseCurrency)}`}
          good={trialDebit === trialCredit}
        />
      </section>

      <div className="accounting-toolbar panel">
        <div className="tab-strip" role="tablist" aria-label="Secciones contables">
          {([
            ["catalog", "Catálogo"],
            ["periods", "Períodos"],
            ["journal", "Diario"],
            ["trial", "Balance"],
            ["ledger", "Mayor"],
            ["import", "Importar Excel"],
            ["chartImport", "Importar catálogo"],
          ] as const).map(([value, label]) => (
            <button key={value} className={tab === value ? "tab-button tab-button--active" : "tab-button"} onClick={() => setTab(value)}>
              {label}
            </button>
          ))}
        </div>
        <div className="date-range">
          <label>Desde<input type="date" value={range.fromDate} onChange={(event) => setRange((current) => ({ ...current, fromDate: event.target.value }))} /></label>
          <label>Hasta<input type="date" value={range.toDate} onChange={(event) => setRange((current) => ({ ...current, toDate: event.target.value }))} /></label>
        </div>
      </div>

      {(error || notice) && <div className={error ? "inline-alert inline-alert--error" : "inline-alert inline-alert--success"}>{error ?? notice}</div>}

      {tab === "chartImport" && <ChartImportPanel workspace={workspace} onImported={async () => { await refresh(workspace); window.dispatchEvent(new Event("kenjibalance:context-changed")); }} />}
      {tab === "import" && <AccountingImportPanel workspace={workspace} onImported={async () => { await refresh(workspace); window.dispatchEvent(new Event("kenjibalance:context-changed")); }} />}
      {tab === "catalog" && <CatalogPanel accounts={accounts} workspace={workspace} busy={busy} onSeed={() => runAction(async () => { await initializeDefaultChart(workspace.organizationId); }, "Catálogo inicial cargado.")} onCreate={(command) => runAction(async () => { await createAccount(command); }, "Cuenta creada.")} onUpdate={(command) => runAction(async () => { await updateAccount(command); }, "Cuenta actualizada.")} />}
      {tab === "periods" && <PeriodsPanel periods={periods} workspace={workspace} busy={busy} onCreate={(command) => runAction(async () => { await createAccountingPeriod(command); }, "Período creado.")} onStatus={(periodId, status) => runAction(async () => { await changeAccountingPeriodStatus(workspace.organizationId, periodId, status); }, "Estado del período actualizado.")} />}
      {tab === "journal" && <JournalPanel accounts={accounts} journal={journal} drafts={drafts} workspace={workspace} busy={busy} onCreate={(command) => runAction(async () => { await createJournalEntry(command); }, "Borrador guardado.")} onPost={(entryId) => runAction(async () => { await postJournalEntry(workspace.organizationId, entryId); }, "Asiento contabilizado.")} onDeleteDraft={(entryId) => runAction(async () => { await deleteDraftJournalEntry(workspace.organizationId, entryId); }, "Borrador eliminado.")} onReverse={(entry) => runAction(async () => { await reverseJournalEntry(workspace.organizationId, entry.id, todayIsoLocal(), `Reversión · ${entry.description}`, workspace.userId); }, "Asiento revertido con trazabilidad.")} />}
      {tab === "trial" && <TrialBalancePanel rows={trialBalance} currency={workspace.baseCurrency} />}
      {tab === "ledger" && <LedgerPanel accounts={accounts} report={ledger} currency={workspace.baseCurrency} selectedAccountId={selectedLedgerAccount} onSelectAccount={setSelectedLedgerAccount} />}
    </div>
  );
}

function WorkspaceSetup({ busy, error, onCreate }: { busy: boolean; error: string | null; onCreate: (name: string) => Promise<void> }) {
  const [name, setName] = useState("");
  return (
    <div className="page-stack">
      <section className="page-heading"><div><p className="section-kicker">Configuración local</p><h2>Crear espacio contable</h2><p>KenjiBalance necesita una organización local antes de abrir libros. Esta operación no conecta servicios externos.</p></div></section>
      <form className="panel setup-card" onSubmit={(event) => { event.preventDefault(); void onCreate(name); }}>
        <label className="field"><span>Nombre legal / profesional</span><input value={name} onChange={(event) => setName(event.target.value)} placeholder="Ej. Estudio Rivera" required /></label>
        {error && <div className="inline-alert inline-alert--error">{error}</div>}
        <button className="primary-button" type="submit" disabled={busy}>{busy ? "Creando…" : "Crear espacio"}</button>
      </form>
    </div>
  );
}

function SummaryCard({ label, value, detail, good }: { label: string; value: string; detail: string; good?: boolean }) {
  return <article className="accounting-summary__card"><span>{label}</span><strong className={good ? "positive-text" : undefined}>{value}</strong><small>{detail}</small></article>;
}

function CatalogPanel({ accounts, workspace, busy, onSeed, onCreate, onUpdate }: {
  accounts: Account[]; workspace: LocalWorkspace; busy: boolean;
  onSeed: () => Promise<void>;
  onCreate: (command: Parameters<typeof createAccount>[0]) => Promise<void>;
  onUpdate: (command: Parameters<typeof updateAccount>[0]) => Promise<void>;
}) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [type, setType] = useState<AccountType>("asset");
  const [parentAccountId, setParentAccountId] = useState("");
  const [isPostable, setIsPostable] = useState(true);

  function resetForm() {
    setEditingId(null); setCode(""); setName(""); setType("asset"); setParentAccountId(""); setIsPostable(true);
  }

  function edit(account: Account) {
    setEditingId(account.id); setCode(account.code); setName(account.name); setType(account.accountType);
    setParentAccountId(account.parentAccountId ?? ""); setIsPostable(account.isPostable);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const common = {
      organizationId: workspace.organizationId, code, name, parentAccountId: parentAccountId || null,
      accountType: type, normalBalance: normalBalanceByType[type], isPostable,
    };
    if (editingId) {
      const current = accounts.find((account) => account.id === editingId);
      if (!current) return;
      await onUpdate({ ...common, accountId: editingId, isActive: current.isActive });
    } else {
      await onCreate(common);
    }
    resetForm();
  }

  async function toggleActive(account: Account) {
    await onUpdate({
      organizationId: workspace.organizationId, accountId: account.id, code: account.code, name: account.name,
      parentAccountId: account.parentAccountId, accountType: account.accountType, normalBalance: account.normalBalance,
      isPostable: account.isPostable, isActive: !account.isActive,
    });
    if (editingId === account.id) resetForm();
  }

  return <section className="accounting-grid accounting-grid--catalog">
    <form className="panel form-panel" onSubmit={(event) => void submit(event)}>
      <PanelTitle eyebrow={editingId ? "Editar cuenta" : "Nueva cuenta"} title={editingId ? "Actualizar catálogo" : "Agregar al catálogo"} />
      {accounts.length === 0 && <div className="seed-callout"><div><strong>Catálogo inicial recomendado</strong><p>Activos, pasivos, patrimonio, ingresos, costos y gastos con la jerarquía base aprobada.</p></div><button className="secondary-button" type="button" disabled={busy} onClick={() => void onSeed()}>Cargar catálogo base</button></div>}
      <div className="form-grid">
        <label className="field"><span>Código</span><input value={code} onChange={(event) => setCode(event.target.value)} placeholder="1.1.01" required /></label>
        <label className="field"><span>Nombre</span><input value={name} onChange={(event) => setName(event.target.value)} placeholder="Banco" required /></label>
        <label className="field"><span>Tipo</span><select value={type} onChange={(event) => setType(event.target.value as AccountType)}>{Object.entries(accountTypeLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <label className="field"><span>Naturaleza</span><input value={normalBalanceByType[type] === "debit" ? "Débito" : "Crédito"} readOnly /></label>
        <label className="field field--wide"><span>Cuenta padre</span><select value={parentAccountId} onChange={(event) => setParentAccountId(event.target.value)}><option value="">Sin cuenta padre</option>{accounts.filter((account) => account.id !== editingId).map((account) => <option key={account.id} value={account.id}>{account.code} · {account.name}</option>)}</select></label>
        <label className="check-field"><input type="checkbox" checked={isPostable} onChange={(event) => setIsPostable(event.target.checked)} /><span>Admite movimientos</span></label>
      </div>
      <div className="form-actions"><button className="primary-button" disabled={busy}>{editingId ? "Guardar cambios" : "Crear cuenta"}</button>{editingId && <button className="secondary-button" type="button" onClick={resetForm}>Cancelar</button>}</div>
    </form>
    <article className="panel table-panel">
      <PanelTitle eyebrow="Chart of Accounts" title="Catálogo de cuentas" meta={`${accounts.length} cuentas`} />
      <div className="table-scroll"><table className="data-table"><thead><tr><th>Código</th><th>Cuenta</th><th>Tipo</th><th>Naturaleza</th><th>Estado</th><th /></tr></thead><tbody>{accounts.length === 0 ? <EmptyRow columns={6} text="Aún no hay cuentas." /> : accounts.map((account) => <tr key={account.id}><td className="mono-cell">{account.code}</td><td><strong>{account.name}</strong>{account.parentAccountId && <small className="row-subtext">Subcuenta</small>}</td><td>{accountTypeLabels[account.accountType]}</td><td>{account.normalBalance === "debit" ? "Débito" : "Crédito"}</td><td><span className={account.isActive ? "status-pill status-pill--good" : "status-pill"}>{account.isActive ? (account.isPostable ? "Activa" : "Agrupadora") : "Inactiva"}</span></td><td><div className="row-actions"><button className="table-action" type="button" onClick={() => edit(account)}>Editar</button><button className="table-action" type="button" disabled={busy} onClick={() => void toggleActive(account)}>{account.isActive ? "Desactivar" : "Activar"}</button></div></td></tr>)}</tbody></table></div>
    </article>
  </section>;
}

function PeriodsPanel({ periods, workspace, busy, onCreate, onStatus }: {
  periods: AccountingPeriod[]; workspace: LocalWorkspace; busy: boolean;
  onCreate: (command: Parameters<typeof createAccountingPeriod>[0]) => Promise<void>;
  onStatus: (periodId: string, status: PeriodStatus) => Promise<void>;
}) {
  const year = new Date().getFullYear();
  const [name, setName] = useState(String(year));
  const [startsOn, setStartsOn] = useState(`${year}-01-01`);
  const [endsOn, setEndsOn] = useState(`${year}-12-31`);
  return <section className="accounting-grid accounting-grid--periods">
    <form className="panel form-panel" onSubmit={(event) => { event.preventDefault(); void onCreate({ organizationId: workspace.organizationId, name, startsOn, endsOn }); }}>
      <PanelTitle eyebrow="Control de períodos" title="Nuevo período" />
      <div className="form-grid"><label className="field field--wide"><span>Nombre</span><input value={name} onChange={(event) => setName(event.target.value)} required /></label><label className="field"><span>Inicio</span><input type="date" value={startsOn} onChange={(event) => setStartsOn(event.target.value)} required /></label><label className="field"><span>Fin</span><input type="date" value={endsOn} onChange={(event) => setEndsOn(event.target.value)} required /></label></div>
      <button className="primary-button" disabled={busy}>Crear período</button>
    </form>
    <article className="panel table-panel"><PanelTitle eyebrow="Posting control" title="Períodos contables" meta={`${periods.length} períodos`} /><div className="table-scroll"><table className="data-table"><thead><tr><th>Período</th><th>Rango</th><th>Estado</th><th>Control</th></tr></thead><tbody>{periods.length === 0 ? <EmptyRow columns={4} text="Crea un período antes de registrar asientos." /> : periods.map((period) => <tr key={period.id}><td><strong>{period.name}</strong></td><td>{period.startsOn} → {period.endsOn}</td><td><span className={period.status === "open" ? "status-pill status-pill--good" : period.status === "adjustment_only" ? "status-pill status-pill--warn" : "status-pill"}>{periodStatusLabels[period.status]}</span></td><td><select className="compact-select" value={period.status} disabled={busy} onChange={(event) => void onStatus(period.id, event.target.value as PeriodStatus)}><option value="open" disabled={period.status !== "open"}>Abierto</option><option value="adjustment_only">Solo ajustes</option><option value="closed">Cerrado</option></select></td></tr>)}</tbody></table></div></article>
  </section>;
}

function JournalPanel({ accounts, journal, drafts, workspace, busy, onCreate, onPost, onDeleteDraft, onReverse }: {
  accounts: Account[]; journal: JournalEntry[]; drafts: JournalEntry[]; workspace: LocalWorkspace; busy: boolean;
  onCreate: (command: Parameters<typeof createJournalEntry>[0]) => Promise<void>;
  onPost: (entryId: string) => Promise<void>;
  onDeleteDraft: (entryId: string) => Promise<void>;
  onReverse: (entry: JournalEntry) => Promise<void>;
}) {
  const postableAccounts = useMemo(() => accounts.filter((account) => account.isActive && account.isPostable), [accounts]);
  const [date, setDate] = useState(todayIsoLocal());
  const [description, setDescription] = useState("");
  const [kind, setKind] = useState<EntryKind>("ordinary");
  const [lines, setLines] = useState<LineDraft[]>([
    { accountId: "", debit: "", credit: "", description: "" },
    { accountId: "", debit: "", credit: "", description: "" },
  ]);

  const totals = useMemo(() => lines.reduce((result, line) => {
    try { if (line.debit) result.debit += parseMoneyMinor(line.debit); } catch { /* validation on submit */ }
    try { if (line.credit) result.credit += parseMoneyMinor(line.credit); } catch { /* validation on submit */ }
    return result;
  }, { debit: 0, credit: 0 }), [lines]);

  function patchLine(index: number, patch: Partial<LineDraft>) {
    setLines((current) => current.map((line, position) => position === index ? { ...line, ...patch } : line));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    await onCreate({
      organizationId: workspace.organizationId,
      date,
      description,
      kind,
      createdBy: workspace.userId,
      lines: lines.map((line) => ({
        accountId: line.accountId,
        description: line.description.trim() || null,
        debitMinor: line.debit ? parseMoneyMinor(line.debit) : 0,
        creditMinor: line.credit ? parseMoneyMinor(line.credit) : 0,
      })),
    });
    setDescription("");
    setLines([{ accountId: "", debit: "", credit: "", description: "" }, { accountId: "", debit: "", credit: "", description: "" }]);
  }

  return <div className="journal-stack">
    <form className="panel journal-form" onSubmit={(event) => void submit(event)}>
      <PanelTitle eyebrow="Partida doble" title="Nuevo asiento" meta={totals.debit === totals.credit && totals.debit > 0 ? "Cuadrado" : "Pendiente de cuadrar"} />
      <div className="journal-header-fields"><label className="field"><span>Fecha</span><input type="date" value={date} onChange={(event) => setDate(event.target.value)} required /></label><label className="field field--grow"><span>Descripción</span><input value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Descripción del asiento" required /></label><label className="field"><span>Tipo</span><select value={kind} onChange={(event) => setKind(event.target.value as EntryKind)}><option value="ordinary">Ordinario</option><option value="adjustment">Ajuste</option><option value="opening">Apertura</option><option value="closing">Cierre</option></select></label></div>
      <div className="journal-lines"><div className="journal-line journal-line--head"><span>Cuenta</span><span>Detalle</span><span>Debe</span><span>Haber</span><span /></div>{lines.map((line, index) => <div className="journal-line" key={index}><select value={line.accountId} onChange={(event) => patchLine(index, { accountId: event.target.value })} required><option value="">Seleccionar…</option>{postableAccounts.map((account) => <option key={account.id} value={account.id}>{account.code} · {account.name}</option>)}</select><input value={line.description} onChange={(event) => patchLine(index, { description: event.target.value })} placeholder="Opcional" /><input inputMode="decimal" value={line.debit} onChange={(event) => patchLine(index, { debit: event.target.value, credit: event.target.value ? "" : line.credit })} placeholder="0.00" /><input inputMode="decimal" value={line.credit} onChange={(event) => patchLine(index, { credit: event.target.value, debit: event.target.value ? "" : line.debit })} placeholder="0.00" /><button type="button" className="line-remove" disabled={lines.length <= 2} onClick={() => setLines((current) => current.filter((_, position) => position !== index))}>×</button></div>)}</div>
      <div className="journal-footer"><button type="button" className="secondary-button" onClick={() => setLines((current) => [...current, { accountId: "", debit: "", credit: "", description: "" }])}>Agregar línea</button><div className="journal-totals"><span>Debe <strong>{formatMoney(totals.debit, workspace.baseCurrency)}</strong></span><span>Haber <strong>{formatMoney(totals.credit, workspace.baseCurrency)}</strong></span><span className={totals.debit === totals.credit && totals.debit > 0 ? "balance-check balance-check--good" : "balance-check"}>{totals.debit === totals.credit && totals.debit > 0 ? "✓ Cuadrado" : `Diferencia ${formatMoney(Math.abs(totals.debit - totals.credit), workspace.baseCurrency)}`}</span></div><button className="primary-button" disabled={busy || postableAccounts.length < 2}>Guardar borrador</button></div>
    </form>

    <article className="panel table-panel"><PanelTitle eyebrow="Libro diario" title="Asientos del período" meta={`${journal.length} contabilizados / revertidos`} /><div className="table-scroll"><table className="data-table"><thead><tr><th>N.º</th><th>Fecha</th><th>Descripción</th><th>Cuenta</th><th>Débito</th><th>Crédito</th><th>Estado</th><th /></tr></thead><tbody>{journal.length === 0 ? <EmptyRow columns={8} text="No hay asientos contabilizados en el rango." /> : journal.flatMap((entry) => entry.lines.map((line, index) => { const account = accounts.find((item) => item.id === line.accountId); return <tr key={line.id} className={index === 0 ? "journal-entry-start" : undefined}><td className="mono-cell">{index === 0 ? entry.entryNumber ?? "—" : ""}</td><td>{index === 0 ? entry.date : ""}</td><td>{index === 0 && <><strong>{entry.description}</strong><small className="row-subtext">{entry.kind}</small></>}</td><td><strong>{account?.code ?? "?"}</strong><small className="row-subtext">{account?.name ?? line.accountId}{line.description ? ` · ${line.description}` : ""}</small></td><td className="money-cell">{line.debitMinor ? formatMoney(line.debitMinor, workspace.baseCurrency) : "—"}</td><td className="money-cell">{line.creditMinor ? formatMoney(line.creditMinor, workspace.baseCurrency) : "—"}</td><td>{index === 0 && <span className={entry.status === "posted" ? "status-pill status-pill--good" : "status-pill"}>{entryStatusLabels[entry.status]}</span>}</td><td>{index === 0 && entry.status === "posted" && <button className="table-action" disabled={busy} onClick={() => void onReverse(entry)}>Revertir</button>}</td></tr>; }))}</tbody></table></div></article>

    <DraftEntries drafts={drafts} accounts={accounts} currency={workspace.baseCurrency} busy={busy} onPost={onPost} onDelete={onDeleteDraft} />
  </div>;
}

function DraftEntries({ drafts, accounts, currency, busy, onPost, onDelete }: { drafts: JournalEntry[]; accounts: Account[]; currency: string; busy: boolean; onPost: (id: string) => Promise<void>; onDelete: (id: string) => Promise<void> }) {
  const accountMap = new Map(accounts.map((account) => [account.id, account]));
  return <article className="panel table-panel"><PanelTitle eyebrow="Bandeja de trabajo" title="Borradores" meta={`${drafts.length} pendientes`} /><div className="table-scroll"><table className="data-table"><thead><tr><th>Fecha</th><th>Descripción</th><th>Detalle</th><th>Debe</th><th>Haber</th><th /></tr></thead><tbody>{drafts.length === 0 ? <EmptyRow columns={6} text="No hay borradores pendientes." /> : drafts.map((entry) => { const debit = entry.lines.reduce((sum, line) => sum + line.debitMinor, 0); const credit = entry.lines.reduce((sum, line) => sum + line.creditMinor, 0); return <tr key={entry.id}><td>{entry.date}</td><td><strong>{entry.description}</strong><small className="row-subtext">{entry.kind}</small></td><td>{entry.lines.map((line) => <small className="row-subtext" key={line.id}>{accountMap.get(line.accountId)?.code ?? "?"} · {accountMap.get(line.accountId)?.name ?? line.accountId}</small>)}</td><td className="money-cell">{formatMoney(debit, currency)}</td><td className="money-cell">{formatMoney(credit, currency)}</td><td><div className="row-actions"><button className="table-action" disabled={busy || debit !== credit || debit <= 0} onClick={() => void onPost(entry.id)}>Contabilizar</button><button className="table-action table-action--danger" disabled={busy} onClick={() => void onDelete(entry.id)}>Eliminar</button></div></td></tr>; })}</tbody></table></div></article>;
}

function TrialBalancePanel({ rows, currency }: { rows: TrialBalanceRow[]; currency: string }) {
  const debit = rows.reduce((sum, row) => sum + row.debitMinor, 0);
  const credit = rows.reduce((sum, row) => sum + row.creditMinor, 0);
  return <article className="panel table-panel"><PanelTitle eyebrow="Accounting invariant" title="Balance de comprobación" meta={debit === credit ? "Débito = Crédito" : "Diferencia detectada"} /><div className="table-scroll"><table className="data-table"><thead><tr><th>Cuenta</th><th>Nombre</th><th>Débito</th><th>Crédito</th><th>Saldo</th></tr></thead><tbody>{rows.length === 0 ? <EmptyRow columns={5} text="No hay movimientos en el rango." /> : rows.map((row) => <tr key={row.accountId}><td className="mono-cell">{row.accountCode}</td><td>{row.accountName}</td><td className="money-cell">{formatMoney(row.debitMinor, currency)}</td><td className="money-cell">{formatMoney(row.creditMinor, currency)}</td><td className="money-cell"><strong>{formatMoney(row.balanceMinor, currency)}</strong></td></tr>)}</tbody><tfoot><tr><th colSpan={2}>Totales</th><th className="money-cell">{formatMoney(debit, currency)}</th><th className="money-cell">{formatMoney(credit, currency)}</th><th><span className={debit === credit ? "status-pill status-pill--good" : "status-pill status-pill--warn"}>{debit === credit ? "Cuadrado" : "Revisar"}</span></th></tr></tfoot></table></div></article>;
}

function LedgerPanel({ accounts, report, currency, selectedAccountId, onSelectAccount }: { accounts: Account[]; report: GeneralLedgerReport; currency: string; selectedAccountId: string; onSelectAccount: (id: string) => void }) {
  const selected = accounts.find((account) => account.id === selectedAccountId);
  return <article className="panel table-panel"><div className="ledger-header"><PanelTitle eyebrow="Libro mayor" title={selected ? `${selected.code} · ${selected.name}` : "Selecciona una cuenta"} /><label className="field ledger-account-select"><span>Cuenta</span><select value={selectedAccountId} onChange={(event) => onSelectAccount(event.target.value)}><option value="">Seleccionar…</option>{accounts.filter((account) => account.isPostable).map((account) => <option key={account.id} value={account.id}>{account.code} · {account.name}</option>)}</select></label></div>{selectedAccountId && <div className="ledger-balances"><span>Saldo inicial <strong>{formatMoney(report.openingBalanceMinor, currency)}</strong></span><span>Saldo final <strong>{formatMoney(report.closingBalanceMinor, currency)}</strong></span></div>}<div className="table-scroll"><table className="data-table"><thead><tr><th>Asiento</th><th>Fecha</th><th>Descripción</th><th>Débito</th><th>Crédito</th><th>Saldo</th></tr></thead><tbody>{!selectedAccountId ? <EmptyRow columns={6} text="Selecciona una cuenta para consultar sus movimientos." /> : report.rows.length === 0 ? <EmptyRow columns={6} text="La cuenta no tiene movimientos en el rango." /> : report.rows.map((row) => <tr key={`${row.entryId}-${row.date}-${row.debitMinor}-${row.creditMinor}`}><td className="mono-cell">{row.entryNumber}</td><td>{row.date}</td><td><strong>{row.description}</strong>{row.lineDescription && <small className="row-subtext">{row.lineDescription}</small>}</td><td className="money-cell">{row.debitMinor ? formatMoney(row.debitMinor, currency) : "—"}</td><td className="money-cell">{row.creditMinor ? formatMoney(row.creditMinor, currency) : "—"}</td><td className="money-cell"><strong>{formatMoney(row.runningBalanceMinor, currency)}</strong></td></tr>)}</tbody></table></div></article>;
}

function PanelTitle({ eyebrow, title, meta }: { eyebrow: string; title: string; meta?: string }) {
  return <div className="panel-title"><div><span className="panel__eyebrow">{eyebrow}</span><h3>{title}</h3></div>{meta && <span className="muted-chip">{meta}</span>}</div>;
}

function EmptyRow({ columns, text }: { columns: number; text: string }) {
  return <tr><td className="empty-table-cell" colSpan={columns}>{text}</td></tr>;
}
