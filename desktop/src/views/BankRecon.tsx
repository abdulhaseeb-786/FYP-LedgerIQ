import { useState } from "react";

import { ApiError, api } from "../lib/api";
import { money, percent } from "../lib/format";
import type { BankMatch, BankReconciliation, ReconcilingItem } from "../lib/types";
import { Badge, Button, Field, Input, PaneHeader, Problem } from "../components/ui";
import { Setup } from "../components/Setup";

/**
 * Which side of the bridge an item sits on.
 *
 * The prototype's legend splits reconciling items into bank-only and
 * book-only, which is the distinction that decides what a preparer does next:
 * a book-only item waits for the bank, a bank-only item is a posting somebody
 * has to make. The category names carry it, so it is read off them rather than
 * stored twice.
 */
const SIDE: Record<string, { side: "bank" | "book"; tone: "bad" | "info" }> = {
  "unpresented cheque": { side: "book", tone: "info" },
  "uncleared deposit": { side: "book", tone: "info" },
  "direct bank deduction": { side: "bank", tone: "bad" },
  "direct credit not in cash book": { side: "bank", tone: "bad" },
};

function sideOf(item: ReconcilingItem): "bank" | "book" {
  return SIDE[item.category]?.side ?? "bank";
}

/**
 * Module 4. The bridge from the bank's balance to the client's.
 *
 * Three panes, following the prototype: what has been paired off, what has
 * not, and the statement that turns the difference between them into an
 * arithmetic identity. The statement is presented in the order it is filed
 * rather than as a table of matches, because that is the form a reviewer signs
 * and the form that goes in the file.
 */
