import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Landmark,
  Package,
  Receipt,
  Upload as UploadIcon,
} from "lucide-react";

import { ApiError, api } from "../lib/api";
import type { DatasetSummary, UploadedDataset } from "../lib/types";
import type { Screen } from "./Workspace";
import {
  Badge,
  Button,
  Empty,
  Eyebrow,
  PaneHeader,
  Problem,
  Spinner,
  Stat,
} from "../components/ui";

/**
 * Module 7. Reading documents into the engagement.
 *
 * Presented as a checklist rather than a file browser, because the question a
 * user actually has is "what does this engagement still need from me", and a
 * list of what has been uploaded does not answer it.
 *
 * The screen is organised by *the check the file is for*, not by file type.
 * This is the difference between a screen a new user can act on and one they
 * cannot: "upload a goods received note" is an instruction with no reason
 * attached, where "three-way matching needs three documents and you have given
 * it one" says what is being built, what is missing, and what will work once
 * it arrives. The module codes the firm uses (M4, M6…) are kept, but as a
 * quiet annotation rather than as the label -- nobody arrives knowing them.
 */
interface Module {
  title: string;
  /** What this check actually does, in words a first-time user can act on. */
  produces: string;
  kinds: string[];
  code: string;
  screen: Screen;
  icon: typeof Landmark;
}

const MODULES: Module[] = [
  {
    title: "Bank reconciliation",
    produces:
      "Matches every line on the bank statement to the cash book and lists what does not agree.",
    kinds: ["bank_statement", "cash_book"],
    code: "M4",
    screen: "bank",
    icon: Landmark,
  },
  {
    title: "Three-way matching",
    produces:
      "Checks supplier invoices against what was ordered and what actually arrived.",
    kinds: ["purchase_orders", "goods_received", "supplier_invoices"],
    code: "M6",
    screen: "three-way",
    icon: Package,
  },
  {
    title: "Tax review",
    produces:
      "Recomputes withholding and sales tax on the rates that applied at the time, and compares.",
    kinds: ["payment_register", "purchase_register"],
    code: "M5",
    screen: "tax",
    icon: Receipt,
  },
  {
    title: "Journal testing",
    produces:
      "Looks over every entry for round numbers, weekend postings and unusual digit patterns.",
    kinds: ["general_ledger"],
    code: "M8",
    screen: "journals",
    icon: BookOpen,
  },
];

export function WorkingFiles({
  engagementId,
  canEdit,
  onChanged,
  onOpenModule,
}: {
  engagementId: string;
  canEdit: boolean;
  onChanged?: () => void;
  /** Jump to the check a set of files feeds, once it has what it needs. */
  onOpenModule?: (screen: Screen) => void;
}) {
  const [datasets, setDatasets] = useState<DatasetSummary[] | null>(null);
  const [error, setError] = useState("");
  const [busyKind, setBusyKind] = useState("");
  const [lastUpload, setLastUpload] = useState<{ kind: string; result: UploadedDataset } | null>(
    null,
  );

  async function load() {
    try {
      setDatasets(await api.datasets(engagementId));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
    }
  }

  useEffect(() => {
    void load();
  }, [engagementId]);

  async function upload(kind: string, file: File) {
    setBusyKind(kind);
    setError("");
    setLastUpload(null);
    try {
      const result = await api.uploadDataset(engagementId, kind, file);
      setLastUpload({ kind, result });
      await load();
      onChanged?.();
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
    } finally {
      setBusyKind("");
    }
  }

  if (datasets === null) {
    return (
      <div className="p-6">
        <Spinner label="Loading" />
      </div>
    );
  }

  const byKind = new Map(datasets.map((item) => [item.kind, item]));

  // Only modules the service actually knows the kinds for. A card for a check
  // whose datasets the backend has never heard of is a promise the product
  // cannot keep.
  const modules = MODULES.map((module) => {
    const files = module.kinds
      .map((kind) => byKind.get(kind))
      .filter((item): item is DatasetSummary => Boolean(item));
    return { module, files, have: files.filter((item) => item.is_present).length };
  }).filter((entry) => entry.files.length > 0);

  const supplied = datasets.filter((item) => item.is_present).length;
  const ready = modules.filter((entry) => entry.have === entry.files.length).length;

  return (
    <div className="flex h-full">
      <section className="flex min-w-0 flex-1 flex-col border-r border-ink-200">
        <PaneHeader title="Ingest & scan" subtitle={`${supplied} of ${datasets.length} files in`} />

        <div className="min-h-0 flex-1 overflow-auto p-5">
          {error && (
            <div className="mb-4">
              <Problem>{error}</Problem>
            </div>
          )}

          <Readiness modules={modules} supplied={supplied} total={datasets.length} ready={ready} />

          <div className="mt-6 grid gap-4 xl:grid-cols-2">
            {modules.map(({ module, files, have }, index) => (
              <ModuleCard
                key={module.title}
                module={module}
                files={files}
                have={have}
                canEdit={canEdit}
                busyKind={busyKind}
                delay={index * 40}
                onUpload={upload}
                onOpen={onOpenModule && (() => onOpenModule(module.screen))}
              />
            ))}
          </div>
        </div>
      </section>

      <section className="flex w-[26rem] shrink-0 flex-col">
        <PaneHeader
          title="Pre-flight"
          subtitle={lastUpload ? byKind.get(lastUpload.kind)?.title : undefined}
        />
        <div className="min-h-0 flex-1 overflow-auto p-3">
          {lastUpload ? (
            <PreFlight result={lastUpload.result} />
          ) : (
            <Waiting />
          )}
        </div>
      </section>
    </div>
  );
}

