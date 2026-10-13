import { useRef, useState } from "react";
import { FileUp, TriangleAlert, Upload } from "lucide-react";

import { money } from "../lib/format";
import type { AccountRow, IngestReport, Suspect, TrialBalance } from "../lib/types";
import { SourceSheet } from "./SourceSheet";
import { Badge, Button, PaneHeader } from "./ui";
import plate from "../assets/ledger-plate.webp";

interface Props {
  report: IngestReport | null;
  trialBalance: TrialBalance | null;
  selected: AccountRow | null;
  canUpload: boolean;
  onUpload: (file: File) => void;
  onAccept: (suspect: Suspect) => void;
  /** Selecting a row on the sheet selects it in the grid, and vice versa. */
  onSelect: (row: AccountRow) => void;
  /** Re-read the same file, taking a different worksheet from it. */
  onPickSheet?: (sheet: string) => void;
}

const ACCEPTED = ".pdf,.csv,.xlsx,.xlsm,.png,.jpg,.jpeg,.tif,.tiff";

/**
 * Pane 1. What the document said, and what the solver made of it.
 *
 * When the arithmetic fails, this is where the candidate figures are listed --
 * all of them, ranked. The temptation is to show the best one as though it
 * were the answer, and that is exactly the behaviour the project exists to
 * avoid: several figures can explain the same imbalance equally well, and a
 * reviewer who is shown one of them will accept it.
 */
export function DocumentPane({
  report,
  trialBalance,
  selected,
  canUpload,
  onUpload,
  onAccept,
  onSelect,
  onPickSheet,
}: Props) {
  const picker = useRef<HTMLInputElement>(null);

  // Dragging over a child fires `dragleave` on the parent, so a boolean flag
  // flickers the whole time the cursor is moving across the pane. Counting
  // enter against leave is the only thing that holds steady.
  const [depth, setDepth] = useState(0);
  const dragging = depth > 0 && canUpload;

  function dropped(event: React.DragEvent) {
    event.preventDefault();
    setDepth(0);
    if (!canUpload) return;
    const file = event.dataTransfer.files?.[0];
    if (file) onUpload(file);
  }

  return (
    <div
      className="pane relative flex h-full flex-col"
      onDragEnter={(event) => {
        event.preventDefault();
        setDepth((value) => value + 1);
      }}
      onDragOver={(event) => {
        // Without this the browser navigates to the dropped file and the
        // whole application is replaced by a PDF viewer.
        event.preventDefault();
        if (canUpload) event.dataTransfer.dropEffect = "copy";
      }}
      onDragLeave={() => setDepth((value) => Math.max(0, value - 1))}
      onDrop={dropped}
    >
      <PaneHeader title="Source document">
        <Button
          small
          onClick={() => picker.current?.click()}
          disabled={!canUpload}
          icon={<FileUp className="h-3 w-3" />}
          title={canUpload ? "" : "Your role cannot upload, or the file is finalised"}
        >
          Open file…
        </Button>
        <input
          ref={picker}
          type="file"
          accept={ACCEPTED}
          className="hidden"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) onUpload(file);
            // Cleared so choosing the same file twice fires `change` again --
            // which is what someone does after re-scanning a bad page.
            event.target.value = "";
          }}
        />
      </PaneHeader>

      <div className="min-h-0 flex-1 space-y-3 overflow-auto p-3">
        {!report && !trialBalance ? (
          <Blank onPick={() => picker.current?.click()} canUpload={canUpload} />
        ) : (
          <>
            {/* The document itself leads. What the extractor thought of it is
                worth reading second, and only by someone who has a reason to. */}
            {trialBalance && trialBalance.accounts.length > 0 && (
              <SourceSheet
                trialBalance={trialBalance}
                filename={report?.filename}
                selected={selected}
                onSelect={onSelect}
              />
            )}
            {report && report.candidates.length > 1 && onPickSheet && (
              <Choice
                report={report}
                trialBalance={trialBalance}
                busy={!canUpload}
                onPick={onPickSheet}
              />
            )}
            {report && report.notes.length > 0 && <Decisions notes={report.notes} />}
            {report && <Extraction report={report} />}
            {report && report.escalations.length > 0 && (
              <Escalations report={report} onAccept={onAccept} />
            )}
            {report && report.skipped_rows.length > 0 && <Skipped rows={report.skipped_rows} />}
          </>
        )}

      </div>

      {dragging && (
        <div className="animate-fade pointer-events-none absolute inset-2 z-20 flex flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed border-verified bg-verified-wash backdrop-blur-[1px]">
          <Upload className="h-5 w-5 text-verified-ink" />
          <p className="font-medium text-verified-ink">Drop to read this document</p>
        </div>
      )}
    </div>
  );
}

