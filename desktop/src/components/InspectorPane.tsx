import { useEffect, useState } from "react";
import { Activity, Clock, MousePointerClick } from "lucide-react";

import { api } from "../lib/api";
import { humanise, money, when } from "../lib/format";
import type {
  AccountRow,
  AuditEvent,
  Engagement,
  Note,
  Pack,
  Ratio,
  TrialBalance,
} from "../lib/types";
import { Composition } from "./Composition";
import { Button, Empty, Field, Input, Notice, PaneHeader, Select } from "./ui";

interface Props {
  engagement: Engagement;
  selected: AccountRow | null;
  trialBalance: TrialBalance | null;
  pack: Pack | null;
  canPrepare: boolean;
  onCorrect: (code: string, value: string, reason: string) => void;
  onRevert: (code: string) => void;
  onReclassify: (code: string, lineCode: string) => void;
  onSelect: (row: AccountRow) => void;
}

type View = "cell" | "analytics" | "history";

/**
 * Pane 3. Why the selected figure is what it is, and what depends on it.
 *
 * The specification asks for a magnified crop of the source scan at the top of
 * this pane. That is implemented as the provenance record -- document, page and
 * bounding box -- because the crop itself needs a rasterised page, and the two
 * backends that matter for a trial balance (a PDF text layer, a spreadsheet)
 * have no raster to crop. The coordinates are carried all the way through for
 * exactly this purpose, so the image view drops in once the vision backend has
 * a checkpoint to run.
 */
export function InspectorPane({
  engagement,
  selected,
  trialBalance,
  pack,
  canPrepare,
  onCorrect,
  onRevert,
  onReclassify,
  onSelect,
}: Props) {
  const [view, setView] = useState<View>("cell");
  const [ratios, setRatios] = useState<Ratio[]>([]);
  const [history, setHistory] = useState<AuditEvent[]>([]);

  useEffect(() => {
    if (view === "analytics") {
      api.analytics(engagement.id).then(setRatios).catch(() => setRatios([]));
    }
    if (view === "history") {
      api.history(engagement.id).then(setHistory).catch(() => setHistory([]));
    }
  }, [view, engagement.id, pack]);

  return (
    <div className="pane flex h-full flex-col">
      {/* The prototype names this pane "Audit inspector" and hangs the row it
          is reporting on at the right of the same rule -- which is the one
          thing a reader needs to confirm before trusting anything below, since
          every figure in the pane belongs to that row and to no other. */}
      <PaneHeader
        title="Audit inspector"
        subtitle={selected ? `Row ${selected.code}` : undefined}
      />

      <nav className="flex shrink-0 border-b border-ink-200" role="tablist">
        {(["cell", "analytics", "history"] as View[]).map((key) => (
          <button
            key={key}
            role="tab"
            aria-selected={view === key}
            onClick={() => setView(key)}
            className={`-mb-px flex-1 border-b-2 px-2 pt-1.5 pb-[7px] capitalize transition-colors duration-100 ${
              view === key
                ? "border-ink-900 font-semibold text-ink-900"
                : "border-transparent text-ink-500 hover:text-ink-800"
            }`}
          >
            {key}
          </button>
        ))}
      </nav>

      <div className="min-h-0 flex-1 overflow-auto p-3">
        {view === "cell" && (
          <CellView
            selected={selected}
            trialBalance={trialBalance}
            pack={pack}
            canPrepare={canPrepare}
            onCorrect={onCorrect}
            onRevert={onRevert}
            onReclassify={onReclassify}
            onSelect={onSelect}
          />
        )}
        {view === "analytics" && <Analytics ratios={ratios} />}
        {view === "history" && <History events={history} />}
      </div>
    </div>
  );
}

