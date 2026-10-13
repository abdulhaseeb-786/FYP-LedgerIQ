import { Fragment, useEffect, useState } from "react";

import { ApiError, api } from "../lib/api";
import { money, percent } from "../lib/format";
import type { SalesTax, Withholding } from "../lib/types";
import {
  Badge,
  Button,
  Empty,
  Field,
  Input,
  PaneHeader,
  PaneTabs,
  Problem,
  Spinner,
  Stat,
  Th,
} from "../components/ui";

/**
 * Module 5. Withholding tax and sales tax input validation.
 *
 * Both halves lead with the exposure, because the number the partner asks for
 * is "how much are we short", not "how many rows did you check". The workings
 * for each line are shown in full: a tax finding that cannot be explained back
 * to the client is not usable.
 *
 * The prototype's layout carries that: the assessments fill the screen and the
 * exposure sits in a rail beside them, in view the whole time rather than
 * scrolled past on the way to the rows it summarises.
 */
const FINDING_TONE: Record<string, "good" | "bad" | "neutral" | "info"> = {
  correct: "good",
  "below the annual threshold": "neutral",
  "under deducted": "bad",
  "not deducted": "bad",
  "over deducted": "info",
  "payment category not recognised": "info",
  allowed: "good",
  "input tax does not agree with the applicable rate": "bad",
  "input tax on an exempt supply is not claimable": "bad",
  "supplier is not registered for sales tax": "bad",
  "no tax invoice held": "bad",
  "supply category not recognised": "info",
};

type Tab = "withholding" | "sales";

