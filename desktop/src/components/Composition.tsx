import { useMemo, useState } from "react";

import { money } from "../lib/format";
import type { AccountRow } from "../lib/types";

/**
 * What the chart of accounts is made of.
 *
 * This sits where the inspector is otherwise blank — before a row is chosen,
 * the honest answer to "what am I looking at" is the shape of the whole chart,
 * not an instruction to click something.
 *
 * It is a stacked bar rather than a donut. The five elements are read against
 * each other and against the total, both of which a straight line supports and
 * a ring does not: nobody compares two arcs on opposite sides of a circle.
 *
 * Every segment is a button. Choosing one selects that element's largest
 * account, which is the row a reviewer opens first anyway, and puts the
 * inspector into its normal state with the grid scrolled to match.
 */

/* The Fifth Schedule order, top to bottom, so the bar reads as a balance sheet
   followed by a profit and loss rather than as alphabetised categories. */
const ELEMENTS = [
  { key: "asset", label: "Assets", fill: "var(--verified)" },
  { key: "liability", label: "Liabilities", fill: "var(--flagged)" },
  { key: "equity", label: "Equity", fill: "var(--champagne)" },
  { key: "income", label: "Income", fill: "var(--validated)" },
  { key: "expense", label: "Expenses", fill: "var(--brand)" },
] as const;

interface Slice {
  key: string;
  label: string;
  fill: string;
  total: number;
  count: number;
  share: number;
}

/** Magnitude, because a credit balance carried as negative still occupies the
    chart. A signed sum would net income against expenses and draw nothing. */
function weight(row: AccountRow): number {
  const value = Number(String(row.balance).replace(/[(),\s]/g, "").replace(/^-/, ""));
  return Number.isFinite(value) ? Math.abs(value) : 0;
}

export function Composition({
  accounts,
  currency,
  onSelect,
}: {
  accounts: AccountRow[];
  currency: string;
  onSelect: (row: AccountRow) => void;
}) {
  const [hovered, setHovered] = useState<string | null>(null);

  const { slices, unclassified, largest } = useMemo(() => {
    // Subtotals are already the sum of the rows above them; counting both
    // would double every element and make the shares meaningless.
    const rows = accounts.filter((row) => !row.is_subtotal);

    const totals = new Map<string, { total: number; count: number; top: AccountRow | null }>();
    let unmapped = 0;

    for (const row of rows) {
      const element = (row.element ?? "").toLowerCase();
      if (!ELEMENTS.some((candidate) => candidate.key === element)) {
        unmapped += 1;
        continue;
      }
      const bucket = totals.get(element) ?? { total: 0, count: 0, top: null };
      bucket.total += weight(row);
      bucket.count += 1;
      if (!bucket.top || weight(row) > weight(bucket.top)) bucket.top = row;
      totals.set(element, bucket);
    }

    const grand = [...totals.values()].reduce((sum, bucket) => sum + bucket.total, 0);

    return {
      unclassified: unmapped,
      largest: new Map([...totals].map(([key, bucket]) => [key, bucket.top])),
      slices: ELEMENTS.map<Slice>((element) => {
        const bucket = totals.get(element.key);
        return {
          ...element,
          total: bucket?.total ?? 0,
          count: bucket?.count ?? 0,
          share: grand > 0 ? (bucket?.total ?? 0) / grand : 0,
        };
      }).filter((slice) => slice.count > 0),
    };
  }, [accounts]);

  if (slices.length === 0) {
    return (
      <p className="px-4 py-6 text-center text-ink-500">
        Nothing in this chart is classified yet. Classify the trial balance to
        see what it is made of.
      </p>
    );
  }

  const focus = slices.find((slice) => slice.key === hovered) ?? null;

  return (
    <div className="p-4">
      <div className="text-2xs tracking-[0.16em] text-ink-500 uppercase">Composition</div>

      {/* The reading, above the bar. Held at a fixed height so moving along the
          segments does not shift the bar under the pointer. */}
      <div className="mt-2.5 h-11">
        <div className="tabular text-2xl leading-tight font-semibold text-ink-900">
          {focus ? money(String(Math.round(focus.total))) : accounts.length}
          {!focus && <span className="ml-1.5 text-sm font-normal text-ink-500">accounts</span>}
        </div>
        <div className="truncate text-xs text-ink-500">
          {focus
            ? `${focus.label} · ${focus.count} account${focus.count === 1 ? "" : "s"} · ${(
                focus.share * 100
              ).toFixed(1)}% · ${currency}`
            : "Point at a band to read its total."}
        </div>
      </div>

      <div
        className="mt-3 flex h-9 gap-px overflow-hidden rounded-md"
        onMouseLeave={() => setHovered(null)}
      >
        {slices.map((slice, index) => {
          const top = largest.get(slice.key);
          const dim = hovered !== null && hovered !== slice.key;
          return (
            <button
              key={slice.key}
              type="button"
              // A hairline floor, so an element worth 0.2% of the chart is
              // still a target rather than a line the pointer cannot land on.
              style={{
                flexGrow: Math.max(slice.share, 0.04),
                background: slice.fill,
                opacity: dim ? 0.28 : 1,
                transitionDelay: `${index * 40}ms`,
              }}
              className="min-w-0 transition-[opacity,transform] duration-300 hover:scale-y-110"
              onMouseEnter={() => setHovered(slice.key)}
              onFocus={() => setHovered(slice.key)}
              onBlur={() => setHovered(null)}
              onClick={() => top && onSelect(top)}
              title={`${slice.label} — open ${top?.name ?? "the largest account"}`}
              aria-label={`${slice.label}, ${slice.count} accounts, ${(slice.share * 100).toFixed(
                0,
              )} percent`}
            />
          );
        })}
      </div>

      <ul className="mt-3 space-y-1">
        {slices.map((slice) => (
          <li
            key={slice.key}
            className={`flex items-center gap-2 text-xs transition-opacity duration-200 ${
              hovered !== null && hovered !== slice.key ? "opacity-45" : ""
            }`}
            onMouseEnter={() => setHovered(slice.key)}
          >
            <span
              className="h-1.5 w-1.5 shrink-0 rounded-full"
              style={{ background: slice.fill }}
              aria-hidden="true"
            />
            <span className="min-w-0 flex-1 truncate text-ink-700">{slice.label}</span>
            <span className="tabular text-ink-500">{(slice.share * 100).toFixed(1)}%</span>
          </li>
        ))}
      </ul>

      {unclassified > 0 && (
        <p className="mt-3 border-t border-ink-200 pt-2.5 text-xs text-caution-ink">
          {unclassified} account{unclassified === 1 ? " is" : "s are"} not mapped to an
          element and {unclassified === 1 ? "is" : "are"} excluded from these shares.
        </p>
      )}
    </div>
  );
}
