import type { PropsWithChildren } from "react";
import type { NavigationItem } from "../../app/navigation";
import { Sidebar } from "./Sidebar";
import { TopBar } from "./TopBar";

type AppShellProps = PropsWithChildren<{
  route: string;
  currentItem: NavigationItem;
  onNavigate: (path: string) => void;
}>;

export function AppShell({ route, currentItem, onNavigate, children }: AppShellProps) {
  return (
    <div className="app-shell">
      <Sidebar route={route} onNavigate={onNavigate} />
      <div className="app-shell__body">
        <TopBar currentItem={currentItem} />
        <main id="main-content" className="app-content" tabIndex={-1}>{children}</main>
      </div>
    </div>
  );
}
