import { FormEvent, useMemo, useState } from "react";
import {
  refreshTrialAccess,
  requestTrialCode,
  startTrialAccess,
  type AccessStatus,
} from "../services/backend";

function humanError(error: unknown): string {
  const raw = String(error);
  const separator = raw.indexOf("|");
  const code = separator >= 0 ? raw.slice(0, separator) : "";
  const message = separator >= 0 ? raw.slice(separator + 1) : raw;

  if (code === "TRIAL_NOT_ELIGIBLE") {
    return "Este correo o dispositivo ya utilizó su prueba de KenjiBalance.";
  }
  if (code === "SERVER_UNREACHABLE") {
    return "No se pudo contactar el servicio de KenjiBalance. Verifica tu conexión a Internet.";
  }
  if (code === "VERIFICATION_INVALID") {
    return "El código no es válido o ya expiró.";
  }
  if (code === "VERIFICATION_COOLDOWN") {
    return "Espera un momento antes de solicitar otro código.";
  }
  if (code === "VERIFICATION_ATTEMPTS_EXCEEDED") {
    return "Se alcanzó el máximo de intentos. Solicita un nuevo código.";
  }
  if (code === "TRIAL_EXPIRED") {
    return "Tu prueba de KenjiBalance ya finalizó.";
  }
  return message || "No se pudo completar la operación.";
}

function formatDate(value: string | null): string | null {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function AccessGatePage({
  status,
  onAccessGranted,
}: {
  status: AccessStatus;
  onAccessGranted: (next: AccessStatus) => void;
}) {
  const [email, setEmail] = useState("");
  const [verificationId, setVerificationId] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(status.message);
  const expiry = useMemo(() => formatDate(status.trialExpiresAt), [status.trialExpiresAt]);

  async function sendCode(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await requestTrialCode(email.trim());
      setVerificationId(result.verificationId);
      setCode("");
    } catch (reason) {
      setError(humanError(reason));
    } finally {
      setBusy(false);
    }
  }

  async function activateTrial(event: FormEvent) {
    event.preventDefault();
    if (!verificationId) return;
    setBusy(true);
    setError(null);
    try {
      const next = await startTrialAccess(verificationId, email.trim(), code);
      onAccessGranted(next);
    } catch (reason) {
      setError(humanError(reason));
    } finally {
      setBusy(false);
    }
  }

  async function verifyNow() {
    setBusy(true);
    setError(null);
    try {
      const next = await refreshTrialAccess();
      onAccessGranted(next);
    } catch (reason) {
      setError(humanError(reason));
    } finally {
      setBusy(false);
    }
  }

  if (status.status === "TRIAL_EXPIRED") {
    return (
      <main className="license-gate">
        <section className="panel license-card">
          <p className="section-kicker">KenjiBalance</p>
          <h2>Tu prueba ha finalizado</h2>
          <p>
            Para continuar utilizando KenjiBalance necesitas una licencia. Tus datos locales
            permanecen intactos.
          </p>
          {expiry && <p className="license-meta">La prueba terminó el {expiry}.</p>}
          <div className="license-actions">
            <button className="primary-button" disabled title="Se conectará con el checkout">
              Comprar KenjiBalance
            </button>
            <button className="secondary-button" disabled title="Se conectará con la activación">
              Ya tengo una licencia
            </button>
          </div>
        </section>
      </main>
    );
  }

  if (status.status === "ONLINE_REQUIRED") {
    return (
      <main className="license-gate">
        <section className="panel license-card">
          <p className="section-kicker">Verificación necesaria</p>
          <h2>Conéctate para continuar</h2>
          <p>{status.message ?? "KenjiBalance necesita verificar tu prueba por Internet."}</p>
          {error && <div className="inline-alert inline-alert--error" role="alert">{error}</div>}
          <button className="primary-button" onClick={verifyNow} disabled={busy}>
            {busy ? "Verificando…" : "Verificar ahora"}
          </button>
        </section>
      </main>
    );
  }

  if (status.status === "CONFIGURATION_ERROR") {
    return (
      <main className="license-gate">
        <section className="panel license-card">
          <p className="section-kicker">KenjiBalance</p>
          <h2>No se pudo verificar el acceso</h2>
          <p>{status.message ?? "La configuración de licencias no está disponible."}</p>
        </section>
      </main>
    );
  }

  return (
    <main className="license-gate">
      <section className="panel license-card">
        <p className="section-kicker">KenjiBalance</p>
        <h2>Prueba KenjiBalance durante 14 días</h2>
        <p>
          La prueba es única por correo verificado y dispositivo. No necesitas tarjeta de crédito.
        </p>

        {!verificationId ? (
          <form className="license-form" onSubmit={sendCode}>
            <label className="field">
              <span>Correo electrónico</span>
              <input
                autoFocus
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
                autoComplete="email"
                placeholder="tu@correo.com"
              />
            </label>
            {error && <div className="inline-alert inline-alert--error" role="alert">{error}</div>}
            <button className="primary-button" disabled={busy || !email.trim()}>
              {busy ? "Enviando…" : "Enviar código y comenzar"}
            </button>
          </form>
        ) : (
          <form className="license-form" onSubmit={activateTrial}>
            <p className="license-meta">
              Enviamos un código de 6 dígitos a <strong>{email}</strong>.
            </p>
            <label className="field">
              <span>Código de verificación</span>
              <input
                autoFocus
                inputMode="numeric"
                pattern="[0-9]{6}"
                maxLength={6}
                value={code}
                onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))}
                required
                autoComplete="one-time-code"
                placeholder="000000"
              />
            </label>
            {error && <div className="inline-alert inline-alert--error" role="alert">{error}</div>}
            <div className="license-actions">
              <button className="primary-button" disabled={busy || code.length !== 6}>
                {busy ? "Verificando…" : "Activar prueba"}
              </button>
              <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  setVerificationId(null);
                  setCode("");
                  setError(null);
                }}
                disabled={busy}
              >
                Cambiar correo
              </button>
            </div>
          </form>
        )}

        <div className="license-divider" />
        <button className="secondary-button" disabled title="Se conectará con la activación">
          Ya tengo una licencia
        </button>
      </section>
    </main>
  );
}
