import { useEffect, useState } from "react";

import { ApiError, api } from "../lib/api";
import { money, when } from "../lib/format";
import type { Benford, JournalTests as Report, Ratio, RiskEntry } from "../lib/types";
import { Badge, Button, PaneHeader, Stat } from "../components/ui";
import { Setup } from "../components/Setup";

/**
 * Module 8. ISA 520 analytical procedures and ISA 240 journal entry testing.
 *
 * The prototype puts both on one screen, and it is right to: a ratio that has
 * moved is a reason to go looking, and the ranked entries are where you look.
 * Splitting them across two screens makes the reader carry the finding.
 *
 * Three choices in how this is presented.
 *
 * The ratios lead, because ISA 520 is performed first and scopes the rest.
 *
 * The Benford chart shows observed against expected as bars, not a line: the
 * question is "which digit is over-represented and by how many records", and
 * a reader takes that off bar heights and an excess count far faster than off
 * two lines crossing.
 *
 * No entry is ever labelled fraudulent. Entries are ranked for attention and
 * every one carries the reason it was ranked, because an auditor has to be
 * able to justify the sample they chose.
 */
export function JournalTests({
  engagementId,
  canRun,
  onInspect,
}: {
  engagementId: string;
  canRun: boolean;
  onInspect?: (entry: RiskEntry) => void;
}) {
  const [report, setReport] = useState<Report | null>(null);
  const [ratios, setRatios] = useState<Ratio[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .analytics(engagementId)
      .then(setRatios)
      .catch(() => setRatios([]));
  }, [engagementId]);

  async function run() {
    setBusy(true);
    setError("");
    try {
      setReport(await api.journalTests(engagementId));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
      setReport(null);
    } finally {
      setBusy(false);
    }
  }

  if (!report) {
    return (
      <Setup
        screen="journals"
        title="Analytical procedures and journal testing"
        blurb="Rule-based tests for the characteristics ISA 240 asks about, an isolation forest for what is unusual in this particular ledger, and a Benford first-digit test over the population."
        action={busy ? "Testing…" : "Run tests"}
        busyLabel={busy ? "Scoring the population" : ""}
        permitted={canRun}
        busy={busy}
        error={error}
        onRun={run}
      />
    );
  }

  return (
    <div className="flex h-full flex-col">
      <PaneHeader
        title="Analytical procedures — ISA 520"
        subtitle={`${report.population.toLocaleString()} entries scored`}
      >
        <Button small onClick={run} disabled={busy || !canRun} title="Score the population again">
          {busy ? "Testing…" : "Re-run"}
        </Button>
      </PaneHeader>

      {ratios.length > 0 && (
        <div className="grid shrink-0 gap-2 border-b border-ink-200 p-3 sm:grid-cols-2 xl:grid-cols-4">
          {ratios.slice(0, 4).map((ratio) => (
            <RatioCard key={ratio.name} ratio={ratio} />
          ))}
        </div>
      )}

      <div className="flex min-h-0 flex-1">
        <section className="flex min-w-0 flex-1 flex-col border-r border-ink-200 bg-surface">
          <PaneHeader
            title="Benford's law — first digit"
            subtitle={`${report.benford.sample_size.toLocaleString()} records`}
          />
          <div className="min-h-0 flex-1 overflow-auto p-3">
            <BenfordChart benford={report.benford} />
          </div>
        </section>

        <section className="flex min-w-0 flex-1 flex-col bg-surface">
          <PaneHeader
            title="Journal entry risk — ISA 240"
            subtitle={
              report.model_used
                ? `Isolation forest · ${report.flagged} flagged`
                : `${report.flagged} flagged`
            }
          />
          <div className="min-h-0 flex-1 overflow-auto">
            <FlagSummary counts={report.by_flag} />
            {report.entries.length === 0 ? (
              <p className="px-3 py-2 text-ink-500">Nothing was flagged.</p>
            ) : (
              report.entries.map((entry) => (
                <RiskRow key={entry.ref} entry={entry} onInspect={onInspect} />
              ))
            )}
          </div>
        </section>
      </div>
    </div>
  );
}

/**
 * One ISA 520 ratio.
 *
 * The movement is the point, so it is stated as a movement -- "1.62, against
 * 1.51 last year" -- rather than as two numbers the reader has to subtract.
 * The comparison is the service's, not the browser's: `is_flagged` decides the
 * colour, so the threshold lives with the standard rather than in a stylesheet.
 */
function RatioCard({ ratio }: { ratio: Ratio }) {
  const value = ratio.current === null ? "—" : `${ratio.current}${ratio.unit === "%" ? "%" : ""}`;
  return (
    <Stat
      label={ratio.name}
      value={value}
      tone={ratio.is_flagged ? "bad" : undefined}
      hint={ratio.basis}
      sub={
        ratio.prior === null ? (
          "no prior period"
        ) : (
          <span className={ratio.is_flagged ? "text-flagged-ink" : "text-validated-ink"}>
            against {ratio.prior} last year
            {ratio.is_flagged ? " · flagged" : ""}
          </span>
        )
      }
    />
  );
}

/**
 * One ranked entry.
 *
 * The score leads, and it is graded rather than merely printed: a reviewer
 * working down this list is deciding where to stop, and a column of black
 * numerals makes that a reading task instead of a glance.
 */
