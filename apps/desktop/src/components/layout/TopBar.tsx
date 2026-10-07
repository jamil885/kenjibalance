import { useCallback, useEffect, useState } from "react";
import type { NavigationItem } from "../../app/navigation";
import { useTheme } from "../../app/theme";
import { getLocalWorkspace, listAccountingPeriods } from "../../services/backend";
import { Icon } from "../ui/Icon";

type TopBarProps = {
  currentItem: NavigationItem;
};

export function TopBar({ currentItem }: TopBarProps) {
  const { theme, toggleTheme } = useTheme();
  const [organization, setOrganization] = useState("Sin configurar");
  const [period, setPeriod] = useState("Sin período abierto");

  const loadContext = useCallback(async () => {
    try {
      const workspace = await getLocalWorkspace();
      if (!workspace) {
        setOrganization("Sin configurar");
        setPeriod("Sin período abierto");
        return;
      }
      setOrganization(workspace.organizationName);
      const periods = await listAccountingPeriods(workspace.organizationId);
      const active = periods.find((item) => item.status === "open") ?? periods.find((item) => item.status === "adjustment_only");
      setPeriod(active ? `${active.name} · ${active.status === "open" ? "Abierto" : "Solo ajustes"}` : "Sin período abierto");
    } catch {
      setOrganization("Contexto local");
      setPeriod("No disponible");
    }
  }, []);

  useEffect(() => {
    void loadContext();
    window.addEventListener("kenjibalance:context-changed", loadContext);
    return () => window.removeEventListener("kenjibalance:context-changed", loadContext);
  }, [loadContext]);

  return (
    <header className="topbar">
      <div className="topbar__page">
        <span className="topbar__eyebrow">KenjiBalance</span>
        <h1>{currentItem.label}</h1>
      </div>

      <div className="topbar__context" aria-label="Contexto actual">
        <div className="context-pill">
          <span>Organización</span>
          <strong>{organization}</strong>
        </div>
        <div className="context-pill">
          <span>Período</span>
          <strong>{period}</strong>
        </div>
        <button type="button" className="icon-button" onClick={toggleTheme} aria-label="Cambiar tema">
          <Icon name={theme === "light" ? "moon" : "sun"} />
        </button>
      </div>
    </header>
  );
}