export function TaxReview({ engagementId, canRun }: { engagementId: string; canRun: boolean }) {
  const [tab, setTab] = useState<Tab>("withholding");

  const [withholding, setWithholding] = useState<Withholding | null>(null);
  const [sales, setSales] = useState<SalesTax | null>(null);
  const [outputTax, setOutputTax] = useState("");

  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  /**
   * Which source files this engagement actually has.
   *
   * Without this the screen offered both halves unconditionally and answered a
   * 404 — "no purchase register" — only once the button had been pressed. The
   * checklist on the ingest screen already knew; this screen just was not
   * asking. Now a half whose source is missing says so before it is clicked.
   */
  const [supplied, setSupplied] = useState<Set<string>>(() => new Set());

  useEffect(() => {
    api
      .datasets(engagementId)
      .then((rows) =>
        setSupplied(new Set(rows.filter((row) => row.is_present).map((row) => row.kind))),
      )
      .catch(() => setSupplied(new Set()));
  }, [engagementId]);

  const hasPayments = supplied.has("payment_register");
  const hasPurchases = supplied.has("purchase_register");

  async function runWithholding() {
    setBusy("Applying the rate matrices");
    setError("");
    try {
      setWithholding(await api.withholding(engagementId));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
      setWithholding(null);
    } finally {
      setBusy("");
    }
  }

  async function runSales() {
    setBusy("Checking each claim");
    setError("");
    try {
      setSales(await api.salesTax(engagementId, outputTax));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
      setSales(null);
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="flex h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <PaneTabs
          label="Tax review"
          value={tab}
          onChange={setTab}
          options={[
            {
              value: "withholding",
              label: <TabLabel text="Withholding tax" ready={hasPayments} />,
              title: hasPayments ? undefined : "Needs the vendor payment register",
            },
            {
              value: "sales",
              label: <TabLabel text="Sales tax input — Annex-C" ready={hasPurchases} />,
              title: hasPurchases ? undefined : "Needs the purchase register",
            },
          ]}
        />

        <div className="min-h-0 flex-1 overflow-auto">
          {error && (
            <div className="p-3">
              <Problem>{error}</Problem>
            </div>
          )}
          {busy && (
            <div className="p-3">
              <Spinner label={busy} />
            </div>
          )}

          {tab === "withholding" ? (
            withholding ? (
              <WithholdingTable report={withholding} />
            ) : (
              !busy && <NotRun what="the vendor payment register" />
            )
          ) : sales ? (
            <SalesTable report={sales} />
          ) : (
            !busy && <NotRun what="the purchase register and the period's output tax" />
          )}
        </div>
      </div>

      <aside className="flex w-[21rem] shrink-0 flex-col border-l border-ink-200 bg-surface">
        <PaneHeader
          title={tab === "withholding" ? "Withholding exposure" : "Sales tax position"}
          subtitle={withholding ? `rates ${withholding.rate_version}` : undefined}
        />

        <div className="min-h-0 flex-1 space-y-2 overflow-auto p-3">
          {tab === "withholding" ? (
            <>
              {withholding ? (
                <>
                  <Stat
                    label="Under-deducted"
                    value={money(withholding.under_deducted)}
                    tone={Number(withholding.under_deducted) ? "bad" : "good"}
                    hint="The company's exposure if assessed"
                  />
                  <Stat label="Over-deducted" value={money(withholding.over_deducted)} />
                  <Stat
                    label="Compliant"
                    value={percent(withholding.compliance_rate)}
                    sub={`${withholding.exceptions} exception${
                      withholding.exceptions === 1 ? "" : "s"
                    }`}
                  />
                  <Stat label="Total required" value={money(withholding.total_required)} />
                  <Stat label="Total deducted" value={money(withholding.total_deducted)} />
                </>
              ) : (
                <p className="text-ink-500">
                  Recomputes what each section of the Ordinance required and compares it to
                  what was actually deducted.
                </p>
              )}

              {/* The point the prototype makes in its rate rail, which is worth
                  making whether or not the matrix itself is on screen: the rates
                  are data, resolved by transaction date, not constants compiled
                  into the product. */}
              <p className="pt-1 text-ink-500">
                Rates are a client-configurable table resolved by transaction date, so a
                prior period is recomputed on the rates that applied then — not on today's.
              </p>

              {hasPayments ? (
                <Button
                  primary
                  className="w-full"
                  onClick={runWithholding}
                  disabled={Boolean(busy) || !canRun}
                >
                  {withholding ? "Recompute withholding" : "Review withholding"}
                </Button>
              ) : (
                <Missing source="vendor payment register" />
              )}
              {!canRun && <p className="text-ink-500">Your role cannot run this.</p>}
            </>
          ) : (
            <>
              {sales ? (
                <>
                  <Stat
                    label="Over-claimed"
                    value={money(sales.over_claimed)}
                    tone={Number(sales.over_claimed) ? "bad" : "good"}
                  />
                  <Stat
                    label="Admissible input tax"
                    value={money(sales.admissible_input_tax)}
                    hint="After the statutory cap on output tax"
                  />
                  <Stat
                    label="Carried forward"
                    value={money(sales.carried_forward)}
                    hint="Allowable but restricted this period"
                  />
                  <Stat label="Net payable" value={money(sales.net_payable)} />
                </>
              ) : (
                <p className="text-ink-500">
                  Checks each input tax claim against the rate for the supply and the
                  evidence held for it.
                </p>
              )}

              <div className="pt-1">
                <Field label="Output tax for the period" hint="From the sales tax return">
                  <Input
                    value={outputTax}
                    onChange={(event) => setOutputTax(event.target.value)}
                    placeholder="20000.00"
                    className="tabular text-right"
                  />
                </Field>
              </div>

              {hasPurchases ? (
                <Button
                  primary
                  className="w-full"
                  onClick={runSales}
                  disabled={Boolean(busy) || !canRun || !outputTax}
                >
                  {sales ? "Recheck input tax" : "Validate input tax"}
                </Button>
              ) : (
                <Missing source="purchase register" />
              )}
              {!canRun && <p className="text-ink-500">Your role cannot run this.</p>}
            </>
          )}
        </div>
      </aside>
    </div>
  );
}

function NotRun({ what }: { what: string }) {
  return (
    <div className="pt-10">
      <Empty title="Not run yet">Needs {what}. Start it from the panel on the right.</Empty>
    </div>
  );
}

/**
 * A tab whose source file is not in the engagement yet.
 *
 * Marked rather than hidden. A half that vanishes reads as a feature the
 * product does not have; a half that is visibly waiting on a file reads as a
 * step the user has not done, which is what it is.
 */
function TabLabel({ text, ready }: { text: string; ready: boolean }) {
  if (ready) return <>{text}</>;
  return (
    <span className="flex items-center gap-1.5">
      {text}
      <span className="h-1.5 w-1.5 rounded-full bg-caution" aria-label="source file missing" />
    </span>
  );
}

/** Says which file is wanted, and where it goes, instead of failing on click. */
function Missing({ source }: { source: string }) {
  return (
    <p className="rounded-md border border-caution/35 bg-caution-wash px-3 py-2 text-ink-800">
      Upload the <strong>{source}</strong> under <strong>Ingest &amp; scan</strong> before
      this can run.
    </p>
  );
}

function WithholdingTable({ report }: { report: Withholding }) {
  return (
    <table className="w-full border-collapse">
      <thead className="sticky top-0 z-10 bg-ink-100 text-ink-600 shadow-[0_1px_0_var(--ink-200)]">
        <tr>
          <Th className="w-20 pl-3">Voucher</Th>
          <Th>Payee</Th>
          <Th className="w-24">Date</Th>
          <Th right>Gross</Th>
          <Th className="w-20">Section</Th>
          <Th right className="w-14">
            Rate
          </Th>
          <Th right>Required</Th>
          <Th right>Deducted</Th>
          <Th right>Variance</Th>
          <Th className="w-36 pr-3">Finding</Th>
        </tr>
      </thead>
      <tbody>
        {report.assessments.map((item) => (
          // The assessment and its workings are two sibling rows, so the group
          // needs an explicit Fragment to carry the key.
          <Fragment key={item.ref}>
            <tr className="border-b border-ink-200">
              <td className="tabular py-1.5 pr-2 pl-3 text-ink-500">{item.ref}</td>
              <td className="truncate px-2 py-1.5">{item.payee}</td>
              <td className="tabular px-2 py-1.5 whitespace-nowrap">{item.when}</td>
              <td className="tabular px-2 py-1.5 text-right">{money(item.gross_amount)}</td>
              <td className="tabular px-2 py-1.5">{item.section}</td>
              <td className="tabular px-2 py-1.5 text-right">{item.applicable_rate}%</td>
              <td className="tabular px-2 py-1.5 text-right">{money(item.required)}</td>
              <td className="tabular px-2 py-1.5 text-right">{money(item.deducted)}</td>
              <td
                className={`tabular px-2 py-1.5 text-right ${
                  Number(item.variance) > 0 ? "font-medium text-flagged-ink" : ""
                }`}
              >
                {money(item.variance)}
              </td>
              <td className="py-1.5 pr-3 pl-2">
                <Badge tone={FINDING_TONE[item.finding] ?? "neutral"}>{item.finding}</Badge>
              </td>
            </tr>
            {item.workings && (
              <tr className="border-b border-ink-200">
                <td colSpan={10} className="px-3 pb-1.5 pl-6 text-ink-500">
                  {item.workings}
                </td>
              </tr>
            )}
          </Fragment>
        ))}
        <tr className="border-t-2 border-ink-800 font-semibold">
          <td className="py-1.5 pr-2 pl-3" colSpan={6}>
            Totals
          </td>
          <td className="tabular px-2 py-1.5 text-right">{money(report.total_required)}</td>
          <td className="tabular px-2 py-1.5 text-right">{money(report.total_deducted)}</td>
          <td className="tabular px-2 py-1.5 text-right text-flagged-ink">
            {money(report.under_deducted)}
          </td>
          <td className="pr-3" />
        </tr>
      </tbody>
    </table>
  );
}

function SalesTable({ report }: { report: SalesTax }) {
  return (
    <table className="w-full border-collapse">
      <thead className="sticky top-0 z-10 bg-ink-100 text-ink-600 shadow-[0_1px_0_var(--ink-200)]">
        <tr>
          <Th className="w-20 pl-3">Invoice</Th>
          <Th>Supplier</Th>
          <Th className="w-24">Date</Th>
          <Th right>Taxable value</Th>
          <Th right className="w-14">
            Rate
          </Th>
          <Th right>Claimed</Th>
          <Th right>Allowable</Th>
          <Th right>Variance</Th>
          <Th className="w-48 pr-3">Finding</Th>
        </tr>
      </thead>
      <tbody>
        {report.assessments.map((item) => (
          <tr key={item.ref} className="border-b border-ink-200">
            <td className="tabular py-1.5 pr-2 pl-3 text-ink-500">{item.ref}</td>
            <td className="truncate px-2 py-1.5">{item.supplier}</td>
            <td className="tabular px-2 py-1.5 whitespace-nowrap">{item.when}</td>
            <td className="tabular px-2 py-1.5 text-right">{money(item.taxable_value)}</td>
            <td className="tabular px-2 py-1.5 text-right">{item.applicable_rate}%</td>
            <td className="tabular px-2 py-1.5 text-right">{money(item.claimed)}</td>
            <td className="tabular px-2 py-1.5 text-right">{money(item.allowable)}</td>
            <td
              className={`tabular px-2 py-1.5 text-right ${
                Number(item.variance) > 0 ? "font-medium text-flagged-ink" : ""
              }`}
            >
              {money(item.variance)}
            </td>
            <td className="py-1.5 pr-3 pl-2">
              <Badge tone={FINDING_TONE[item.finding] ?? "neutral"}>{item.finding}</Badge>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