/* --- The overview ------------------------------------------------------------ */

/**
 * What this engagement has, and what it can therefore do.
 *
 * Two sentences and one bar. The bar is segmented by check rather than by
 * file, because "two of the four checks can run" is the thing a partner wants
 * off this screen -- the file count is how you get there, not the answer.
 */
function Readiness({
  modules,
  supplied,
  total,
  ready,
}: {
  modules: { module: Module; files: DatasetSummary[]; have: number }[];
  supplied: number;
  total: number;
  ready: number;
}) {
  return (
    <div className="enter-quick">
      <Eyebrow>Step 1 of 3 · Documents</Eyebrow>
      <h2 className="display display--sm mt-2.5 text-ink-900">
        What this file <em>still needs.</em>
      </h2>
      <p className="mt-2 max-w-[62ch] text-ink-600">
        Each card below is one of the checks LedgerIQ can run. Give a card the
        documents it names and the check becomes available — nothing is sent
        anywhere, the files are read on this machine.
      </p>

      <div className="glass mt-4 rounded-lg px-4 py-3.5">
        <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
          <span className="flex items-baseline gap-1.5">
            <span className="tabular text-xl leading-none font-semibold text-ink-900">
              {ready}
            </span>
            <span className="text-xs text-ink-500">
              of {modules.length} checks ready to run
            </span>
          </span>
          <span className="flex items-baseline gap-1.5">
            <span className="tabular text-xl leading-none font-semibold text-ink-900">
              {supplied}
            </span>
            <span className="text-xs text-ink-500">of {total} documents in</span>
          </span>
        </div>

        {/* One column per check. This repeats the names on the cards below,
            which is the one repetition worth paying for: it answers "how ready
            is this engagement" without reading four cards, and it is the line
            a partner looks at rather than the cards themselves. */}
        <div className="mt-3 grid gap-x-5 gap-y-2" style={{ gridTemplateColumns: `repeat(${modules.length}, minmax(0, 1fr))` }}>
          {modules.map(({ module, files, have }, index) => {
            const complete = have === files.length;
            return (
              <div key={module.title}>
                <div className="flex items-baseline gap-1.5">
                  <span className="min-w-0 truncate text-xs text-ink-600">{module.title}</span>
                  <span className="tabular ml-auto text-xs text-ink-500">
                    {have}/{files.length}
                  </span>
                </div>
                <span className="mt-1.5 block h-1.5 overflow-hidden rounded-full bg-ink-200">
                  <span
                    className={`block h-full rounded-full transition-[width] duration-700 ease-[var(--ease-out-quick)] ${
                      complete ? "bg-validated" : have > 0 ? "bg-caution" : "bg-ink-200"
                    }`}
                    style={{
                      width: `${(have / files.length) * 100}%`,
                      transitionDelay: `${140 + index * 60}ms`,
                    }}
                  />
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

/* --- One check, and the documents it wants ----------------------------------- */

function ModuleCard({
  module,
  files,
  have,
  canEdit,
  busyKind,
  delay,
  onUpload,
  onOpen,
}: {
  module: Module;
  files: DatasetSummary[];
  have: number;
  canEdit: boolean;
  busyKind: string;
  delay: number;
  onUpload: (kind: string, file: File) => void;
  onOpen?: () => void;
}) {
  const complete = have === files.length;
  const Icon = module.icon;

  return (
    <section
      // Named, so each check is a landmark a screen reader can jump between
      // rather than eight unlabelled boxes of similar-looking text.
      aria-label={module.title}
      className="glass enter-quick flex flex-col rounded-xl p-4"
      style={{ "--enter-delay": `${60 + delay}ms` } as React.CSSProperties}
    >
      <header className="flex items-start gap-3">
        <Dial have={have} of={files.length}>
          <Icon className="h-4 w-4" strokeWidth={1.75} />
        </Dial>

        <div className="min-w-0 flex-1">
          <h3 className="flex items-baseline gap-2 font-medium text-ink-900">
            {module.title}
            <span className="tabular text-2xs text-ink-500">{module.code}</span>
          </h3>
          <p className="mt-1 text-xs leading-relaxed text-ink-600">{module.produces}</p>
        </div>
      </header>

      <div className="mt-3.5 space-y-1.5">
        {files.map((item) => (
          <Slot
            key={item.kind}
            item={item}
            busy={busyKind === item.kind}
            canEdit={canEdit}
            onUpload={(file) => onUpload(item.kind, file)}
          />
        ))}
      </div>

      <footer className="mt-3.5 flex items-center gap-2 border-t border-ink-200 pt-3">
        {complete ? (
          <>
            <span className="flex items-center gap-1.5 text-xs text-validated-ink">
              <span className="h-1.5 w-1.5 rounded-full bg-validated" aria-hidden="true" />
              Everything it needs is here
            </span>
            {onOpen && (
              <button
                onClick={onOpen}
                className="group ml-auto flex items-center gap-1 text-xs font-medium text-ink-800 hover:text-ink-900"
              >
                Run it
                <ArrowRight className="h-3 w-3 transition-transform duration-150 group-hover:translate-x-0.5" />
              </button>
            )}
          </>
        ) : (
          <span className="text-xs text-ink-500">
            Waiting on{" "}
            <span className="text-caution-ink">
              {files
                .filter((item) => !item.is_present)
                .map((item) => item.title.toLowerCase())
                .join(", ")}
            </span>
          </span>
        )}
      </footer>
    </section>
  );
}

/**
 * A ring that fills as the documents arrive.
 *
 * Drawn rather than approximated with a border, because the arc has to stop at
 * a fraction -- two documents of three is 240 degrees, and no amount of border
 * styling produces that. The icon sits inside it, so the card's identity and
 * its state are one object instead of two competing for the same corner.
 */
function Dial({ have, of, children }: { have: number; of: number; children: React.ReactNode }) {
  const fraction = of === 0 ? 0 : have / of;
  const radius = 17;

  // Mounted empty and then filled, because a CSS transition needs two values
  // to move between: rendering straight to the final offset would leave the
  // ring correct and completely still.
  const [drawn, setDrawn] = useState(0);
  useEffect(() => {
    const frame = requestAnimationFrame(() => setDrawn(fraction));
    return () => cancelAnimationFrame(frame);
  }, [fraction]);

  const circumference = 2 * Math.PI * radius;
  const tone =
    fraction === 1 ? "text-validated" : fraction > 0 ? "text-caution" : "text-ink-300";

  return (
    <span className={`relative grid h-10 w-10 shrink-0 place-items-center ${tone}`}>
      <svg viewBox="0 0 40 40" className="absolute inset-0 h-10 w-10 -rotate-90">
        <circle
          cx="20"
          cy="20"
          r={radius}
          fill="none"
          strokeWidth="2"
          className="stroke-ink-200"
        />
        <circle
          cx="20"
          cy="20"
          r={radius}
          fill="none"
          strokeWidth="2"
          strokeLinecap="round"
          stroke="currentColor"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - drawn)}
          style={{ transition: "stroke-dashoffset 900ms var(--ease-out-quick) 300ms" }}
        />
      </svg>
      <span className={fraction === 1 ? "text-validated-ink" : "text-ink-600"}>{children}</span>
    </span>
  );
}

/**
 * One document slot.
 *
 * A real drop target. The old screen drew a dashed panel captioned "Add a
 * working file" that accepted nothing -- it looked like the thing every user
 * would try first and then silently did nothing, which is worse than not
 * drawing it at all.
 */
function Slot({
  item,
  busy,
  canEdit,
  onUpload,
}: {
  item: DatasetSummary;
  busy: boolean;
  canEdit: boolean;
  onUpload: (file: File) => void;
}) {
  const picker = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [showProblems, setShowProblems] = useState(false);

  function take(file: File | undefined) {
    if (file && canEdit && !busy) onUpload(file);
  }

  return (
    <div
      onDragOver={(event) => {
        if (!canEdit) return;
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        take(event.dataTransfer.files?.[0]);
      }}
      className={`rounded-lg border px-3 py-2 transition-colors duration-150 ${
        over
          ? "border-champagne bg-caution-wash"
          : item.is_present
            ? "border-ink-200 bg-ink-50"
            : "border-dashed border-ink-300"
      }`}
    >
      <div className="flex items-center gap-2.5">
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-2">
            <span className="truncate font-medium text-ink-900">{item.title}</span>
            {busy ? (
              <Badge tone="info">Reading…</Badge>
            ) : item.problems.length > 0 ? (
              <button
                onClick={() => setShowProblems((value) => !value)}
                aria-expanded={showProblems}
                className="rounded bg-flagged-wash px-1.5 py-0.5 text-flagged-ink"
              >
                {item.problems.length} row problem{item.problems.length === 1 ? "" : "s"}
              </button>
            ) : null}
          </span>
          <span className="mt-0.5 block truncate text-xs text-ink-500">
            {item.is_present ? (
              <>
                {item.rows.toLocaleString()} rows
                {item.filename && ` · ${item.filename}`}
              </>
            ) : (
              item.describes
            )}
          </span>
        </span>

        {canEdit && (
          <>
            <Button
              small
              onClick={() => picker.current?.click()}
              disabled={busy}
              icon={item.is_present ? undefined : <UploadIcon className="h-3 w-3" />}
            >
              {busy ? "Reading…" : item.is_present ? "Replace" : "Add"}
            </Button>
            <input
              ref={picker}
              type="file"
              accept=".csv,.xlsx,.xlsm"
              className="hidden"
              onChange={(event) => {
                take(event.target.files?.[0]);
                event.target.value = "";
              }}
            />
          </>
        )}
      </div>

      {showProblems && (
        <ul className="mt-2 max-h-40 overflow-auto rounded bg-ink-100 px-3 py-2 text-xs text-ink-600">
          {item.problems.map((problem) => (
            <li key={problem}>{problem}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

/* --- The right-hand pane ------------------------------------------------------ */

/**
 * What the pane will hold, described before it holds it.
 *
 * The empty state names the four figures that will appear, because the reason
 * to look at this pane is not obvious: a spreadsheet that loaded without an
 * error but matched the wrong column is worse than one that failed outright,
 * and this is the only place that difference is visible.
 */
function Waiting() {
  return (
    <div className="pt-6">
      <Empty title="Nothing read yet" icon={<UploadIcon className="h-4 w-4" />}>
        Add a document and this pane reports what the parser made of it.
      </Empty>
      <ul className="mx-auto mt-4 max-w-[20rem] space-y-2 text-xs text-ink-500">
        {[
          ["Rows read", "how many lines it understood"],
          ["Rows skipped", "lines it had to leave out, and why"],
          ["Columns unmatched", "headings it could not find"],
          ["Column mapping", "which of your headings it used for what"],
        ].map(([term, gloss]) => (
          <li key={term} className="flex gap-2">
            <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-ink-300" aria-hidden="true" />
            <span>
              <span className="text-ink-700">{term}</span> — {gloss}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * What the parser made of the last file.
 *
 * The column mapping is shown verbatim, in a monospace, on a dark ground --
 * the one place in the product where raw machine output is the right thing to
 * put on screen. A reader checking whether "Chq No." was matched to the
 * instrument column needs to see the mapping, not a summary of it.
 */
function PreFlight({ result }: { result: UploadedDataset }) {
  return (
    <>
      <div className="grid grid-cols-2 gap-2">
        <Stat lead size="sm" label="rows read" value={result.rows.toLocaleString()} />
        <Stat
          lead
          size="sm"
          label="rows skipped"
          value={result.skipped.toLocaleString()}
          tone={result.skipped ? "warn" : undefined}
        />
        <Stat
          lead
          size="sm"
          label="columns unmatched"
          value={String(result.unmapped.length)}
          tone={result.unmapped.length ? "bad" : "good"}
        />
        <Stat
          lead
          size="sm"
          label="usable"
          value={result.is_usable ? "yes" : "no"}
          tone={result.is_usable ? "good" : "bad"}
        />
      </div>

      {result.unmapped.length > 0 && (
        <div className="mt-3">
          <Problem>
            These columns could not be found: {result.unmapped.join(", ")}. Rename the
            headings in the source file and upload it again.
          </Problem>
        </div>
      )}

      {result.mapping && (
        <div className="mt-3">
          <h4 className="pb-1.5 font-medium text-ink-800">Column mapping</h4>
          <pre className="code max-h-64 overflow-auto rounded-lg bg-ink-50 px-3 py-2.5 text-xs whitespace-pre-wrap text-ink-800 ring-1 ring-ink-200 dark:bg-ink-50 dark:text-ink-900 dark:ring-ink-300">
            {result.mapping}
          </pre>
        </div>
      )}

      {result.problems.length > 0 && (
        <div className="mt-3">
          <h4 className="pb-1.5 font-medium text-ink-800">
            Rows the parser could not use ({result.problems.length})
          </h4>
          <ul className="max-h-48 space-y-0.5 overflow-auto rounded-lg border border-ink-200 bg-ink-100 px-3 py-2 text-ink-600">
            {result.problems.slice(0, 50).map((problem) => (
              <li key={problem}>{problem}</li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}
