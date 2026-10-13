import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

// Self-hosted. The product's whole claim is that it runs with no network, so
// a stylesheet from a font CDN would be a lie in the <head> -- and on a firm's
// air-gapped machine it would simply render in the fallback face.
// Inter is the interface face: the prototype is set in a neutral grotesque and
// draws every figure with tabular sans numerals rather than a monospace.
import "@fontsource-variable/inter";
// The serif survives for the one register the prototype never opens -- the
// face of a filed statement. See the note on `--font-serif` in index.css.
import "@fontsource/ibm-plex-serif/400.css";
import "@fontsource/ibm-plex-serif/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";

import App from "./App";
import { bootstrapTheme } from "./lib/theme";
import "./index.css";

bootstrapTheme();

const container = document.getElementById("root");
if (!container) throw new Error("index.html is missing its root element");

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
