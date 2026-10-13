import { useCallback, useEffect, useState } from "react";

import { BottomDock } from "../components/BottomDock";
import { Guide, guideSeen } from "../components/Guide";
import {
  CommandConsole,
  useCommandKey,
  useThemeActions,
  workspaceActions,
} from "../components/Command";
import { DocumentPane } from "../components/DocumentPane";
import { GridPane } from "../components/GridPane";
import { InspectorPane } from "../components/InspectorPane";
import { Resizer } from "../components/Resizer";
import { TopBar } from "../components/TopBar";
import { Problem } from "../components/ui";
import { ApiError, api } from "../lib/api";
import { atLeast } from "../lib/session";
import type {
  AccountRow,
  Engagement,
  IngestReport,
  Pack,
  Suspect,
  TrialBalance,
} from "../lib/types";
import { BankRecon } from "./BankRecon";
import { JournalTests } from "./JournalTests";
import { TaxReview } from "./TaxReview";
import { Team } from "./Team";
import { ThreeWay } from "./ThreeWay";
import { WorkingFiles } from "./WorkingFiles";

/**
 * How wide the two outer panes are, as percentages of the workspace.
 *
 * Persisted, because a reviewer who widens the document pane to read a scan
 * wants it that way tomorrow as well. Read and written through try/catch for
 * the same reason the theme is: Chromium throws on *access* to localStorage
 * when storage is blocked, and an administrator may well have blocked it in
 * this window's partition. A failure here should cost the preference, not the
 * screen.
 */
const LAYOUT_KEY = "ledgeriq.workspace.panes";
const DEFAULT_PANES = { left: 34, right: 24 };

/* Floors, in percent. The middle pane is what is left, so it needs one too or
   dragging the two edges together would erase the grid entirely. */
const MIN_LEFT = 20;
const MIN_RIGHT = 18;
const MIN_MIDDLE = 26;

function readPanes(): { left: number; right: number } {
  try {
    const stored = window.localStorage.getItem(LAYOUT_KEY);
    if (stored) {
      const parsed = JSON.parse(stored);
      if (
        typeof parsed?.left === "number" &&
        typeof parsed?.right === "number" &&
        parsed.left >= MIN_LEFT &&
        parsed.right >= MIN_RIGHT &&
        parsed.left + parsed.right <= 100 - MIN_MIDDLE
      ) {
        return { left: parsed.left, right: parsed.right };
      }
    }
  } catch {
    // Storage unavailable, or something else wrote nonsense under this key.
  }
  return DEFAULT_PANES;
}

export type Screen =
  | "compilation"
  | "working-files"
  | "bank"
  | "three-way"
  | "tax"
  | "journals"
  | "team";

/**
 * The engagement workspace.
 *
 * Statement compilation keeps the three-pane layout the specification
 * describes -- source on the left, figures in the middle, why on the right --
 * because that is a task where the three are looked at together. The review
 * modules do not: each is one report you read top to bottom, and squeezing one
 * into a 45% column would make it worse, not more consistent.
 */
