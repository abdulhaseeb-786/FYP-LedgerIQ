import { useState } from "react";
import { ChevronUp, Download, Lock } from "lucide-react";

import { ApiError, api } from "../lib/api";
import { useCounter } from "../lib/counter";
import { money } from "../lib/format";
import { atLeast } from "../lib/session";
import type { Engagement, IngestReport, Pack, Suspect, TrialBalance } from "../lib/types";
import { Button, Input, Problem, Spinner } from "./ui";

/**
 * The five gates a file passes through, in order.
 *
 * Each is derived from state that already exists rather than tracked
 * separately, so the gauge cannot drift out of step with the thing it
 * describes: a gate is lit because its condition holds right now, not because
 * something remembered lighting it earlier.
 */
const GATES = ["Ingest", "Parse", "Adjust", "Statements", "Export"] as const;

function gatesPassed(
  trialBalance: TrialBalance | null,
  pack: Pack | null,
  balanced: boolean,
): number {
  if (!trialBalance || trialBalance.accounts.length === 0) return 0;
  if (trialBalance.unclassified > 0) return 1;
  if (!balanced) return 2;
  if (!pack) return 3;
  return pack.is_issuable ? 5 : 4;
}

/**
 * The status bar, and the two irreversible actions.
 *
 * Finalising and reopening both live here rather than in a menu because both
 * are things a partner does once, deliberately, at the end -- and both should
 * be visible enough that nobody has to be told where they are.
 */
export function BottomDock({
  engagement,
  trialBalance,
  pack,
  report = null,
  busy,
  onFinalise,
  onReopen,
  onRepair,
}: {
  engagement: Engagement;
  trialBalance: TrialBalance | null;
  pack: Pack | null;
  /** Only the compilation screen has one; the dock is useful without it. */
  report?: IngestReport | null;
  busy: string;
  onFinalise: () => void;
  onReopen: (reason: string) => void;
  /**
   * Apply a proposed correction. Takes the whole candidate rather than a code
   * and a value: a suspect is addressed by row position, and resolving that to
   * an account -- refusing when it is ambiguous -- is the workspace's job. See
   * `acceptSuspect` in Workspace.tsx.
   */
  onRepair?: (suspect: Suspect) => void;
}) {
  const [reopening, setReopening] = useState(false);
  const [reason, setReason] = useState("");
  const [showing, setShowing] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [failed, setFailed] = useState("");

  /**
   * Save the workbook.
   *
   * Fetched rather than linked to, because a cross-origin `<a download>` is
   * ignored by the browser and bounced out to the system browser by the shell's
   * navigation guard -- see `download` in lib/api.ts. The blob is same-origin,
   * so `download` is honoured here and Electron offers its save dialog.
   */
  async function savePack() {
    setExporting(true);
    setFailed("");
    let url = "";
    try {
      const { blob, filename } = await api.exportPack(engagement.id);
      url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (cause) {
      setFailed(cause instanceof ApiError ? cause.text : String(cause));
    } finally {
      // Revoked on the next tick: revoking synchronously can beat the download
      // the click just started, and the file arrives empty.
      if (url) window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
      setExporting(false);
    }
  }

  const delta = trialBalance?.parity_delta ?? "0.00";
  const balanced = Number(delta) === 0;
  const issuable = pack?.is_issuable ?? false;
  const isPartner = atLeast(engagement.your_role, "partner");
  const exceptions = pack?.exceptions ?? [];

  // The balance sheet identity is a consequence of two things, and claiming it
  // holds while either is open would be a lie told in the one place on screen
  // a reviewer is entitled to trust without checking.
  const sheetBalanced = balanced && (trialBalance?.unclassified ?? 0) === 0;

  const passed = gatesPassed(trialBalance, pack, balanced);

  // The repair the solver is most confident in. Offered only while the file is
  // actually out of balance -- "auto-repair" on a file that balances would be
  // an invitation to break it.
  const repair = pickRepair(report, balanced);

  return (
    <footer className="shrink-0 border-t border-ink-200 bg-surface">
      {/* The exceptions themselves, not a count with the list in a tooltip. A
          reviewer clearing them needs to read them, and a `title` cannot be
          read on a touch screen, copied, or kept open while working. */}
      {showing && exceptions.length > 0 && (
        <ul className="animate-rise max-h-40 divide-y divide-ink-200 overflow-auto border-b border-ink-200 bg-flagged-wash">
          {exceptions.map((exception) => (
            <li key={exception} className="flex gap-2 px-4 py-1.5 text-ink-800">
              <span className="mt-1.5 inline-block h-1 w-1 shrink-0 rounded-full bg-flagged" />
              {exception}
            </li>
          ))}
        </ul>
      )}

      {failed && (
        <div className="border-b border-ink-200 px-3 py-2">
          <Problem>{failed}</Problem>
        </div>
      )}

      {reopening && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (!reason.trim()) return;
            onReopen(reason);
            setReopening(false);
            setReason("");
          }}
          className="animate-rise flex items-center gap-2 border-b border-ink-200 bg-caution-wash px-3 py-2"
        >
          <Lock className="h-3.5 w-3.5 shrink-0 text-caution-ink" />
          <span className="shrink-0 text-ink-700">Why is this signed file being reopened?</span>
          <Input
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            placeholder="the client sent a revised trial balance"
            autoFocus
            required
            className="!mt-0 min-w-0 flex-1"
          />
          <Button type="submit" primary disabled={!reason.trim()}>
            Reopen
          </Button>
          <Button
            onClick={() => {
              setReopening(false);
              setReason("");
            }}
          >
            Cancel
          </Button>
        </form>
      )}

      <div className="flex h-[52px] items-center gap-4 px-3.5">
        {/* The two identities the whole file rests on, written as identities.
            The prototype states them as equations rather than as a status word
            -- "Σ Debits – Σ Credits = Δ 90,000" says what was checked as well
            as what came out, and that is the difference between a reviewer
            trusting a badge and having to go and find what it measured. */}
        <Identity
          label="Σ Debits – Σ Credits ="
          value={balanced ? "0.00" : `Δ ${money(delta)}`}
          balanced={balanced}
          hint="Sum of every postable balance"
        />
        <span className="hidden lg:block">
          <Identity
            label="Assets – (Liabilities + Equity) ="
            value={sheetBalanced ? "0" : "≠ 0"}
            balanced={sheetBalanced}
            hint={
              balanced
                ? "Every account is classified, so the sheet identity follows"
                : "Cannot hold while the trial balance is out"
            }
          />
        </span>

        {pack && !issuable && (
          <button
            onClick={() => setShowing((value) => !value)}
            aria-expanded={showing}
            className="flex shrink-0 items-center gap-1 rounded px-1 text-flagged-ink hover:bg-flagged-wash"
          >
            {exceptions.length} exception{exceptions.length === 1 ? "" : "s"} to clear
            <ChevronUp
              className={`h-3 w-3 transition-transform duration-150 ${showing ? "" : "rotate-180"}`}
            />
          </button>
        )}

        {busy && <Spinner label={busy} />}

        <div className="ml-auto flex shrink-0 items-center gap-3">
          <Pipeline passed={passed} />

          {repair && onRepair && (
            <Button
              onClick={() => onRepair(repair)}
              disabled={Boolean(busy)}
              title={`${repair.label}: ${repair.old_value} → ${repair.new_value}. ${repair.rationale}`}
            >
              Auto-repair via local re-scan
            </Button>
          )}

          {isPartner &&
            (engagement.is_finalised
              ? // Hidden while the form is open: two buttons reading "Reopen"
                // at once is ambiguous to a user and to a screen reader.
                !reopening && <Button onClick={() => setReopening(true)}>Reopen</Button>
              : !reopening && (
                  <Button
                    disabled={!issuable || Boolean(busy)}
                    onClick={onFinalise}
                    title={
                      issuable
                        ? "Sign the file off. Figures are locked afterwards."
                        : "Clear the outstanding exceptions first"
                    }
                  >
                    Finalise
                  </Button>
                ))}

          <Button
            primary
            onClick={savePack}
            disabled={!pack || exporting}
            loading={exporting}
            icon={exporting ? undefined : <Download className="h-3.5 w-3.5" />}
            title={
              !pack
                ? "Nothing to export until the chart is mapped"
                : issuable
                  ? "A linked workbook: editing an unadjusted figure recalculates the pack"
                  : "Exports with the outstanding exceptions listed on the cover"
            }
          >
            {exporting ? "Building…" : "Export audit pack (.xlsx)"}
          </Button>
        </div>
      </div>
    </footer>
  );
}

