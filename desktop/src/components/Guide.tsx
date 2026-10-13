import { useEffect, useState } from "react";
import {
  ArrowRight,
  FileSpreadsheet,
  Landmark,
  Package,
  Receipt,
  ScrollText,
  Table2,
  X,
} from "lucide-react";

import type { Screen } from "../views/Workspace";
import { Button, Eyebrow } from "./ui";

/**
 * How the product works, said once, in order.
 *
 * The interface is dense by design -- it is a working tool for a task that is
 * itself dense -- but density assumes the reader already knows what they are
 * looking at, and a first-time user does not. Nothing on the workspace answers
 * "what am I supposed to do first", because every pane is busy answering a
 * narrower question very well.
 *
 * So this says it plainly: three phases, what happens in each, what the person
 * does, and what the machine does. It opens itself once per installation and
 * is available from the top bar and the command console afterwards.
 *
 * Deliberately not a tour with highlighted cut-outs stepping around the
 * screen. A tour has to be sat through and cannot be consulted; a page can be
 * reopened at the moment the question actually arises, which for this product
 * is usually three days in, at the point somebody hits an exception.
 */
const SEEN_KEY = "ledgeriq.guide.seen";

interface Step {
  phase: string;
  title: string;
  you: string;
  machine: string;
  screen: Screen;
  icon: typeof Table2;
}

const STEPS: Step[] = [
  {
    phase: "Phase 1 · Get the figures in",
    title: "Read the trial balance",
    you: "Open a scanned or exported trial balance from the source pane on the left.",
    machine:
      "It is read on this machine — a PDF text layer or a spreadsheet directly, a scan through the model — and every figure keeps a note of the page and position it came from.",
    screen: "compilation",
    icon: FileSpreadsheet,
  },
  {
    phase: "Phase 1 · Get the figures in",
    title: "Check what it made of the page",
    you: "Scan the middle grid. Anything the model was unsure of is marked, and you can correct any figure in place.",
    machine:
      "Debits and credits are totalled and the difference is shown in the bar along the bottom. If they do not agree, the solver works out which single figure could explain it — and says so when more than one could.",
    screen: "compilation",
    icon: Table2,
  },
  {
    phase: "Phase 2 · Add the evidence",
    title: "Give the checks their documents",
    you: "Go to Ingest & scan. Each card names the documents that check needs — drop them on it.",
    machine:
      "Your column headings are matched automatically, and the pre-flight pane reports what was read, what was skipped, and which headings it could not find.",
    screen: "working-files",
    icon: Landmark,
  },
  {
    phase: "Phase 2 · Add the evidence",
    title: "Run the checks that are ready",
    you: "Bank reconciliation, three-way matching, tax review, journal testing — run whichever have their documents.",
    machine:
      "Each produces a list of exceptions with the rows behind them, not a score. Nothing is hidden because it looked unimportant.",
    screen: "bank",
    icon: Package,
  },
  {
    phase: "Phase 3 · Produce the pack",
    title: "Map the chart to the Fifth Schedule",
    you: "Confirm the reporting line for each account. The inspector on the right explains why each one was mapped where it was.",
    machine:
      "Classification is proposed from the account names and the balances, with a confidence against each. You have the final say on every one.",
    screen: "compilation",
    icon: ScrollText,
  },
  {
    phase: "Phase 3 · Produce the pack",
    title: "Finalise and export",
    you: "Clear the exceptions listed in the bottom bar, then finalise and export the audit pack.",
    machine:
      "The workbook carries the statements, the notes, the journals and the full history of every correction and who made it.",
    screen: "compilation",
    icon: Receipt,
  },
];

/** Whether this installation has been shown the guide. */
export function guideSeen(): boolean {
  try {
    return window.localStorage.getItem(SEEN_KEY) === "1";
  } catch {
    // Storage blocked. Better to not offer it than to open it every launch.
    return true;
  }
}

export function markGuideSeen(): void {
  try {
    window.localStorage.setItem(SEEN_KEY, "1");
  } catch {
    // The guide will offer itself again next launch. That is the harmless
    // failure of the two.
  }
}