export function Workspace({
  engagement,
  onClose,
  onSwitch,
  engagements,
  onChangePassword,
  initialScreen = "compilation",
  initialSelectedCode,
}: {
  engagement: Engagement;
  engagements: Engagement[];
  onClose: () => void;
  onSwitch: (engagement: Engagement) => void;
  onChangePassword?: () => void;
  /** Where to open. Used by the design harness to address a module directly. */
  initialScreen?: Screen;
  /** Which account to open selected. The harness uses it to photograph the
      link between the source sheet and the grid, which otherwise needs a
      click and so cannot be captured. */
  initialSelectedCode?: string;
}) {
  const [screen, setScreen] = useState<Screen>(initialScreen);
  const [current, setCurrent] = useState(engagement);
  const [panes, setPanes] = useState(readPanes);

  const rememberPanes = useCallback(() => {
    try {
      window.localStorage.setItem(LAYOUT_KEY, JSON.stringify(panes));
    } catch {
      // The choice still applies to this window; it just will not outlive it.
    }
  }, [panes]);

  const [trialBalance, setTrialBalance] = useState<TrialBalance | null>(null);
  const [pack, setPack] = useState<Pack | null>(null);
  const [report, setReport] = useState<IngestReport | null>(null);
  const [selected, setSelected] = useState<AccountRow | null>(null);

  // Resolved once the chart arrives, since the code is all the caller has.
  useEffect(() => {
    if (!initialSelectedCode || selected || !trialBalance) return;
    const match = trialBalance.accounts.find((row) => row.code === initialSelectedCode);
    if (match) setSelected(match);
  }, [initialSelectedCode, selected, trialBalance]);

  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  const role = current.your_role;
  const canPrepare = atLeast(role, "preparer") && !current.is_finalised;
  const canRun = atLeast(role, "preparer");

  const refresh = useCallback(async () => {
    const balance = await api.trialBalance(current.id);
    setTrialBalance(balance);

    // The pack only compiles once the chart is mapped; before that a failure
    // here is expected and not worth putting in front of the user.
    try {
      setPack(await api.pack(current.id));
    } catch {
      setPack(null);
    }
    setCurrent(await api.engagement(current.id));
  }, [current.id]);

  useEffect(() => {
    setSelected(null);
    setReport(null);
    void refresh().catch((cause) =>
      setError(cause instanceof ApiError ? cause.text : String(cause)),
    );
  }, [current.id, refresh]);

  const run = useCallback(
    async (label: string, work: () => Promise<void>) => {
      setBusy(label);
      setError("");
      try {
        await work();
      } catch (cause) {
        setError(cause instanceof ApiError ? cause.text : String(cause));
      } finally {
        setBusy("");
      }
    },
    [],
  );

  // The file itself is kept, not just the report it produced. Choosing a
  // different worksheet re-reads the same upload rather than asking the user
  // to find the file again -- they have already told us where it is.
  const [lastFile, setLastFile] = useState<File | null>(null);

  const upload = (file: File, sheet?: string) =>
    run("Reading document", async () => {
      setLastFile(file);
      setSelected(null);
      setReport(await api.upload(current.id, file, sheet));
      await refresh();
    });

  const pickSheet = (sheet: string) => {
    if (lastFile) void upload(lastFile, sheet);
  };

  const classify = () =>
    run("Mapping the chart of accounts", async () => {
      await api.classify(current.id);
      await refresh();
    });

  const correct = (code: string, value: string, reason: string) =>
    run("Applying correction", async () => {
      await api.correct(current.id, code, value, reason);
      await refresh();
    });

  const revert = (code: string) =>
    run("Reverting", async () => {
      await api.revertCorrection(current.id, code);
      await refresh();
    });

  const reclassify = (code: string, lineCode: string) =>
    run("Reassigning", async () => {
      await api.reclassify(current.id, code, lineCode);
      await refresh();
    });

  /**
   * Apply the correction a candidate proposes.
   *
   * The solver addresses cells by row position -- `tb:#3` -- and says why in
   * `verify/invariants.py`: account codes are not unique in a real chart, so a
   * sub-ledger export that repeats a control account on every branch would
   * make a code-keyed cell ambiguous. The correction endpoint, though, is
   * keyed by account code.
   *
   * Bridging the two by stripping the prefix and posting `#3` as a code is
   * what this did before, and the backend answered "no account '#3'" every
   * time: the button could not work at all. The code is resolved out of the
   * candidate's label instead, and -- honouring the very ambiguity the row
   * addressing exists to avoid -- the correction is refused rather than
   * guessed at when that code does not name exactly one account.
   */
  const acceptSuspect = (suspect: Suspect) => {
    const code = suspect.label.trim().split(/\s+/)[0] ?? "";
    const matches = (trialBalance?.accounts ?? []).filter((row) => row.code === code);

    if (matches.length !== 1) {
      setError(
        matches.length === 0
          ? `This candidate names ${code || "a row"}, which is not an account in the current` +
            " trial balance. Re-read the document and load it again."
          : `${code} appears ${matches.length} times in this chart, so accepting here could` +
            " correct the wrong row. Edit the figure on the row itself instead.",
      );
      return;
    }

    return correct(
      code,
      suspect.new_value,
      `accepted after re-reading the source: ${suspect.rationale}`,
    );
  };

  // The console is assembled on every render rather than memoised: it is a
  // list of at most twenty small objects, and the alternative is a dependency
  // array that has to be kept in step with every capability check above.
  const [console_, setConsole] = useState(false);
  useCommandKey(useCallback(() => setConsole(true), []));
  const themeActions = useThemeActions();

  // The guide shows itself once per installation and is on a button after
  // that. Read at mount rather than on every render: a person who dismisses it
  // should not have it reappear because something else re-rendered.
  const [guide, setGuide] = useState(() => !guideSeen());

  const finalise = () =>
    run("Finalising", async () => {
      setCurrent(await api.finalise(current.id));
      await refresh();
    });

  const reopen = (reason: string) =>
    run("Reopening", async () => {
      setCurrent(await api.reopen(current.id, reason));
      await refresh();
    });

  return (
    <div className="canvas flex h-full flex-col bg-ink-100">
      <Guide open={guide} onClose={() => setGuide(false)} onGo={setScreen} />

      <CommandConsole
        open={console_}
        onClose={() => setConsole(false)}
        actions={[
          ...workspaceActions({
            screen,
            onScreen: setScreen,
            engagements,
            current,
            onSwitch,
            onClose,
            onChangePassword,
          }),
          {
            id: "guide",
            label: "How LedgerIQ works",
            group: "This machine",
            keywords: "help guide tutorial getting started how to",
            run: () => setGuide(true),
          },
          ...themeActions,
        ]}
      />

      <TopBar
        engagement={current}
        engagements={engagements}
        trialBalance={trialBalance}
        screen={screen}
        onScreen={setScreen}
        onSwitch={onSwitch}
        onClose={onClose}
        onChangePassword={onChangePassword}
        onGuide={() => setGuide(true)}
      />

      {error && (
        <div className="border-b border-flagged/30 px-4 py-2">
          <Problem>{error}</Problem>
        </div>
      )}

      {/* Keyed on the screen, so switching module genuinely remounts the pane
          and its contents arrive rather than snapping into place. The animation
          is an entrance only -- nothing here is tied to scroll position, which
          is what the virtualised grid below cannot tolerate. */}
      <div key={screen} className="screen-swap min-h-0 flex-1 overflow-hidden">
        {screen === "compilation" ? (
          <div className="flex h-full">
            <div style={{ width: `${panes.left}%` }} className="min-w-0">
              <DocumentPane
                report={report}
                trialBalance={trialBalance}
                selected={selected}
                canUpload={canPrepare}
                onUpload={upload}
                onAccept={acceptSuspect}
                onSelect={setSelected}
                onPickSheet={lastFile ? pickSheet : undefined}
              />
            </div>

            <Resizer
              label="Width of the source document pane"
              value={panes.left}
              min={MIN_LEFT}
              max={100 - MIN_MIDDLE - panes.right}
              onChange={(left) => setPanes((current) => ({ ...current, left }))}
              onCommit={rememberPanes}
            />

            <div className="min-w-0 flex-1">
              <GridPane
                trialBalance={trialBalance}
                pack={pack}
                selected={selected}
                canPrepare={canPrepare}
                onSelect={setSelected}
                onClassify={classify}
              />
            </div>

            {/* Dragging this handle right makes the inspector narrower, so the
                value it reports is inverted before it is stored. */}
            <Resizer
              label="Width of the inspector pane"
              value={100 - panes.right}
              min={MIN_LEFT + MIN_MIDDLE}
              max={100 - MIN_RIGHT}
              onChange={(edge) => setPanes((current) => ({ ...current, right: 100 - edge }))}
              onCommit={rememberPanes}
            />

            <div style={{ width: `${panes.right}%` }} className="min-w-0">
              <InspectorPane
                engagement={current}
                selected={selected}
                trialBalance={trialBalance}
                pack={pack}
                canPrepare={canPrepare}
                onCorrect={correct}
                onRevert={revert}
                onReclassify={reclassify}
                onSelect={setSelected}
              />
            </div>
          </div>
        ) : (
          <div className="pane h-full overflow-auto">
            {screen === "working-files" && (
              <WorkingFiles
                engagementId={current.id}
                canEdit={canPrepare}
                onOpenModule={setScreen}
              />
            )}
            {screen === "bank" && <BankRecon engagementId={current.id} canRun={canRun} />}
            {screen === "three-way" && <ThreeWay engagementId={current.id} canRun={canRun} />}
            {screen === "tax" && <TaxReview engagementId={current.id} canRun={canRun} />}
            {screen === "journals" && <JournalTests engagementId={current.id} canRun={canRun} />}
            {screen === "team" && <Team engagementId={current.id} yourRole={role} />}
          </div>
        )}
      </div>

      <BottomDock
        engagement={current}
        trialBalance={trialBalance}
        pack={pack}
        report={report}
        busy={busy}
        onFinalise={finalise}
        onReopen={reopen}
        onRepair={canPrepare ? acceptSuspect : undefined}
      />
    </div>
  );
}
