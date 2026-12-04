import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
// Barlow and Barlow Condensed, bundled with the page (SIL Open Font License 1.1): nothing is fetched from a font service.
import "@fontsource/barlow/latin-400.css";
import "@fontsource/barlow/latin-500.css";
import "@fontsource/barlow-condensed/latin-400.css";
import "@fontsource/barlow-condensed/latin-500.css";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