function RiskRow({
  entry,
  onInspect,
}: {
  entry: RiskEntry;
  onInspect?: (entry: RiskEntry) => void;
}) {
  // Graded on the rules, not on the score. `risk` is the rule count plus the
  // model's 0-1 anomaly score (see `anomaly.py`), so it is unbounded above and
  // a 0.75 threshold would paint everything red. Grading on the number of
  // rules that actually fired also matches how the backend ranks: explicable
  // risk first, the model only to order entries the rules score equally.
  const rules = entry.flags.length;
  const tone =
    rules >= 2
      ? "bg-flagged-wash text-flagged-ink"
      : rules === 1
        ? "bg-caution-wash text-caution-ink"
        : "bg-validated-wash text-validated-ink";

  return (
    <div className="flex items-start gap-2.5 border-b border-ink-200 px-3 py-2">
      <span
        className={`tabular shrink-0 rounded px-1.5 py-0.5 font-semibold ${tone}`}
        title={`${rules} rule${rules === 1 ? "" : "s"} triggered, plus ${entry.anomaly_score.toFixed(
          2,
        )} from the model`}
      >
        {entry.risk.toFixed(2)}
      </span>

      <div className="min-w-0 flex-1">
        <div className="truncate text-ink-900">
          {entry.ref} · {entry.narration || entry.account_code}
        </div>
        <div className="truncate text-ink-500" title={entry.explanation}>
          {when(entry.posted_at)} · {entry.user} · {entry.explanation}
        </div>
      </div>

      <span className="tabular shrink-0 text-ink-900">{money(entry.amount)}</span>

      {onInspect && (
        <Button small onClick={() => onInspect(entry)} title="Open this entry">
          Inspect
        </Button>
      )}
    </div>
  );
}

function FlagSummary({ counts }: { counts: Record<string, number> }) {
  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  if (entries.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-1.5 border-b border-ink-200 bg-ink-100 px-3 py-2">
      {entries.map(([flag, count]) => (
        <Badge key={flag} tone="neutral">
          {flag} · {count}
        </Badge>
      ))}
    </div>
  );
}

function BenfordChart({ benford }: { benford: Benford }) {
  if (!benford.is_usable) {
    return <p className="text-ink-500">{benford.note}</p>;
  }

  // `|| 1` guards two real cases: a spread of an empty array is -Infinity, and
  // a population whose proportions are all nil divides by zero. Either one puts
  // `NaN%` into a style attribute, which the browser drops silently.
  const peak =
    Math.max(
      ...benford.digits.map((row) => Math.max(row.observed_proportion, row.expected_proportion)),
    ) || 1;

  return (
    <>
      <div className="flex items-baseline gap-3">
        <Badge tone={benford.is_conforming ? "good" : "bad"}>{benford.conformity}</Badge>
        <span className="tabular ml-auto text-xs text-ink-500">
          MAD {benford.mad.toFixed(4)} · χ² {benford.chi_square.toFixed(1)} (critical{" "}
          {benford.chi_square_critical})
        </span>
      </div>

      {/* Every bar is positioned absolutely inside its own track rather than
          being a flex child with a percentage height.

          The obvious construction -- `items-end` on the row, `h-full` on the
          track -- cannot work: `items-end` stops the columns stretching, so the
          track's height is content-derived, so the bar's `height: n%` has no
          definite height to resolve against and computes to zero. Every bar
          silently vanished and left a chart of axis labels. The tests did not
          catch it because they assert the `title` on each bar, which is present
          whatever its height. */}
      <div className="mt-4 flex gap-2" style={{ height: 200 }}>
        {benford.digits.map((row) => {
          const observed = (row.observed_proportion / peak) * 100;
          const expected = (row.expected_proportion / peak) * 100;
          const over = row.observed_proportion > row.expected_proportion;
          return (
            <div key={row.digit} className="flex min-w-0 flex-1 flex-col items-center gap-1">
              <div className="relative w-full flex-1">
                <div
                  className={`absolute bottom-0 left-1/2 w-2/3 -translate-x-1/2 rounded-t transition-[height] duration-300 ease-[var(--ease-out-quick)] ${
                    over ? "bg-flagged" : "bg-verified"
                  }`}
                  style={{ height: `${observed}%` }}
                  title={`${row.observed} records start with ${row.digit}`}
                />
                {/* Expected is a dot on the bar, following the prototype. A
                    marker sitting *on* the shape it qualifies reads as "this
                    one should reach here"; a separate second bar reads as two
                    unrelated quantities to be compared. */}
                <div
                  className="absolute left-1/2 h-1.5 w-1.5 -translate-x-1/2 translate-y-1/2 rounded-full bg-ink-900"
                  style={{ bottom: `${expected}%` }}
                  title={`${row.expected.toFixed(0)} expected`}
                />
              </div>
              <div className="tabular font-medium">{row.digit}</div>
              <div
                className={`tabular text-xs ${row.excess > 0 ? "text-flagged-ink" : "text-ink-500"}`}
                title="Records above or below the expected count"
              >
                {row.excess > 0 ? `+${row.excess}` : row.excess}
              </div>
            </div>
          );
        })}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-ink-600">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-sm bg-verified" />
          Observed
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-1.5 w-1.5 rounded-full bg-ink-900" />
          Benford expected
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-sm bg-flagged" />
          Over-represented
        </span>
      </div>

      <p className="mt-3 text-ink-500">
        Bars are the observed share of each leading digit; the dot is what Benford's Law
        predicts. The figure underneath is how many records above or below expectation
        that digit carries, which is what a sample is scoped from.
      </p>
      {benford.note && <p className="mt-2 text-ink-600">{benford.note}</p>}
    </>
  );
}
