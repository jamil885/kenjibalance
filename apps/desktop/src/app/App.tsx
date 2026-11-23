import { useEffect, useState } from "react";
import { AppShell } from "../components/layout/AppShell";
import { AccountingPage } from "../pages/AccountingPage";
import { AccountingImportPage } from "../pages/AccountingImportPage";
import { AccessGatePage } from "../pages/AccessGatePage";
import { AssetsPage } from "../pages/AssetsPage";
import { AuditPage } from "../pages/AuditPage";
import { BankingPage } from "../pages/BankingPage";
import { DashboardPage } from "../pages/DashboardPage";
import { DocumentsPage } from "../pages/DocumentsPage";
import { FiscalPage } from "../pages/FiscalPage";
import { OnboardingPage } from "../pages/OnboardingPage";
import { OpenItemsPage } from "../pages/OpenItemsPage";
import { OperationsPage } from "../pages/OperationsPage";
import { PlaceholderPage } from "../pages/PlaceholderPage";
import { ReportsPage } from "../pages/ReportsPage";
import { SettingsPage } from "../pages/SettingsPage";
import { UnlockPage } from "../pages/UnlockPage";
import {
  getAccessStatus,
  getFoundationStatus,
  getLocalWorkspace,
  hasLocalPassword,
  refreshTrialAccess,
  type AccessStatus,
  type FoundationStatus,
  type LocalWorkspace,
} from "../services/backend";
import { useHashRoute } from "./useHashRoute";

export function App() {
  const { route, currentItem, navigate } = useHashRoute();
  const [accessStatus, setAccessStatus] = useState<AccessStatus | null>(null);
  const [foundationStatus, setFoundationStatus] = useState<FoundationStatus | null>(null);
  const [workspace, setWorkspace] = useState<LocalWorkspace | null | undefined>(undefined);
  const [backendAvailable, setBackendAvailable] = useState(false);
  const [authRequired, setAuthRequired] = useState<boolean | undefined>(undefined);
  const [unlocked, setUnlocked] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getAccessStatus()
      .then((status) => {
        if (!cancelled) setAccessStatus(status);
      })
      .catch((error) => {
        if (!cancelled) {
          setAccessStatus({
            status: "CONFIGURATION_ERROR",
            trialExpiresAt: null,
            leaseExpiresAt: null,
            message: String(error),
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (accessStatus?.status !== "LICENSE_ACTIVE") return;
    let cancelled = false;
    import("../services/backend")
      .then(({ validatePaidLicense }) => validatePaidLicense())
      .then((status) => {
        if (!cancelled) setAccessStatus(status);
      })
      .catch(() => {
        // A paid, locally verified perpetual license remains usable when offline.
      });
    return () => {
      cancelled = true;
    };
  }, [accessStatus?.status]);

  useEffect(() => {
    if (accessStatus?.status !== "TRIAL_ACTIVE" || !accessStatus.leaseExpiresAt) return;

    const leaseExpiry = Date.parse(accessStatus.leaseExpiresAt);
    if (Number.isNaN(leaseExpiry)) return;

    let cancelled = false;
    const refreshDelay = Math.max(1_000, leaseExpiry - Date.now() - 15 * 60 * 1_000);
    const expiryDelay = Math.max(1_000, leaseExpiry - Date.now() + 1_000);

    const refreshTimer = window.setTimeout(() => {
      refreshTrialAccess()
        .then((status) => {
          if (!cancelled) setAccessStatus(status);
        })
        .catch(() => {
          // The current signed lease remains usable until its exact expiry.
        });
    }, refreshDelay);

    const expiryTimer = window.setTimeout(() => {
      getAccessStatus()
        .then((status) => {
          if (!cancelled) setAccessStatus(status);
        })
        .catch((error) => {
          if (!cancelled) {
            setAccessStatus({
              status: "ONLINE_REQUIRED",
              trialExpiresAt: accessStatus.trialExpiresAt,
              leaseExpiresAt: accessStatus.leaseExpiresAt,
              message: String(error),
            });
          }
        });
    }, expiryDelay);

    return () => {
      cancelled = true;
      window.clearTimeout(refreshTimer);
      window.clearTimeout(expiryTimer);
    };
  }, [accessStatus]);

  useEffect(() => {
    if (accessStatus?.status !== "TRIAL_ACTIVE" && accessStatus?.status !== "LICENSE_ACTIVE") return;

    let cancelled = false;
    Promise.all([getFoundationStatus(), getLocalWorkspace()])
      .then(([status, ws]) => {
        if (cancelled) return;
        setFoundationStatus(status);
        setWorkspace(ws);
        setBackendAvailable(true);
        if (ws) {
          hasLocalPassword(ws.userId).then((value) => {
            if (!cancelled) {
              setAuthRequired(value);
              setUnlocked(!value);
            }
          });
        } else {
          setAuthRequired(false);
          setUnlocked(true);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setBackendAvailable(false);
          setWorkspace(null);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [accessStatus?.status]);

  if (!accessStatus) {
    return (
      <main className="startup-state" aria-live="polite">
        <div className="loading-ring" />
        <strong>Verificando acceso a KenjiBalance…</strong>
      </main>
    );
  }

  if (accessStatus.status !== "TRIAL_ACTIVE" && accessStatus.status !== "LICENSE_ACTIVE") {
    return <AccessGatePage status={accessStatus} onAccessGranted={setAccessStatus} />;
  }

  if (workspace === undefined) {
    return (
      <main className="startup-state" aria-live="polite">
        <div className="loading-ring" />
        <strong>Inicializando KenjiBalance…</strong>
      </main>
    );
  }

  if (!workspace) {
    return (
      <OnboardingPage
        onCreated={(ws) => {
          setWorkspace(ws);
          setAuthRequired(false);
          setUnlocked(true);
          navigate("/dashboard");
        }}
      />
    );
  }

  if (authRequired === undefined) {
    return (
      <main className="startup-state" aria-live="polite">
        <div className="loading-ring" />
        <strong>Verificando seguridad local…</strong>
      </main>
    );
  }

  if (authRequired && !unlocked) {
    return <UnlockPage workspace={workspace} onUnlocked={() => setUnlocked(true)} />;
  }

  let page = <PlaceholderPage item={currentItem} />;
  if (route === "/dashboard") {
    page = (
      <DashboardPage
        foundationStatus={foundationStatus}
        backendAvailable={backendAvailable}
      />
    );
  } else if (route === "/contabilidad") page = <AccountingPage />;
  else if (route === "/importacion-contable") page = <AccountingImportPage />;
  else if (route === "/operaciones") page = <OperationsPage />;
  else if (route === "/bancos") page = <BankingPage />;
  else if (route === "/cuentas-por-cobrar") page = <OpenItemsPage mode="receivable" />;
  else if (route === "/cuentas-por-pagar") page = <OpenItemsPage mode="payable" />;
  else if (route === "/activos") page = <AssetsPage />;
  else if (route === "/reportes") page = <ReportsPage />;
  else if (route === "/fiscal") page = <FiscalPage />;
  else if (route === "/documentos") page = <DocumentsPage />;
  else if (route === "/auditoria") page = <AuditPage />;
  else if (route === "/configuracion") page = <SettingsPage />;

  return (
    <>
      <a className="skip-link" href="#main-content">
        Saltar al contenido
      </a>
      <AppShell route={route} currentItem={currentItem} onNavigate={navigate}>
        {page}
      </AppShell>
    </>
  );
}
