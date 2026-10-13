import { useEffect, useRef } from "react";

import { isNegative, money } from "../lib/format";
import type { AccountRow, TrialBalance } from "../lib/types";

/**
 * The document, as the machine read it — and the other half of the link.
 *
 * This pane used to report *about* the document (filename, backend, row count)
 * without ever showing it. The one question a reviewer has in front of a
 * trial balance is "where did this figure come from", and a row count does not
 * answer it.
 *
 * So the sheet is reconstructed from what was extracted and laid out the way
 * the source is laid out: description on the left, debit and credit in their
 * own columns, a double-ruled total at the foot. Selecting a row in the grid
 * highlights it here and scrolls it into view; clicking a row here selects it
 * in the grid. The two panes stop being two lists of the same thing and become
 * one document with a cursor in it.
 *
 * It is deliberately a *reconstruction*, not a photograph, and it says so. A
 * cropped image of the original page would be better, but a PDF text layer and
 * a spreadsheet — the two inputs that matter — have no raster to crop. The
 * page and bounding box travel with every figure for the day the vision
 * backend has a checkpoint to render from; until then, showing a faithful
 * transcription and being honest about which it is beats showing nothing.
 */

/** Below this the extraction is worth a second look before it is relied on. */
const UNCERTAIN = 0.78;

export function SourceSheet({
  trialBalance,
  filename,
  selected,
  onSelect,
}: {
  trialBalance: TrialBalance;
  filename?: string;
  selected: AccountRow | null;
  onSelect: (row: AccountRow) => void;
}) {
  const scroller = useRef<HTMLDivElement>(null);

  // Bring the selected row into view when the selection came from the grid.
  // `block: "nearest"` rather than "center": a row already on screen should
  // not make the sheet jump, which is what centring does on every click.
  useEffect(() => {
    if (!selected) return;
    scroller.current
      ?.querySelector(`[data-code="${CSS.escape(selected.code)}"]`)
      ?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [selected]);

  const postable = trialBalance.accounts.filter((row) => !row.is_subtotal);

  return (
    <section className="overflow-hidden rounded-lg border border-ink-200 bg-surface">
      <header className="border-b border-ink-200 px-3 py-2 text-center">
        <h3 className="truncate font-semibold text-ink-900" title={filename}>
          {filename || "Trial balance"}
        </h3>
        <p className="tabular mt-0.5 text-2xs tracking-[0.12em] text-ink-500 uppercase">
          {trialBalance.period_label} · all amounts in {trialBalance.currency}
        </p>
      </header>

      <div ref={scroller} className="max-h-[26rem] overflow-auto">
        <table className="w-full border-collapse text-xs">
          <thead className="sticky top-0 z-10 bg-ink-50 text-ink-500">
            <tr>
              <th className="px-3 py-1.5 text-left font-medium">Account description</th>
              <th className="px-2 py-1.5 text-right font-medium whitespace-nowrap">Debit</th>
              <th className="px-3 py-1.5 text-right font-medium whitespace-nowrap">Credit</th>
            </tr>
          </thead>
          <tbody>
            {postable.map((row) => {
              const credit = isNegative(row.balance);
              const figure = money(row.balance).replace(/[()]/g, "");
              const on = selected?.code === row.code;
              const shaky = row.confidence > 0 && row.confidence < UNCERTAIN;

              return (
                <tr
                  key={row.code}
                  data-code={row.code}
                  onClick={() => onSelect(row)}
                  // A row of a document, made clickable. `aria-selected` rather
                  // than a visual highlight alone, so the link between the two
                  // panes is reported and not merely drawn.
                  aria-selected={on}
                  tabIndex={0}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      onSelect(row);
                    }
                  }}
                  className={`cursor-pointer border-b border-ink-200/70 transition-colors duration-100 last:border-0 ${
                    on
                      ? "bg-validated-wash"
                      : shaky
                        ? "bg-caution-wash/50 hover:bg-caution-wash"
                        : "hover:bg-ink-50"
                  }`}
                >
                  <td className="relative py-1.5 pr-2 pl-3">
                    {/* The marker for the selected row sits in the padding, so
                        turning it on never reflows the text beside it. */}
                    <span
                      aria-hidden="true"
                      className={`absolute inset-y-0 left-0 w-[2px] ${
                        on ? "bg-validated" : shaky ? "bg-caution" : "bg-transparent"
                      }`}
                    />
                    <span className="tabular text-ink-500">{row.code}</span>
                    <span className="mx-1.5 text-ink-400" aria-hidden="true">
                      —
                    </span>
                    <span className={on ? "font-medium text-ink-900" : "text-ink-800"}>
                      {row.name}
                    </span>
                    {shaky && (
                      <span
                        className="ml-2 rounded bg-caution-wash px-1 py-px text-2xs whitespace-nowrap text-caution-ink"
                        title="The extractor was not confident about this row"
                      >
                        {(row.confidence * 100).toFixed(0)}% read
                      </span>
                    )}
                  </td>
                  <td className="tabular px-2 py-1.5 text-right text-ink-800">
                    {credit ? <span className="text-ink-300">—</span> : figure}
                  </td>
                  <td className="tabular px-3 py-1.5 text-right text-ink-800">
                    {credit ? figure : <span className="text-ink-300">—</span>}
                  </td>
                </tr>
              );
            })}
          </tbody>

          {/* Double-ruled, the way a hand-prepared trial balance closes. */}
          <tfoot className="sticky bottom-0 bg-ink-50 font-semibold text-ink-900 shadow-[0_-1px_0_var(--ink-300)]">
            <tr className="border-t-2 border-double border-ink-400">
              <td className="px-3 py-1.5">Totals</td>
              <td className="tabular px-2 py-1.5 text-right">
                {money(trialBalance.total_debits)}
              </td>
              <td className="tabular px-3 py-1.5 text-right">
                {money(trialBalance.total_credits)}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>

      <p className="border-t border-ink-200 px-3 py-1.5 text-2xs text-ink-500">
        Transcribed from the source, not a scan of it — every figure carries the
        page and position it was read from.
      </p>
    </section>
  );
}
