import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./app/App";
import { ThemeProvider } from "./app/theme";
import { ErrorBoundary } from "./components/ErrorBoundary";
import "./styles/tokens.css";
import "./styles/global.css";
import "./styles/shell.css";
import "./styles/dashboard.css";
import "./styles/accounting.css";
import "./styles/operations.css";
import "./styles/banking.css";
import "./styles/polish.css";
import "./styles/license.css";

const root = document.getElementById("root");

if (!root) {
  throw new Error("No se encontró el elemento raíz de KenjiBalance.");
}

createRoot(root).render(
  <StrictMode>
    <ErrorBoundary><ThemeProvider>
      <App />
    </ThemeProvider></ErrorBoundary>
  </StrictMode>,
);