function CellView({
  selected,
  trialBalance,
  pack,
  canPrepare,
  onCorrect,
  onRevert,
  onReclassify,
  onSelect,
}: {
  selected: AccountRow | null;
  trialBalance: TrialBalance | null;
  pack: Pack | null;
  canPrepare: boolean;
  onCorrect: (code: string, value: string, reason: string) => void;
  onRevert: (code: string) => void;
  onReclassify: (code: string, lineCode: string) => void;
  onSelect: (row: AccountRow) => void;
}) {
  const [draft, setDraft] = useState("");
  const [reason, setReason] = useState("");

  useEffect(() => {
    setDraft(selected?.balance ?? "");
    setReason("");
  }, [selected]);

  // Nothing chosen yet. Rather than an instruction to click something, the
  // pane answers the question a reviewer opening a file actually has -- what
  // is in this chart -- and every band in it is a way in.
  if (!selected) {
    if (trialBalance && trialBalance.accounts.length > 0) {
      return (
        <div className="overflow-auto">
          <Composition
            accounts={trialBalance.accounts}
            currency={trialBalance.currency}
            onSelect={onSelect}
          />
          <p className="px-4 pb-4 text-xs text-ink-500">
            Or choose a row in the trial balance to see where its figure came
            from, what it feeds, and how to correct it.
          </p>
        </div>
      );
    }
    return (
      <Empty title="Nothing selected" icon={<MousePointerClick className="h-4 w-4" />}>
        Choose a row in the trial balance to see where its figure came from, what
        it feeds, and how to correct it.
      </Empty>
    );
  }

  const note = pack?.notes.find(
    (candidate) => selected.line_code && candidate.line_codes.includes(selected.line_code),
  );
  const corrected = selected.balance !== selected.unadjusted_balance;

  // The backend re-validates all of this; the point of checking here is to
  // explain *why* the button is dead rather than leaving it inert with no
  // reason given. A blank or non-numeric draft used to be submittable and came
  // back as a 422 the pane had nowhere to put.
  const trimmed = draft.trim();
  const numeric = /^-?\d+(\.\d+)?$/.test(trimmed);
  const changed = trimmed !== selected.balance;

  return (
    <div className="space-y-3">
      <section>
        <h3 className="font-medium">{selected.name}</h3>
        <p className="tabular text-ink-500">{selected.code}</p>
      </section>

      <dl className="grid grid-cols-2 gap-x-3 gap-y-1">
        <dt className="text-ink-500">As read</dt>
        <dd className="tabular text-right">{money(selected.unadjusted_balance)}</dd>
        {corrected && (
          <>
            <dt className="text-ink-500">Corrected</dt>
            <dd className="tabular text-right text-verified-ink">{money(selected.balance)}</dd>
          </>
        )}
        <dt className="text-ink-500">Reporting line</dt>
        <dd className="truncate text-right">{selected.line_code ?? "unmapped"}</dd>
        <dt className="text-ink-500">Mapped by</dt>
        <dd className="text-right">
          {selected.classified_by || "—"}
          {selected.confidence > 0 && ` ${selected.confidence.toFixed(2)}`}
        </dd>
      </dl>

      {selected.polarity_note && (
        <p className="rounded bg-verified-wash px-2 py-1.5 text-verified-ink">{selected.polarity_note}</p>
      )}

      {selected.source && (
        <section className="rounded border border-ink-200">
          <h4 className="border-b border-ink-200 bg-ink-50 px-2 py-1 font-medium">Provenance</h4>
          <p className="px-2 py-1.5 text-ink-600">
            Page {selected.source.page}
            {selected.source.bbox && (
              <span className="tabular block text-ink-500">
                [{selected.source.bbox.map((value) => value.toFixed(0)).join(", ")}]
              </span>
            )}
          </p>
        </section>
      )}

      {!selected.is_subtotal && canPrepare && (
        <section className="overflow-hidden rounded-lg border border-ink-200">
          <h4 className="border-b border-ink-200 bg-ink-50 px-2.5 py-1.5 font-semibold">
            Correct
          </h4>
          <form
            className="space-y-2 px-2.5 py-2.5"
            onSubmit={(event) => {
              event.preventDefault();
              if (!changed || !reason.trim() || !numeric) return;
              onCorrect(selected.code, draft.trim(), reason.trim());
            }}
          >
            {/* The ledger holds one signed balance per account rather than a
                debit and a credit column, so this field wants a sign. Nothing
                on screen used to say so, and the first thing a reviewer does
                with an equity account is type the credit as a positive number,
                move it to the debit side, and watch the parity break with no
                indication of why. The side is named as you type. */}
            <Field
              label="Figure"
              hint={
                numeric && draft.trim()
                  ? `${Number(draft) < 0 ? "Credit" : "Debit"} — a credit is written negative`
                  : "Debit positive, credit negative"
              }
              error={draft.trim() && !numeric ? "That is not a number." : undefined}
            >
              <Input
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                invalid={Boolean(draft.trim()) && !numeric}
                inputMode="decimal"
                className="tabular text-right"
              />
            </Field>
            {numeric && draft.trim() && Number(draft) * Number(selected.balance) < 0 && (
              <Notice>
                This moves {selected.code} from the{" "}
                {Number(selected.balance) < 0 ? "credit" : "debit"} side to the{" "}
                {Number(draft) < 0 ? "credit" : "debit"} side.
              </Notice>
            )}
            <Field label="Reason">
              <Input
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                placeholder="Why? This goes in the audit trail."
              />
            </Field>
            <Button
              type="submit"
              primary
              disabled={!changed || !reason.trim() || !numeric}
              title={
                !changed
                  ? "The figure is unchanged"
                  : !numeric
                    ? "Enter a number"
                    : !reason.trim()
                      ? "A reason is required"
                      : "Record this correction"
              }
              className="w-full"
            >
              Apply correction
            </Button>
            {corrected && (
              <Button onClick={() => onRevert(selected.code)} className="w-full">
                Restore the extracted figure
              </Button>
            )}
            <p className="text-xs text-ink-500">
              The original read is kept whatever you do here.
            </p>
          </form>
        </section>
      )}

      {!selected.is_subtotal && canPrepare && pack && (
        <Reassign selected={selected} pack={pack} onReclassify={onReclassify} />
      )}

      {note && <NoteCard note={note} />}
    </div>
  );
}

