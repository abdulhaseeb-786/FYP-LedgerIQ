import { useState } from "react";

import { Setup } from "../components/Setup";
import { ApiError, api } from "../lib/api";
import { money, percent, quantity } from "../lib/format";
import type { MatchRow, ThreeWay as ThreeWayResult } from "../lib/types";
import {
  Button,
  PaneHeader,
  Stat,
  Th,
} from "../components/ui";

/**
 * Module 6. Invoice against order against goods received.
 *
 * The traffic-light colouring the specification asks for, with the meaning
 * stated rather than assumed: green is not "correct", it is "the invoice
 * agrees with what arrived". An order not yet fully delivered is amber because
 * it resolves itself; a price overcharge is red because somebody has to
 * recover money.
 */
const VERDICT: Record<string, { tone: Tone; means: string }> = {
  matched: { tone: "good", means: "the invoice agrees with what was received" },
  "partial delivery": {
    tone: "warn",
    means: "more was received than has been invoiced; the rest is still to come",
  },
  "over delivered": { tone: "bad", means: "more has been invoiced than was received" },
  "price variance": { tone: "bad", means: "the unit price billed differs from the price ordered" },
  "not ordered": { tone: "bad", means: "no purchase order line corresponds to this" },
  "not received": { tone: "bad", means: "invoiced, but no goods received note" },
  "not invoiced": { tone: "warn", means: "ordered or received but not yet billed" },
};

type Tone = "good" | "bad" | "warn" | "neutral";

/**
 * The left edge of a row, and the ground behind it.
 *
 * The prototype carries the verdict twice: a 3px bar on the leading edge and a
 * very faint tint across the line. Neither is a wash -- a badge's fill run the
 * width of a table would drown the figures it is meant to qualify -- and the
 * bar is what survives when three panes are scanned across rather than down,
 * because it lands in the same place on every line.
 */
const TINT: Record<Tone, string> = {
  good: "border-l-validated",
  warn: "border-l-caution bg-caution-tint",
  bad: "border-l-flagged bg-flagged-tint",
  neutral: "border-l-ink-300",
};

function toneOf(row: MatchRow): Tone {
  return VERDICT[row.verdict]?.tone ?? "neutral";
}

export function ThreeWay({ engagementId, canRun }: { engagementId: string; canRun: boolean }) {
  const [result, setResult] = useState<ThreeWayResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [onlyExceptions, setOnlyExceptions] = useState(true);

  async function run() {
    setBusy(true);
    setError("");
    try {
      setResult(await api.threeWay(engagementId));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
      setResult(null);
    } finally {
      setBusy(false);
    }
  }

  if (!result) {
    return (
      <Setup
        screen="three-way"
        title="Three-way matching"
        blurb="Supplier invoices against purchase orders and goods received notes. Quantities are converted to a common base unit first, so an order in cartons and an invoice in pieces compare correctly."
        action={busy ? "Matching…" : "Run matching"}
        busyLabel={busy ? "Pairing line items" : ""}
        permitted={canRun}
        busy={busy}
        error={error}
        onRun={run}
      />
    );
  }

  // Filtered once, for all three panes. The panes are read across, so they
  // have to be showing the same lines in the same order; filtering per pane
  // would put a different row on line four of each.
  const rows = onlyExceptions
    ? result.rows.filter((row) => row.verdict !== "matched")
    : result.rows;

  return (
    <div className="flex h-full">
      {/* Three documents, three panes, read across. The whole point of the
          module is that a line is only correct if the same line agrees in all
          three, and stacking them as one wide table asks the reader to hold a
          row identity across eight columns instead of one. */}
      <Document
        title="Purchase order"
        meta={`${rows.length} of ${result.rows.length} lines`}
        action={
          <label className="flex items-center gap-1.5 whitespace-nowrap text-ink-600">
            <input
              type="checkbox"
              checked={onlyExceptions}
              onChange={(event) => setOnlyExceptions(event.target.checked)}
            />
            Exceptions only
          </label>
        }
      >
        {rows.map((row, index) => (
          <Line key={index} row={row} qty={row.ordered} unit={row.order_price} />
        ))}
      </Document>

      <Document title="Goods received note" meta={`${rows.length} lines`}>
        {rows.map((row, index) => (
          <Line key={index} row={row} qty={row.received} unit={null} />
        ))}
      </Document>

      <Document
        title="Supplier invoice"
        meta={`${rows.length} lines`}
        action={
          <Button small onClick={run} disabled={busy || !canRun} title="Match again">
            {busy ? "Matching…" : "Re-run"}
          </Button>
        }
        footer={<Verdicts result={result} />}
      >
        {rows.map((row, index) => (
          <Line
            key={index}
            row={row}
            qty={row.invoiced}
            unit={row.invoice_price}
            variance={row.value_variance}
          />
        ))}
      </Document>
    </div>
  );
}

