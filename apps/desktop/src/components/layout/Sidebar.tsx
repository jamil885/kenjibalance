import { useEffect, useState } from "react";
import { navigationItems } from "../../app/navigation";
import { Icon } from "../ui/Icon";

type SidebarProps = {
  route: string;
  onNavigate: (path: string) => void;
};

const collapsedStorageKey = "kenjibalance.sidebar.collapsed";

export function Sidebar({ route, onNavigate }: SidebarProps) {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(collapsedStorageKey) === "true");

  useEffect(() => {
    localStorage.setItem(collapsedStorageKey, String(collapsed));
  }, [collapsed]);

  return (
    <aside className={collapsed ? "sidebar sidebar--collapsed" : "sidebar"}>
      <div className="sidebar__brand">
        <div className="brand-mark" aria-hidden="true">L</div>
        {!collapsed && (
          <div className="brand-copy">
            <strong>KenjiBalance</strong>
            <span>Contabilidad profesional</span>
          </div>
        )}
      </div>

      <nav className="sidebar__nav" aria-label="Navegación principal">
        {navigationItems.map((item) => {
          const active = item.path === route;
          return (
            <button
              type="button"
              key={item.path}
              className={active ? "nav-item nav-item--active" : "nav-item"}
              aria-current={active ? "page" : undefined}
              title={collapsed ? item.label : undefined}
              onClick={() => onNavigate(item.path)}
            >
              <span className="nav-item__icon"><Icon name={item.icon} /></span>
              {!collapsed && <span>{item.label}</span>}
            </button>
          );
        })}
      </nav>

      <div className="sidebar__footer">
        <button
          type="button"
          className="collapse-button"
          onClick={() => setCollapsed((value) => !value)}
          aria-label={collapsed ? "Expandir navegación" : "Contraer navegación"}
        >
          <span className={collapsed ? "collapse-button__icon collapse-button__icon--collapsed" : "collapse-button__icon"}>
            <Icon name="chevron" size={17} />
          </span>
          {!collapsed && <span>Contraer</span>}
        </button>
      </div>
    </aside>
  );
}
