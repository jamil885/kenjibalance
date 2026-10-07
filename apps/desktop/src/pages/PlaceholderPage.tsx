import type { NavigationItem } from "../app/navigation";

export function PlaceholderPage({ item }: { item: NavigationItem }) {
  return (
    <div className="page-stack">
      <section className="page-heading">
        <div>
          <p className="section-kicker">Módulo</p>
          <h2>{item.label}</h2>
          <p>{item.description}</p>
        </div>
        <span className="phase-badge">Planificado · Fase {item.phase}</span>
      </section>

      <article className="panel module-placeholder">
        <div className="module-placeholder__mark" aria-hidden="true">{item.phase}</div>
        <div>
          <h3>Espacio reservado, sin lógica adelantada</h3>
          <p>
            La navegación existe desde Foundation para estabilizar el shell. La lógica de este módulo se implementará
            únicamente cuando corresponda a su fase.
          </p>
        </div>
      </article>
    </div>
  );
}
