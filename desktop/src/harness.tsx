/**
 * The design harness. Development only -- never bundled.
 *
 * Vite's build input defaults to `index.html`, so `harness.html` is served by
 * the dev server and emitted by nothing. Its job is to put the real workspace
 * on screen against the fixtures the tests already use, so a screen can be
 * held up next to `docs/design/*.png` and compared without a backend, a
 * licence, or a signed-in user.
 *
 * Drive it with the query string: `?screen=bank&theme=dark`.
 */

import { createRoot } from "react-dom/client";

import "@fontsource-variable/inter";
import "@fontsource/ibm-plex-serif/400.css";
import "@fontsource/ibm-plex-serif/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";

import { markGuideSeen } from "./components/Guide";
import { SessionContext } from "./lib/session";
import type { SessionState } from "./lib/session";
import { Engagements } from "./views/Engagements";
import { SignIn } from "./views/SignIn";
import { Workspace, type Screen } from "./views/Workspace";
import * as fixtures from "./test/fixtures";
import "./index.css";

/* --- A backend, made of fixtures -------------------------------------------- */

/** Working files, which the shared test fixtures do not cover. */
const DATASETS = [
  {
    kind: "bank_statement",
    title: "Bank statement",
    describes: "Every movement on the account for the period",
    filename: "HBL_Statement_Jun25.xlsx",
    rows: 128,
    problems: [],
    mapping: "date -> Date, description -> Narration, amount -> Amount",
    uploaded_at: "2025-07-02T09:14:00",
    is_present: true,
  },
  {
    kind: "cash_book",
    title: "Cash book",
    describes: "The ledger side of the same account",
    filename: "CashBook_FY2025.xlsx",
    rows: 121,
    problems: ["row 44: no date"],
    mapping: "date -> Dt, description -> Particulars, amount -> Amt",
    uploaded_at: "2025-07-02T09:16:00",
    is_present: true,
  },
  {
    kind: "purchase_orders",
    title: "Purchase orders",
    describes: "Orders raised on suppliers",
    filename: "",
    rows: 0,
    problems: [],
    mapping: "",
    uploaded_at: "",
    is_present: false,
  },
  {
    kind: "goods_received",
    title: "Goods received notes",
    describes: "What actually arrived, and when",
    filename: "",
    rows: 0,
    problems: [],
    mapping: "",
    uploaded_at: "",
    is_present: false,
  },
  {
    kind: "general_ledger",
    title: "General ledger",
    describes: "Every posting in the period",
    filename: "GL_FY2025.csv",
    rows: 4812,
    problems: [],
    mapping: "ref -> Voucher, posted_at -> Posted, amount -> Amount",
    uploaded_at: "2025-07-03T11:02:00",
    is_present: true,
  },
];

const ROUTES: [RegExp, unknown][] = [
  [/\/health$/, fixtures.health],
  [/\/auth\/me$/, fixtures.me],
  [/\/engagements$/, [fixtures.engagement]],
  [/\/trial-balance$/, fixtures.trialBalance],
  [/\/pack$/, fixtures.pack],
  [/\/reconcile\/bank$/, fixtures.bankReconciliation],
  [/\/reconcile\/three-way$/, fixtures.threeWay],
  [/\/tax\/withholding$/, fixtures.withholding],
  [/\/analytics\/journals$/, fixtures.journalTests],
  [/\/analytics$/, []],
  [/\/history$/, []],
  [/\/datasets$/, DATASETS],
  [/\/team$/, []],
  [/\/engagements\/[^/]+$/, fixtures.engagement],
];