function Blank({ onPick, canUpload }: { onPick: () => void; canUpload: boolean }) {
  return (
    // The largest idle surface in the product: a third of the window, waiting
    // for a scan. The plate behind it is a drawn ledger page held at low key,
    // so the pane looks like the thing it is about to hold rather than like an
    // empty column.
    <div className="animate-fade relative mt-10 px-4 text-center">
      {/* On paper the plate is a stain, not a page -- see the note in `Empty`.
          Light takes the accent through the same mask; basalt keeps the
          photograph, where it was always the right material. */}
      <span
        aria-hidden="true"
        className="pointer-events-none absolute -inset-x-6 -top-10 -z-10 h-[26rem] bg-brand/[0.09] dark:hidden"
        style={{
          maskImage: "radial-gradient(90% 62% at 50% 38%, black 0%, transparent 72%)",
          WebkitMaskImage: "radial-gradient(90% 62% at 50% 38%, black 0%, transparent 72%)",
        }}
      />
      <span
        aria-hidden="true"
        className="pointer-events-none absolute -inset-x-6 -top-10 -z-10 hidden h-[26rem] bg-cover bg-top opacity-[0.46] dark:block"
        style={{
          backgroundImage: `url(${plate})`,
          maskImage: "radial-gradient(90% 62% at 50% 38%, black 0%, transparent 72%)",
          WebkitMaskImage: "radial-gradient(90% 62% at 50% 38%, black 0%, transparent 72%)",
        }}
      />
      <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl border border-ink-200 bg-ink-50/80 text-ink-400 backdrop-blur-[2px]">
        <FileUp className="h-5 w-5" strokeWidth={1.7} />
      </div>
      <p className="mt-3 font-medium text-ink-700">No document loaded</p>
      <p className="mt-1 text-ink-500">
        Drop a file here, or choose one. A PDF with a text layer, a spreadsheet,
        or a scan — only the last of those needs the model.
      </p>
      {canUpload && (
        <div className="mt-4 flex justify-center">
          <Button onClick={onPick} icon={<FileUp className="h-3.5 w-3.5" />}>
            Choose a file
          </Button>
        </div>
      )}
    </div>
  );
}

/**
 * The other trial balances in the same file.
 *
 * A workbook is not always one document. Three sheets can be three different
 * companies -- one real client file held Swift Movers, Aimal Khan Traders and
 * Food Caravan -- or the same company across two years. Reading one and
 * warning about the rest is honest but leaves the user to go and split the
 * file by hand.
 *
 * So each one is offered, with the totals that let a reviewer tell them apart
 * without opening Excel. They are not merged: three companies summed together
 * is a balance sheet for an entity that does not exist, and the app must never
 * be the thing that produces one.
 */
