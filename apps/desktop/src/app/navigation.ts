export type NavigationIcon =
  | "dashboard"
  | "accounting"
  | "operations"
  | "banking"
  | "receivables"
  | "payables"
  | "assets"
  | "reports"
  | "fiscal"
  | "documents"
  | "audit"
  | "settings";

export type NavigationItem = {
  path: string;
  label: string;
  icon: NavigationIcon;
  phase: number;
  description: string;
};

export const navigationItems: readonly NavigationItem[] = [
  { path: "/dashboard", label: "Dashboard", icon: "dashboard", phase: 1, description: "Resumen financiero y operativo." },
  { path: "/contabilidad", label: "Contabilidad", icon: "accounting", phase: 2, description: "Catálogo, períodos, asientos, diario y mayor." },
  { path: "/importacion-contable", label: "Importación contable", icon: "documents", phase: 2, description: "Revisión e incorporación controlada de archivos contables." },
  { path: "/operaciones", label: "Operaciones", icon: "operations", phase: 3, description: "Ingresos, costos, gastos, pasivos y patrimonio." },
  { path: "/bancos", label: "Bancos", icon: "banking", phase: 4, description: "Cuentas financieras, importación y conciliación." },
  { path: "/cuentas-por-cobrar", label: "Cuentas por cobrar", icon: "receivables", phase: 3, description: "Documentos pendientes y cobros." },
  { path: "/cuentas-por-pagar", label: "Cuentas por pagar", icon: "payables", phase: 3, description: "Obligaciones, vencimientos y pagos." },
  { path: "/activos", label: "Activos", icon: "assets", phase: 3, description: "Activos fijos y depreciación." },
  { path: "/reportes", label: "Reportes", icon: "reports", phase: 5, description: "Estados financieros y exportaciones." },
  { path: "/fiscal", label: "Fiscal", icon: "fiscal", phase: 6, description: "Perfil, obligaciones y preparación fiscal Panamá." },
  { path: "/documentos", label: "Documentos", icon: "documents", phase: 7, description: "Facturas, recibos y documentos relacionados." },
  { path: "/auditoria", label: "Auditoría", icon: "audit", phase: 7, description: "Historial de cambios y acciones sensibles." },
  { path: "/configuracion", label: "Configuración", icon: "settings", phase: 1, description: "Preferencias locales y configuración del producto." },
] as const;

export const defaultRoute = "/dashboard";