globalThis.fetch = (async (input: RequestInfo | URL) => {
  const url = typeof input === "string" ? input : input.toString();
  const path = url.replace(/^https?:\/\/[^/]+/, "").split("?")[0];
  const match = ROUTES.find(([pattern]) => pattern.test(path));

  if (!match) {
    console.warn("[harness] no fixture for", path);
    return new Response(JSON.stringify({ code: "not_found", message: "no fixture" }), {
      status: 404,
      headers: { "Content-Type": "application/json" },
    });
  }
  return new Response(JSON.stringify(match[1]), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}) as typeof fetch;

/* --- Mount ------------------------------------------------------------------ */

const params = new URLSearchParams(window.location.search);
const screen = (params.get("screen") ?? "compilation") as Screen;

// Pinned, not merely applied. The top bar mounts `useTheme`, which resolves
// "system" against `prefers-color-scheme` -- and a headless browser reports
// dark, so an unpinned harness screenshots the wrong theme and the class gets
// overwritten a frame after it is set.
const theme = params.get("theme") === "dark" ? "dark" : "light";

// The guide opens itself on a machine that has never seen it, which in a fresh
// headless profile is every screenshot. Marked seen unless it is the thing
// being looked at: `?guide=1`.
if (!params.get("guide")) {
  markGuideSeen();
} else {
  try {
    window.localStorage.removeItem("ledgeriq.guide.seen");
  } catch {
    // Nothing to clear.
  }
}
try {
  window.localStorage.setItem("ledgeriq.theme", theme);
} catch {
  // Storage blocked. The class below still holds for this render.
}
document.documentElement.classList.toggle("dark", theme === "dark");

const session: SessionState = {
  user: fixtures.me,
  health: fixtures.health,
  signOut: () => undefined,
  refreshHealth: () => undefined,
};

const container = document.getElementById("root");
if (!container) throw new Error("harness.html is missing its root element");

/** The two screens that live outside the workspace, addressed by the same flag. */
function Harnessed() {
  if (screen === ("sign-in" as string)) {
    return <SignIn health={fixtures.health} onSignedIn={() => undefined} />;
  }
  if (screen === ("engagements" as string)) {
    return (
      <Engagements
        onOpen={() => undefined}
        onAdmin={() => undefined}
        onChangePassword={() => undefined}
      />
    );
  }
  return (
    <Workspace
      engagement={fixtures.engagement}
      engagements={[fixtures.engagement]}
      initialScreen={screen}
      initialSelectedCode={params.get("select") ?? undefined}
      onClose={() => undefined}
      onSwitch={() => undefined}
      onChangePassword={() => undefined}
    />
  );
}

createRoot(container).render(
  <SessionContext.Provider value={session}>
    <Harnessed />
  </SessionContext.Provider>,
);

/* --- Run the module ---------------------------------------------------------
   Every review module opens on the form that runs it, so a screenshot taken on
   mount catches the form and never the report -- which is the half worth
   comparing against the prototype. Rather than adding an "already run" prop to
   four views to serve the harness, the harness presses the button, which is
   what a person would do. */

const RUN = /^(Reconcile|Run matching|Review withholding|Run tests)$/;

/**
 * Type into a React-controlled input.
 *
 * Assigning to `.value` sets the property React is already tracking, so React
 * sees no change and the state behind the field never updates. Calling the
 * prototype's own setter writes past that tracker, which is what makes the
 * subsequent `input` event look like a keystroke.
 */
function fill(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(
    HTMLInputElement.prototype,
    "value",
  )?.set;
  setter?.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

function runModule(attempt = 0) {
  // Bank reconciliation will not run without the two balances, and the figures
  // it wants are already sitting in the placeholders as examples.
  for (const input of document.querySelectorAll("input")) {
    if (!input.value && input.placeholder && /^[\d.,]+$/.test(input.placeholder)) {
      fill(input, input.placeholder);
    }
  }

  const button = [...document.querySelectorAll("button")].find(
    (node) => RUN.test((node.textContent ?? "").trim()) && !node.disabled,
  );
  if (button) {
    button.click();
    return;
  }
  // The form needs the trial balance to arrive before it enables its button.
  if (attempt < 40) window.setTimeout(() => runModule(attempt + 1), 50);
}

window.setTimeout(runModule, 100);