export function Guide({
  open,
  onClose,
  onGo,
}: {
  open: boolean;
  onClose: () => void;
  /** Take the reader to the screen a step describes. */
  onGo?: (screen: Screen) => void;
}) {
  const [at, setAt] = useState(0);

  useEffect(() => {
    if (open) setAt(0);
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const step = STEPS[at];
  const Icon = step.icon;
  const last = at === STEPS.length - 1;

  function dismiss() {
    markGuideSeen();
    onClose();
  }

  return (
    <div
      className="scrim fixed inset-0 z-50 flex items-center justify-center bg-canvas/70 p-6"
      onMouseDown={dismiss}
      role="presentation"
    >
      <div
        className="palette glass flex max-h-[84vh] w-full max-w-[46rem] flex-col overflow-hidden rounded-2xl shadow-[var(--shadow-lift)]"
        onMouseDown={(event) => event.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-labelledby="guide-title"
      >
        <header className="flex items-start gap-3 border-b border-ink-200 px-6 py-4">
          <div className="min-w-0 flex-1">
            <Eyebrow>How LedgerIQ works</Eyebrow>
            <p className="mt-1.5 text-ink-600">
              Six steps, from a scanned page to a signed pack. Roughly ten minutes
              on a file you know.
            </p>
          </div>
          <button
            onClick={dismiss}
            aria-label="Close"
            className="-mt-1 -mr-2 rounded-md p-1.5 text-ink-500 transition-colors hover:bg-ink-100 hover:text-ink-900"
          >
            <X className="h-4 w-4" />
          </button>
        </header>

        <div className="min-h-0 flex-1 overflow-auto px-6 py-5">
          {/* Keyed on the step, so the content arrives rather than swapping. */}
          <div key={at} className="screen-swap">
            <p className="text-2xs tracking-[0.18em] text-ink-500 uppercase">{step.phase}</p>

            <h2
              id="guide-title"
              className="mt-2 flex items-center gap-3 font-serif text-2xl font-semibold tracking-[-0.022em] text-ink-900"
            >
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-brand/12 text-brand-ink">
                <Icon className="h-4 w-4" strokeWidth={1.75} />
              </span>
              {step.title}
            </h2>

            <dl className="mt-5 grid gap-4 sm:grid-cols-2">
              <Half term="What you do" body={step.you} tone="you" />
              <Half term="What it does" body={step.machine} tone="machine" />
            </dl>

            {onGo && (
              <button
                onClick={() => {
                  markGuideSeen();
                  onGo(step.screen);
                  onClose();
                }}
                className="group mt-5 flex items-center gap-1.5 text-ink-800 hover:text-ink-900"
              >
                Take me there
                <ArrowRight className="h-3.5 w-3.5 transition-transform duration-150 group-hover:translate-x-0.5" />
              </button>
            )}
          </div>
        </div>

        <footer className="flex items-center gap-3 border-t border-ink-200 px-6 py-3.5">
          {/* Every step is reachable directly. A reader coming back for the
              one thing they forgot should not have to click through five. */}
          <ol className="flex items-center gap-1.5" aria-label="Steps">
            {STEPS.map((entry, index) => (
              <li key={entry.title}>
                <button
                  onClick={() => setAt(index)}
                  aria-label={`Step ${index + 1}: ${entry.title}`}
                  aria-current={index === at}
                  className={`h-1.5 rounded-full transition-all duration-300 ease-[var(--ease-out-quick)] ${
                    index === at ? "w-6 bg-brand" : "w-1.5 bg-ink-300 hover:bg-ink-400"
                  }`}
                />
              </li>
            ))}
          </ol>

          <span className="tabular ml-1 text-xs text-ink-500">
            {at + 1} of {STEPS.length}
          </span>

          <div className="ml-auto flex items-center gap-2">
            <Button onClick={() => setAt((index) => Math.max(0, index - 1))} disabled={at === 0}>
              Back
            </Button>
            {last ? (
              <Button primary onClick={dismiss}>
                Start working
              </Button>
            ) : (
              <Button primary onClick={() => setAt((index) => index + 1)}>
                Next
              </Button>
            )}
          </div>
        </footer>
      </div>
    </div>
  );
}

/**
 * One half of the split.
 *
 * The two columns are the whole argument of the product: the person decides,
 * the machine reads and arithmetics. Setting them side by side on every step
 * means nobody has to be told that separately -- six screens of it and the
 * division is obvious.
 */
function Half({ term, body, tone }: { term: string; body: string; tone: "you" | "machine" }) {
  return (
    <div
      className={`rounded-lg border-l-2 py-0.5 pl-3.5 ${
        tone === "you" ? "border-champagne" : "border-brand"
      }`}
    >
      <dt className="text-2xs tracking-[0.16em] text-ink-500 uppercase">{term}</dt>
      <dd className="mt-1.5 leading-relaxed text-ink-700">{body}</dd>
    </div>
  );
}