function Choice({
  report,
  trialBalance,
  busy,
  onPick,
}: {
  report: IngestReport;
  trialBalance: TrialBalance | null;
  busy: boolean;
  onPick: (sheet: string) => void;
}) {
  const [confirming, setConfirming] = useState("");

  // Re-reading replaces the chart wholesale, which is right -- an account that
  // has gone from the client's export has genuinely gone. It also means every
  // correction and every hand-set reporting line on the current chart is
  // deleted. Before this picker existed, changing sheets meant deliberately
  // uploading the file again; now it is one click in a list, so the cost has
  // to be stated before it is paid, and only when there is something to pay.
  const rows = trialBalance?.accounts ?? [];
  const corrections = rows.filter((row) => row.balance !== row.unadjusted_balance).length;
  const byHand = rows.filter((row) => row.classified_by === "manual").length;
  const atRisk = corrections + byHand;

  function choose(sheet: string) {
    if (atRisk > 0 && confirming !== sheet) {
      setConfirming(sheet);
      return;
    }
    onPick(sheet);
  }

  return (
    <section className="rounded-lg border border-verified/30 bg-verified-wash px-3 py-2.5">
      <h3 className="font-semibold text-verified-ink">
        This file holds {report.candidates.length} trial balances
      </h3>
      <p className="mt-1 text-ink-700">
        The one below is being used. Choose another if this engagement is a
        different one — they are never combined.
      </p>
      <ul className="mt-2 space-y-1">
        {report.candidates.map((candidate) => (
          <li key={candidate.sheet}>
            <button
              type="button"
              disabled={busy}
              onClick={() => choose(candidate.sheet)}
              className="group flex w-full items-center gap-2 rounded border border-ink-200 bg-surface px-2 py-1.5 text-left transition-colors duration-100 hover:border-champagne/50 disabled:opacity-50"
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate font-medium text-ink-900">
                  {candidate.describes}
                </span>
                <span className="tabular block truncate text-xs text-ink-500">
                  {candidate.sheet} · {candidate.rows} rows · {money(candidate.debits)}
                </span>
              </span>
              <Badge tone={candidate.balanced ? "good" : "warn"}>
                {candidate.balanced ? "balances" : "out"}
              </Badge>
            </button>

            {confirming === candidate.sheet && (
              <p className="animate-rise mt-1 rounded border border-flagged/30 bg-flagged-wash px-2 py-1.5 text-flagged-ink">
                Reading {candidate.sheet} replaces the whole trial balance.{" "}
                {corrections > 0 && (
                  <>
                    {corrections} correction{corrections === 1 ? "" : "s"}
                    {byHand > 0 ? " and " : " "}
                  </>
                )}
                {byHand > 0 && (
                  <>
                    {byHand} reporting line{byHand === 1 ? "" : "s"} you set by hand{" "}
                  </>
                )}
                will be lost.{" "}
                <button
                  type="button"
                  onClick={() => choose(candidate.sheet)}
                  className="font-semibold underline"
                >
                  Read it anyway
                </button>
                {" · "}
                <button type="button" onClick={() => setConfirming("")} className="underline">
                  Keep this one
                </button>
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

/**
 * What the reader decided on the user's behalf.
 *
 * A workbook with twenty-nine sheets gives up twenty-eight of them, and a
 * sheet with two tables side by side gives up one. Both are judgement calls
 * made without asking, and both can be wrong in a way nothing downstream would
 * reveal -- the figures that arrive are internally consistent and simply come
 * from the wrong place.
 *
 * So they are stated first, above the extraction summary, in caution colour.
 * Not an error: the choice is usually right. Just never silent.
 */
function Decisions({ notes }: { notes: string[] }) {
  return (
    <section className="rounded-lg border border-caution/30 bg-caution-wash px-3 py-2">
      <h3 className="flex items-center gap-2 font-semibold text-caution-ink">
        <TriangleAlert className="h-3.5 w-3.5 shrink-0" />
        What was read
      </h3>
      <ul className="mt-1.5 space-y-1.5">
        {notes.map((note) => (
          <li key={note} className="text-ink-700">
            {note}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Extraction({ report }: { report: IngestReport }) {
  const clean = report.violations.length === 0;
  return (
    <section className="overflow-hidden rounded-lg border border-ink-200">
      <h3
        className="truncate border-b border-ink-200 bg-ink-50 px-3 py-1.5 font-semibold"
        title={report.filename}
      >
        {report.filename}
      </h3>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 px-3 py-2">
        <Fact label="Read by" value={report.backend} />
        <Fact label="Pages" value={String(report.pages)} />
        <Fact label="Rows" value={String(report.rows)} />
        <Fact label="Columns" value={report.columns || "not identified"} />
      </dl>
      <p
        className={`flex items-start gap-2 border-t px-3 py-1.5 ${
          clean
            ? "border-validated/25 bg-validated-wash text-validated-ink"
            : "border-flagged/25 bg-flagged-wash text-flagged-ink"
        }`}
      >
        <span
          className={`mt-1.5 inline-block h-1.5 w-1.5 shrink-0 rounded-full ${
            clean ? "bg-validated" : "bg-flagged"
          }`}
        />
        {clean
          ? `Balances. Debits less credits ${money(report.parity_delta)}.`
          : report.violations.join("; ")}
      </p>
    </section>
  );
}

/**
 * Group the candidates into arrival beats by how plausible each is.
 *
 * Suspects arrive from the solver already ordered, so a new beat begins each
 * time the plausibility drops. Everything sharing a score shares a beat, which
 * is what stops the list reading as "the first one is the answer".
 */
function beatsFor(suspects: Suspect[]): { suspect: Suspect; beat: number }[] {
  let beat = -1;
  let previous: number | null = null;
  return suspects.map((suspect) => {
    if (suspect.plausibility !== previous) {
      beat += 1;
      previous = suspect.plausibility;
    }
    return { suspect, beat };
  });
}

function Escalations({
  report,
  onAccept,
}: {
  report: IngestReport;
  onAccept: (suspect: Suspect) => void;
}) {
  return (
    <section className="overflow-hidden rounded-lg border border-flagged/35 bg-flagged-wash">
      <h3 className="flex items-center gap-2 border-b border-flagged/25 px-3 py-1.5 font-semibold text-flagged-ink">
        Needs a person
        {report.ambiguous && <Badge tone="bad">{report.suspects.length} candidates</Badge>}
      </h3>
      <ul className="space-y-0.5 px-3 py-2 text-ink-700">
        {report.escalations.map((escalation) => (
          <li key={escalation}>{escalation}</li>
        ))}
      </ul>

      {report.suspects.length > 0 && (
        <div className="border-t border-flagged/25 px-3 py-2">
          <p className="mb-2 text-ink-600">
            {report.ambiguous
              ? "Each of these on its own would restore the arithmetic. Re-read them against the scan before accepting any."
              : "The only correction that restores the arithmetic:"}
          </p>
          <ul className="space-y-1.5">
            {beatsFor(report.suspects).map(({ suspect, beat }) => (
              <li
                key={suspect.cell_key}
                // Candidates arrive in rank order, and candidates the solver
                // rates equally arrive together. That is the argument the panel
                // is making, made visible: the list is not a ranking with a
                // winner at the top, it is a set of figures several of which
                // explain the imbalance exactly as well as each other.
                className="enter flex items-start justify-between gap-2 rounded-md border border-ink-200 bg-surface px-2 py-1.5"
                style={{ "--enter-delay": `${140 + beat * 150}ms` } as React.CSSProperties}
              >
                <div className="min-w-0">
                  <div className="truncate font-medium">{suspect.label}</div>
                  <div className="tabular text-ink-600">
                    <span className="text-ink-500 line-through">{money(suspect.old_value)}</span>
                    {" → "}
                    <span className="font-medium">{money(suspect.new_value)}</span>
                  </div>
                  <div className="text-ink-500">{suspect.rationale}</div>
                </div>
                <div className="flex shrink-0 flex-col items-end gap-1">
                  <Plausibility value={suspect.plausibility} />
                  <Button small onClick={() => onAccept(suspect)}>
                    Accept
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function Plausibility({ value }: { value: number }) {
  const strong = value >= 0.75;
  return (
    <span
      className={`tabular rounded px-1.5 py-0.5 text-xs font-medium ${
        strong ? "bg-validated-wash text-validated-ink" : "bg-ink-100 text-ink-500"
      }`}
      title="How closely the correction resembles a scanning error"
    >
      {value.toFixed(2)}
    </span>
  );
}

function Skipped({ rows }: { rows: string[] }) {
  return (
    <section className="overflow-hidden rounded-lg border border-ink-200">
      <h3 className="border-b border-ink-200 bg-ink-50 px-3 py-1.5 font-semibold">
        Rows not read ({rows.length})
      </h3>
      <ul className="max-h-48 overflow-auto px-3 py-2 text-ink-600">
        {rows.map((row) => (
          <li key={row} className="truncate" title={row}>
            {row}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt className="text-ink-500">{label}</dt>
      <dd className="truncate" title={value}>
        {value}
      </dd>
    </>
  );
}