export function BankRecon({ engagementId, canRun }: { engagementId: string; canRun: boolean }) {
  const [bankBalance, setBankBalance] = useState("");
  const [cashBookBalance, setCashBookBalance] = useState("");
  const [asAt, setAsAt] = useState("");
  const [windowDays, setWindowDays] = useState(5);

  const [result, setResult] = useState<BankReconciliation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run() {
    setBusy(true);
    setError("");
    try {
      setResult(
        await api.reconcileBank(engagementId, {
          bank_balance: bankBalance,
          cash_book_balance: cashBookBalance,
          as_at: asAt || undefined,
          window_days: windowDays,
        }),
      );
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
        screen="bank"
        action={busy ? "Matching…" : "Reconcile"}
        busyLabel={busy ? "Solving the matching problem" : ""}
        permitted={canRun}
        ready={Boolean(bankBalance) && Boolean(cashBookBalance)}
        busy={busy}
        error={error}
        onRun={run}
      >
        <div className="mt-5 grid gap-3 sm:grid-cols-2">
          <Field label="Balance per bank statement">
            <Input
              value={bankBalance}
              onChange={(event) => setBankBalance(event.target.value)}
              placeholder="301550.00"
              className="tabular text-right"
              required
            />
          </Field>
          <Field label="Balance per cash book">
            <Input
              value={cashBookBalance}
              onChange={(event) => setCashBookBalance(event.target.value)}
              placeholder="145000.00"
              className="tabular text-right"
              required
            />
          </Field>
          <Field label="As at" hint="Defaults to the period end">
            <Input type="date" value={asAt} onChange={(event) => setAsAt(event.target.value)} />
          </Field>
          <Field label="Clearing window" hint="Days either side a cheque may clear">
            <Input
              type="number"
              min={0}
              max={30}
              value={windowDays}
              onChange={(event) => setWindowDays(Number(event.target.value))}
              className="tabular"
            />
          </Field>
        </div>
      </Setup>
    );
  }

  const bankOnly = result.items.filter((item) => sideOf(item) === "bank");
  const bookOnly = result.items.filter((item) => sideOf(item) === "book");

  return (
    <div className="flex h-full">
      <section className="flex h-full min-w-0 flex-1 flex-col border-r border-ink-200 bg-surface">
        <PaneHeader title="Matched" subtitle={`${percent(result.match_rate)} of the cash book`} />
        <div className="min-h-0 flex-1 overflow-auto">
          {result.matches.length === 0 ? (
            <p className="px-3 py-2 text-ink-500">Nothing paired off.</p>
          ) : (
            result.matches.map((match, index) => <Match key={index} match={match} />)
          )}
        </div>
      </section>

      <section className="flex h-full min-w-0 flex-1 flex-col border-r border-ink-200 bg-surface">
        <PaneHeader
          title="Reconciling items"
          subtitle={`${result.items.length} outstanding`}
        />
        <div className="min-h-0 flex-1 overflow-auto">
          {result.items.length === 0 ? (
            <p className="px-3 py-2 text-ink-500">Nothing outstanding.</p>
          ) : (
            <>
              <Group title="In the bank, not in the ledger" items={bankOnly} />
              <Group title="In the ledger, not yet at the bank" items={bookOnly} />
            </>
          )}
        </div>
      </section>

      <section className="flex h-full w-[27rem] shrink-0 flex-col bg-surface">
        <PaneHeader title="Reconciliation statement" subtitle={`as at ${result.as_at}`}>
          <Button small onClick={run} disabled={busy || !canRun} title="Reconcile again">
            {busy ? "Matching…" : "Re-run"}
          </Button>
        </PaneHeader>

        <div className="min-h-0 flex-1 overflow-auto p-3">
          <Legend />

          <table className="mt-3 w-full border-collapse">
            <tbody>
              <Line caption="Balance per bank statement" amount={result.bank_balance} strong />
              <Line caption="Add: uncleared deposits" amount={result.uncleared_deposits} indent />
              <Line
                caption="Less: unpresented cheques"
                amount={result.unpresented_cheques}
                indent
              />
              <Line
                caption="Adjusted bank balance"
                amount={result.adjusted_bank_balance}
                strong
                rule
              />

              <tr>
                <td className="h-4" colSpan={2} />
              </tr>

              <Line caption="Balance per cash book" amount={result.cash_book_balance} strong />
              <Line
                caption="Bank movements not in the ledger"
                amount={result.bank_only_movements}
                indent
              />
              <Line
                caption="Adjusted cash book balance"
                amount={result.adjusted_cash_book_balance}
                strong
                total
              />
            </tbody>
          </table>

          {/* The one line that says whether the module did its job. The
              prototype gives it a badge of its own rather than leaving the
              reader to compare the two adjusted balances by eye. */}
          <p
            className={`mt-4 inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-medium ${
              result.is_reconciled
                ? "border-validated/30 bg-validated-wash text-validated-ink"
                : "border-flagged/30 bg-flagged-wash text-flagged-ink"
            }`}
          >
            <span
              className={`inline-block h-1.5 w-1.5 rounded-full ${
                result.is_reconciled ? "bg-validated" : "bg-flagged"
              }`}
            />
            {/* `money` renders nil as an en dash, which is right inside a
                column of figures and wrong here: "Δ –" is not a result. A
                closed bridge is the one number on this screen worth stating in
                full. */}
            {result.is_reconciled ? (
              <>
                Bridge closes · Δ <span className="tabular">0.00</span>
              </>
            ) : (
              <>
                Does not close · Δ <span className="tabular">{money(result.residual)}</span>
              </>
            )}
          </p>

          {!result.is_reconciled && (
            <div className="mt-3">
              <Problem>
                The two sides do not agree. Either a balance was entered wrongly, or the
                statement and cash book cover different periods.
              </Problem>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}

/** The four states a line can be in, named once at the top of the statement. */
function Legend() {
  const entries: { tone: string; label: string }[] = [
    { tone: "bg-validated", label: "Exact" },
    { tone: "bg-caution", label: "Fuzzy" },
    { tone: "bg-flagged", label: "Bank-only" },
    { tone: "bg-ink-300", label: "Book-only" },
  ];
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      {entries.map((entry) => (
        <span key={entry.label} className="flex items-center gap-1.5 text-ink-600">
          <span className={`inline-block h-1.5 w-1.5 rounded-full ${entry.tone}`} />
          {entry.label}
        </span>
      ))}
    </div>
  );
}

/**
 * A pair the solver put together.
 *
 * The score is shown, not just the verdict. A reviewer overriding a match
 * needs to know whether the solver was certain or was reaching, and "0.62"
 * says that where a green tick does not.
 */
function Match({ match }: { match: BankMatch }) {
  const exact = match.score >= 0.999;
  return (
    <div className="flex items-baseline gap-2 border-b border-ink-200 px-3 py-1.5">
      <span
        className={`mt-1.5 inline-block h-1.5 w-1.5 shrink-0 rounded-full ${
          exact ? "bg-validated" : "bg-caution"
        }`}
        title={exact ? "Exact" : "Fuzzy"}
      />
      {/* The pair is the identity of the row, so it is the last thing allowed
          to truncate; the solver's reasoning gives way to it. */}
      <span className="tabular shrink-0 text-ink-800">
        {match.left.join(" + ")} ↔ {match.right.join(" + ")}
      </span>
      {match.is_split && <Badge tone="info">split</Badge>}
      <span className="min-w-0 flex-1 truncate text-ink-500" title={match.reasons.join("; ")}>
        {match.reasons.join("; ")}
      </span>
      <span className="tabular shrink-0 text-ink-500">{match.score.toFixed(2)}</span>
    </div>
  );
}

function Group({ title, items }: { title: string; items: ReconcilingItem[] }) {
  if (items.length === 0) return null;
  return (
    <>
      <h4 className="sticky top-0 z-10 border-b border-ink-200 bg-ink-100 px-3 py-1 font-medium text-ink-600">
        {title}
      </h4>
      {items.map((item) => {
        const tone = SIDE[item.category]?.tone ?? "neutral";
        return (
          <div key={item.ref} className="flex items-baseline gap-2 border-b border-ink-200 px-3 py-1.5">
            <span className="tabular shrink-0 text-ink-500">{item.ref}</span>
            <span className="min-w-0 flex-1 truncate text-ink-900" title={item.description}>
              {item.description}
            </span>
            <Badge tone={tone}>{item.category}</Badge>
            <span className="shrink-0 text-ink-500">{item.when ?? ""}</span>
            <span className="tabular shrink-0 text-ink-900">{money(item.amount)}</span>
          </div>
        );
      })}
    </>
  );
}

function Line({
  caption,
  amount,
  indent,
  rule,
  total,
  strong,
}: {
  caption: string;
  amount: string;
  indent?: boolean;
  rule?: boolean;
  total?: boolean;
  strong?: boolean;
}) {
  const border = total
    ? "border-t border-b-4 border-double border-ink-800"
    : rule
      ? "border-t border-ink-300"
      : "";
  return (
    <tr className={strong ? "font-semibold" : ""}>
      <td className={`py-1 ${indent ? "pl-4" : ""}`}>{caption}</td>
      <td className={`tabular w-32 py-1 text-right ${border}`}>{money(amount)}</td>
    </tr>
  );
}