/** One of the two arithmetic identities, stated and then answered. */
function Identity({
  label,
  value,
  balanced,
  hint,
}: {
  label: string;
  value: string;
  balanced: boolean;
  hint: string;
}) {
  const rolled = useCounter(value);

  return (
    <span className="flex shrink-0 items-center gap-2" title={hint}>
      <span className="whitespace-nowrap text-ink-700">{label}</span>
      <span
        // The figure rolls to its new value rather than being replaced, so a
        // reviewer who was looking elsewhere still sees that it moved. The
        // wash colour crossfades under it at the same time.
        className={`tabular rounded px-1.5 py-0.5 font-semibold transition-colors duration-300 ${
          balanced
            ? "bg-validated-wash text-validated-ink"
            : "bg-flagged-wash text-flagged-ink"
        }`}
      >
        {rolled}
      </span>
    </span>
  );
}

/**
 * Five segments and the names under them.
 *
 * The names are spelled out rather than left to the segments alone. A bare
 * progress bar tells a reviewer how far along they are but not what the next
 * thing to happen is, and the next thing is the useful half.
 */
function Pipeline({ passed }: { passed: number }) {
  const at = Math.min(passed + 1, GATES.length);
  return (
    <span
      className="hidden items-center gap-2 xl:flex"
      title={`${passed} of ${GATES.length} gates passed`}
    >
      <span className="whitespace-nowrap text-ink-500">
        {passed >= GATES.length ? "All gates passed" : `Gate ${at} pipeline`}
      </span>
      <span className="flex items-center gap-1" aria-hidden="true">
        {GATES.map((gate, index) => (
          <span
            key={gate}
            // The gate being worked breathes. Exactly one segment ever does,
            // and none once the file is through: an instrument where every
            // light blinks is reporting nothing.
            className={`h-1 w-5 rounded-full transition-colors duration-500 ease-[var(--ease-out-quick)] ${
              index < passed
                ? "bg-brand"
                : index === passed
                  ? "breathe bg-brand/45"
                  : "bg-ink-200"
            }`}
            style={{ transitionDelay: `${index * 70}ms` }}
          />
        ))}
      </span>
      <span className="whitespace-nowrap text-ink-500">
        {GATES.map((gate, index) => (
          <span key={gate} className={index < passed ? "text-ink-700" : undefined}>
            {index > 0 && <span className="text-ink-400"> · </span>}
            {gate}
          </span>
        ))}
      </span>
    </span>
  );
}

/** The highest-plausibility correction the solver has, if it is worth offering. */
function pickRepair(report: IngestReport | null, balanced: boolean): Suspect | null {
  if (balanced || !report || report.suspects.length === 0) return null;
  return report.suspects.reduce((best, suspect) =>
    suspect.plausibility > best.plausibility ? suspect : best,
  );
}