function Reassign({
  selected,
  pack,
  onReclassify,
}: {
  selected: AccountRow;
  pack: Pack;
  onReclassify: (code: string, lineCode: string) => void;
}) {
  // The reporting lines the compiled pack actually knows about. Offering the
  // whole taxonomy would list forty captions this client has no accounts for.
  const lines = Array.from(
    new Set(
      pack.statements
        .flatMap((statement) => statement.sections.flatMap((section) => section.lines))
        .filter((line) => !line.is_computed)
        .map((line) => `${line.line_code}\u0000${line.caption}`),
    ),
  )
    .map((entry) => entry.split("\u0000"))
    .sort((a, b) => a[1].localeCompare(b[1]));

  // The account's own line, if the pack does not contain it.
  //
  // A `<select>` whose value matches none of its options does not render
  // blank -- it silently displays the *first* option instead. So an account
  // mapped to a line this pack has no rows for was shown as "Cash and bank
  // balances", which is not a cosmetic slip: it states a mapping the account
  // does not have, in the one panel a reviewer consults to check the mapping.
  //
  // Filtering the list to the pack is still right -- forty captions the client
  // has no accounts for is worse -- but the current line is never filtered out
  // of it, so the control can always represent its own value.
  const current = selected.line_code;
  const options =
    current && !lines.some(([code]) => code === current)
      ? [[current, `${current} — not a line in this pack`], ...lines]
      : lines;

  return (
    <section className="rounded border border-ink-200">
      <h4 className="border-b border-ink-200 bg-ink-50 px-2 py-1 font-medium">
        Reporting line
      </h4>
      <div className="px-2.5 py-2.5">
        <Select
          value={selected.line_code ?? ""}
          aria-label="Reporting line"
          onChange={(event) => onReclassify(selected.code, event.target.value)}
          className="!mt-0"
        >
          <option value="" disabled>
            unmapped
          </option>
          {options.map(([code, caption]) => (
            <option key={code} value={code}>
              {caption}
            </option>
          ))}
        </Select>
        <p className="mt-1.5 text-xs text-ink-500">
          A line you set by hand is left alone the next time the chart is mapped.
        </p>
      </div>
    </section>
  );
}

function NoteCard({ note }: { note: Note }) {
  return (
    <section className="rounded border border-ink-200">
      <h4 className="border-b border-ink-200 bg-ink-50 px-2 py-1 font-medium">
        Note {note.number} — {note.title}
      </h4>
      <table className="w-full border-collapse px-2">
        <tbody>
          {note.rows.slice(0, 8).map((row, index) => (
            <tr key={index} className={row.emphasis ? "font-medium" : ""}>
              <td className="px-2 py-0.5">{row.caption}</td>
              <td className="tabular px-2 py-0.5 text-right">{money(row.current)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Analytics({ ratios }: { ratios: Ratio[] }) {
  if (ratios.length === 0) {
    return (
      <Empty title="No ratios yet" icon={<Activity className="h-4 w-4" />}>
        They are derived from the compiled pack. Map the chart of accounts first.
      </Empty>
    );
  }

  return (
    <table className="w-full border-collapse">
      <tbody>
        {ratios.map((ratio) => (
          <tr key={ratio.name} className="border-b border-ink-100">
            <td className="py-1.5">
              <div>{ratio.name}</div>
              <div className="text-ink-500">{ratio.basis}</div>
            </td>
            <td
              className={`tabular w-24 py-1.5 text-right ${
                ratio.is_flagged ? "text-flagged-ink" : ""
              }`}
            >
              {ratio.current === null ? (
                <span className="text-ink-300" title="denominator is nil">
                  n/a
                </span>
              ) : (
                `${ratio.current}${ratio.unit === "percent" ? "%" : ""}`
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function History({ events }: { events: AuditEvent[] }) {
  if (events.length === 0) {
    return (
      <Empty title="Nothing recorded yet" icon={<Clock className="h-4 w-4" />}>
        Every correction, mapping and sign-off on this engagement appears here.
      </Empty>
    );
  }

  // A rule down the left with a node per entry. The line is what makes a list
  // of timestamps read as a sequence rather than as rows.
  return (
    <ol className="relative space-y-3 pl-4">
      <span className="absolute top-1 bottom-1 left-[3px] w-px bg-ink-200" aria-hidden="true" />
      {events.map((event, index) => (
        <li key={index} className="relative">
          <span
            className="absolute top-1 -left-4 h-[7px] w-[7px] rounded-full border-2 border-surface bg-ink-300"
            aria-hidden="true"
          />
          <div className="tabular text-xs text-ink-500">{when(event.at)}</div>
          <div className="font-medium">{humanise(event.action)}</div>
          {event.detail && <div className="text-ink-600">{event.detail}</div>}
        </li>
      ))}
    </ol>
  );
}