/** One of the three documents, as a pane. */
function Document({
  title,
  meta,
  children,
  action,
  footer,
}: {
  title: string;
  meta: string;
  children: React.ReactNode;
  action?: React.ReactNode;
  footer?: React.ReactNode;
}) {
  return (
    <section
      className={`flex h-full min-w-0 flex-1 flex-col bg-surface ${
        footer ? "" : "border-r border-ink-200"
      }`}
    >
      <PaneHeader title={title} subtitle={meta}>
        {action}
      </PaneHeader>

      <div className="min-h-0 flex-1 overflow-auto">
        <table className="w-full table-fixed border-collapse">
          <colgroup>
            <col />
            <col className="w-[4.5rem]" />
            <col className="w-[4.5rem]" />
            {footer && <col className="w-[5.5rem]" />}
          </colgroup>
          <thead className="sticky top-0 z-10 bg-ink-100 text-ink-600 shadow-[0_1px_0_var(--ink-200)]">
            <tr>
              <Th className="pl-3">Item</Th>
              <Th right>Qty</Th>
              <Th right>Unit</Th>
              {footer && (
                <Th right className="pr-3">
                  Variance
                </Th>
              )}
            </tr>
          </thead>
          <tbody>{children}</tbody>
        </table>
        {footer}
      </div>
    </section>
  );
}

/** What the match came to, under the invoice it is a verdict on. */
function Verdicts({ result }: { result: ThreeWayResult }) {
  const count = (tone: Tone) => result.rows.filter((row) => toneOf(row) === tone).length;

  return (
    <div className="border-t border-ink-200 p-3">
      <div className="grid grid-cols-2 gap-2 xl:grid-cols-4">
        <Stat lead size="sm" label="full match" value={String(count("good"))} tone="good" />
        <Stat lead size="sm" label="partial delivery" value={String(count("warn"))} tone="warn" />
        <Stat
          lead
          size="sm"
          label="exceptions"
          value={String(result.exceptions)}
          tone={result.exceptions ? "bad" : "good"}
        />
        <Stat
          lead
          size="sm"
          label="total variance"
          value={money(result.total_variance)}
          tone={Number(result.total_variance) ? "bad" : undefined}
          hint="Quantity and price differences, valued"
        />
      </div>

      <p className="mt-3 text-ink-500">
        {percent(result.clean_rate)} of lines agree across all three documents.
      </p>

      {result.exceptions > 0 && (
        <p className="mt-2 rounded-md border border-flagged/30 bg-flagged-wash px-3 py-2 text-center font-medium text-flagged-ink">
          Hold invoice · {result.exceptions} line{result.exceptions === 1 ? "" : "s"} to resolve ·{" "}
          <span className="tabular">{money(result.total_variance)}</span>
        </p>
      )}
    </div>
  );
}

/**
 * One line of one document.
 *
 * No totals. The service returns a quantity and a unit price but not a line
 * value, and the one rule this interface does not break is that it never does
 * arithmetic on a figure -- a number multiplied in the browser is a number no
 * working paper can be tied back to. The columns the service can answer are
 * shown; the rest are not invented.
 */
function Line({
  row,
  qty,
  unit,
  variance,
}: {
  row: MatchRow;
  qty: string;
  unit: string | null;
  variance?: string;
}) {
  const tone = toneOf(row);
  const verdict = VERDICT[row.verdict];

  return (
    <tr className={`border-b border-l-[3px] border-b-ink-200 ${TINT[tone]}`}>
      <td className="py-1.5 pr-2 pl-3 align-top">
        <div className="truncate text-ink-900" title={row.description}>
          {row.description}
        </div>
        {/* The verdict is named, then explained. The notes say why a line is
            a price variance; they are not a substitute for saying that it is
            one, and the colour alone cannot be read aloud in a review note. */}
        <div
          className="truncate text-ink-500"
          title={[verdict?.means, ...row.notes].filter(Boolean).join(" · ")}
        >
          {[row.verdict, ...row.notes].join(" · ")}
        </div>
      </td>
      <td className="tabular px-2 py-1.5 text-right align-top">{quantity(qty)}</td>
      <td className="tabular px-2 py-1.5 text-right align-top">{quantity(unit)}</td>
      {variance !== undefined && (
        <td
          className={`tabular py-1.5 pr-3 pl-2 text-right align-top ${
            Number(variance) ? "font-medium text-flagged-ink" : "text-ink-500"
          }`}
        >
          {money(variance)}
        </td>
      )}
    </tr>
  );
}

