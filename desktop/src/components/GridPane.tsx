import { Fragment, memo, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Wand2 } from "lucide-react";

import { money } from "../lib/format";
import type { AccountRow, Note, Pack, Statement, StatementLine, TrialBalance } from "../lib/types";
import { Badge, Button, Empty, PaneTabs } from "./ui";

type Tab = "trial-balance" | "adjustments" | "notes" | string;

interface Props {
  trialBalance: TrialBalance | null;
  pack: Pack | null;
  selected: AccountRow | null;
  canPrepare: boolean;
  onSelect: (row: AccountRow | null) => void;
  onClassify: () => void;
}

/**
 * Pane 2. The working figures, and the statements they compile into.
 *
 * The tabs follow the order the work is done in rather than the order the
 * statements are bound in: nobody looks at a balance sheet before the trial
 * balance is mapped.
 */
export function GridPane({
  trialBalance,
  pack,
  selected,
  canPrepare,
  onSelect,
  onClassify,
}: Props) {
  const [tab, setTab] = useState<Tab>("trial-balance");

  // A callback ref rather than `useRef`. React attaches a host ref while
  // committing that element, which happens *after* the layout effects of the
  // components inside it have already run -- so a child measuring its
  // scrolling ancestor through `useRef` finds `null` on first mount and, if
  // nothing else changes, never looks again. Storing the node in state makes
  // its arrival a render the child can depend on.
  const [scroller, setScroller] = useState<HTMLDivElement | null>(null);

  const tabs: { value: Tab; label: string }[] = [
    { value: "trial-balance", label: "Working trial balance" },
    ...(pack ? pack.statements.map((s) => ({ value: s.key, label: shortTitle(s) })) : []),
    ...(pack && pack.entries.length ? [{ value: "adjustments" as Tab, label: "Adjustments" }] : []),
    ...(pack && pack.notes.length ? [{ value: "notes" as Tab, label: "Notes" }] : []),
  ];

  const unmapped = trialBalance?.unclassified ?? 0;

  return (
    <div className="pane flex h-full min-w-0 flex-col">
      {/* One bar, not two. The prototype gives this pane no title of its own:
          the tab that is selected *is* the title, and a "Working papers" header
          above a row reading "Working trial balance" says the same word twice
          and costs 33px of grid. */}
      <PaneTabs label="Working papers" value={tab} options={tabs} onChange={setTab}>
        {unmapped > 0 && <Badge tone="bad">{unmapped} unmapped</Badge>}
        <Button
          small
          onClick={onClassify}
          disabled={!canPrepare}
          icon={<Wand2 className="h-3 w-3" />}
          title={
            canPrepare
              ? "Match every account to a statutory reporting line"
              : "Your role cannot change this, or the file is finalised"
          }
        >
          Map chart of accounts
        </Button>
      </PaneTabs>

      {/* Scroll anchoring off, and it has to be. The browser tries to keep the
          content under the viewport still when something above it changes
          height -- helpful on a page where an image loads late, actively
          harmful here, because the spacer above the window changes height on
          every scroll *by design*. With it on, scrolling up left the grid
          showing the slice from the position before last: the browser undid
          the scroll the virtualiser had just responded to, so the two fought
          each other and only downward scrolling looked right. */}
      <div
        ref={setScroller}
        style={{ overflowAnchor: "none" }}
        className="min-h-0 flex-1 overflow-auto"
      >
        {tab === "trial-balance" && (
          <TrialBalanceGrid
            trialBalance={trialBalance}
            selected={selected}
            onSelect={onSelect}
            scroller={scroller}
          />
        )}
        {tab === "adjustments" && pack && <Adjustments pack={pack} />}
        {tab === "notes" && pack && <Notes notes={pack.notes} />}
        {pack?.statements.map(
          (statement) =>
            tab === statement.key && <Face key={statement.key} statement={statement} />,
        )}
      </div>
    </div>
  );
}

function shortTitle(statement: Statement): string {
  return statement.title
    .replace("Statement of ", "")
    .replace("Financial Position", "Balance sheet")
    .replace("Profit or Loss", "Profit and loss")
    .replace("Changes in Equity", "Equity");
}

/**
 * Above this many accounts the grid renders only what is on screen.
 *
 * Measured, not guessed. At the 10,000 accounts the service permits, rendering
 * every row put 80,000 nodes in the document: the grid took 8.7 seconds to
 * appear, scrolling to the bottom took 1.9, and *selecting a single row* took
 * 2.6 -- because changing the selection re-rendered all ten thousand. Selecting
 * a row is the whole job of this screen.
 *
 * Below the threshold the grid renders whole, which keeps the common case free
 * of the windowing machinery entirely.
 */
const WINDOW_ABOVE = 300;

/** Overscan. Enough rows above and below to survive a fast scroll. */
const SPARE = 14;

/**
 * The trial balance.
 *
 * `table-fixed` with explicit widths on every column but the account name.
 * Without it the browser sizes columns to their content, and one long reporting
 * line -- BS.CA.TRADE_DEBTS is not unusual -- squeezes the account column until
 * every name wraps onto three lines. A grid that reflows as the data changes
 * cannot be scanned, which is the only thing this grid is for.
 *
 * Fixed layout is also what makes windowing possible: every row is exactly as
 * tall as every other, so one measurement places all of them.
 */
function TrialBalanceGrid({
  trialBalance,
  selected,
  onSelect,
  scroller,
}: {
  trialBalance: TrialBalance | null;
  selected: AccountRow | null;
  onSelect: (row: AccountRow | null) => void;
  scroller: HTMLDivElement | null;
}) {
  const accounts = trialBalance?.accounts ?? [];
  const body = useRef<HTMLTableSectionElement>(null);

  /**
   * The row the keyboard is on.
   *
   * Deliberately separate from the selection. Moving through a chart to find a
   * figure is not the same act as choosing one, and collapsing the two would
   * fire a fetch into the inspector on every arrow press -- which at ten
   * thousand accounts is ten thousand round trips nobody asked for. Arrow to
   * look, Enter to choose.
   */
  const [activeIndex, setActiveIndex] = useState(-1);

  /**
   * Figures that moved since the last time this chart was looked at.
   *
   * Accepting a correction changes a figure somewhere in a chart that may be
   * thousands of rows long, and the row it changes is very often not the row
   * the reader is looking at. Marking it is the difference between a
   * correction that is applied and a correction that is seen to be applied.
   *
   * Colour only, and only for a moment. Moving a number somebody is in the
   * middle of reading is worse than not flagging it at all.
   */
  const [settled, setSettled] = useState<Set<string>>(() => new Set());
  const previous = useRef<Map<string, string> | null>(null);

  useEffect(() => {
    const next = new Map(accounts.map((account) => [account.code, account.balance]));
    const before = previous.current;
    previous.current = next;
    if (!before) return undefined;

    const moved = new Set<string>();
    next.forEach((balance, code) => {
      if (before.has(code) && before.get(code) !== balance) moved.add(code);
    });

    // A correction moves one figure and whatever rolls up from it. When half
    // the chart has changed this is a different chart -- another engagement
    // opened in the same pane -- and flagging every row of it says nothing.
    if (moved.size === 0 || moved.size > 5) return undefined;

    setSettled(moved);
    const timer = setTimeout(() => setSettled(new Set()), 1400);
    return () => clearTimeout(timer);
  }, [trialBalance, accounts]);

  const [metrics, setMetrics] = useState({
    top: 0,
    height: 0,
    rowHeight: 0,
    measured: false,
  });

  // The selection is read through a ref rather than closed over, so the toggle
  // handed to every row stays referentially stable and `Row`'s memo holds. If
  // it changed on each selection, memoising the row would buy nothing.
  const selectedCode = useRef<string | null>(null);
  selectedCode.current = selected?.code ?? null;

  const toggle = useCallback(
    (row: AccountRow) => onSelect(selectedCode.current === row.code ? null : row),
    [onSelect],
  );

  // A layout effect, not a passive one: it runs after render but *before* the
  // browser paints, so the provisional slice below is corrected to the real
  // window without anyone seeing the intermediate state.
  useLayoutEffect(() => {
    const node = scroller;
    if (!node) return undefined;

    // One row's height, read from whatever is currently rendered. Every row is
    // the same height because the table is fixed-layout and every cell
    // truncates rather than wrapping.
    const measure = () => {
      const first = body.current?.querySelector<HTMLElement>("tr[data-row]");
      setMetrics({
        top: node.scrollTop,
        height: node.clientHeight,
        rowHeight: first?.offsetHeight ?? 0,
        measured: true,
      });
    };

    // Scrolling updates the offset and nothing else, synchronously.
    //
    // Throttling this through `requestAnimationFrame` -- the obvious thing to
    // do, and what was here first -- left the grid rendering the slice for the
    // *previous* scroll position: the frame that would have caught up had not
    // run by the time the next jump arrived, so dragging the scrollbar showed
    // a band of blank table. Rendering fifty rows is far cheaper than a frame,
    // so there is nothing here worth deferring. It also avoids reading
    // `offsetHeight` on every scroll event, which is a forced layout.
    const onScroll = () => setMetrics((current) => ({ ...current, top: node.scrollTop }));

    measure();
    node.addEventListener("scroll", onScroll, { passive: true });

    const observer =
      typeof ResizeObserver === "function" ? new ResizeObserver(measure) : null;
    observer?.observe(node);

    return () => {
      node.removeEventListener("scroll", onScroll);
      observer?.disconnect();
    };
    // Re-measured when the row count changes: switching engagements replaces
    // the whole body, and a stale row height would window the wrong slice.
  }, [scroller, accounts.length]);

  /**
   * Put a row inside the scrolling window.
   *
   * Arithmetic rather than `scrollIntoView`, because the row being moved to
   * may not exist: outside the window there is no element to scroll to, only a
   * spacer standing in for it. Every row is the same height, so where it would
   * be is a multiplication.
   *
   * One row's height of slack at each end keeps the target clear of the sticky
   * header and footer, which overlay the first and last visible rows rather
   * than displacing them.
   */
  const ensureVisible = useCallback(
    (index: number) => {
      const node = scroller;
      const step = metrics.rowHeight;
      if (!node || !step) return;
      const top = index * step;
      const before = node.scrollTop;
      if (top - step < node.scrollTop) {
        node.scrollTop = Math.max(0, top - step);
      } else if (top + step * 2 > node.scrollTop + node.clientHeight) {
        node.scrollTop = top + step * 2 - node.clientHeight;
      }

      // Adopt the new offset here rather than waiting to be told about it.
      // The scroll listener would arrive at the same answer, but only once the
      // browser has dispatched the event -- and the row being moved to has to
      // exist in the document before focus can be put on it. Waiting costs a
      // frame in a browser and never resolves at all where scrolling an
      // element raises no event.
      if (node.scrollTop !== before) {
        const offset = node.scrollTop;
        setMetrics((current) => (current.top === offset ? current : { ...current, top: offset }));
      }
    },
    [scroller, metrics.rowHeight],
  );

  const moveTo = useCallback(
    (index: number) => {
      const clamped = Math.max(0, Math.min(accounts.length - 1, index));
      ensureVisible(clamped);
      setActiveIndex(clamped);
    },
    [accounts.length, ensureVisible],
  );

  const onKeyDown = useCallback(
    (event: React.KeyboardEvent<HTMLTableElement>) => {
      const step = metrics.rowHeight || 1;
      const page = Math.max(1, Math.floor((metrics.height || step * 10) / step) - 1);

      // Where the cursor is, asked of the DOM before the state.
      //
      // The event came from a row, so that row is where the user is -- which
      // is true even on the first keypress after clicking or tabbing in, when
      // the focus has landed but the state that mirrors it has not yet caught
      // up. Trusting the state alone swallows that first arrow press.
      const row = (event.target as HTMLElement)?.closest?.("tr[data-index]");
      const fromDom = row ? Number((row as HTMLElement).dataset.index) : -1;
      const from = activeIndex >= 0 ? activeIndex : fromDom;

      switch (event.key) {
        case "ArrowDown":
          moveTo(from < 0 ? 0 : from + 1);
          break;
        case "ArrowUp":
          moveTo(from < 0 ? 0 : from - 1);
          break;
        case "PageDown":
          moveTo(from + page);
          break;
        case "PageUp":
          moveTo(from - page);
          break;
        case "Home":
          moveTo(0);
          break;
        case "End":
          moveTo(accounts.length - 1);
          break;
        case "Enter":
        case " ":
          if (from >= 0 && accounts[from]) {
            onSelect(accounts[from]);
            setActiveIndex(from);
          }
          break;
        case "Escape":
          // Clears the choice without moving the cursor, so the reader keeps
          // their place in the chart.
          onSelect(null);
          break;
        default:
          return;
      }
      // Only reached when the key was one of the above: anything else has
      // already returned, so typing still reaches the browser's find.
      event.preventDefault();
    },
    [accounts, activeIndex, metrics.height, metrics.rowHeight, moveTo, onSelect],
  );

  // Follow the keyboard with the actual focus, once the row it names exists.
  // Scrolling changes the window, which re-renders, which is what brings the
  // row into the document -- so this runs again and finds it the second time.
  useLayoutEffect(() => {
    if (activeIndex < 0) return;
    const row = body.current?.querySelector<HTMLElement>(`tr[data-index="${activeIndex}"]`);
    if (row && document.activeElement !== row) row.focus({ preventScroll: true });
  });

  const large = accounts.length > WINDOW_ABOVE;

  // Three states, and the middle one is the one that matters.
  //
  //  - not yet measured: render a provisional slice, never the whole chart.
  //    Falling back to "render everything until measured" looks correct and is
  //    not: the first render then costs exactly what windowing was meant to
  //    avoid, and the measurement only tidies up afterwards. That single
  //    render was still five seconds at ten thousand accounts.
  //  - measured with a real height: window it properly.
  //  - measured with a height of zero: there is no layout engine at all, which
  //    is jsdom under test. Render whole, so a test may assert on any row.
  // A height of zero *after* measuring means there is no layout engine at all,
  // which is jsdom under test. Only then is rendering the whole chart right.
  const noLayout = metrics.measured && metrics.height === 0;
  const canWindow = metrics.measured && metrics.height > 0 && metrics.rowHeight > 0;

  // Anything else is provisional -- including the case that caused the last
  // three seconds of this load. The pane is measured once while the trial
  // balance is still null, so it comes back with a real viewport height but a
  // row height of zero, there being no rows yet to measure. Treating that as
  // "measured" sent the first render of the arriving chart down the render-all
  // path and drew all ten thousand rows before the second measurement could
  // correct it. Unknown row height is not a licence to render everything.
  const windowed = large && canWindow;
  const provisional = large && !noLayout && !canWindow;

  // Enough to fill any plausible viewport before the real height is known.
  const PROVISIONAL_ROWS = 60;

  let first = 0;
  let last = accounts.length;
  if (windowed) {
    first = Math.max(0, Math.floor(metrics.top / metrics.rowHeight) - SPARE);
    last = Math.min(
      accounts.length,
      Math.ceil((metrics.top + metrics.height) / metrics.rowHeight) + SPARE,
    );
  } else if (provisional) {
    last = Math.min(accounts.length, PROVISIONAL_ROWS);
  }

  const visible = first === 0 && last === accounts.length ? accounts : accounts.slice(first, last);
  const above = first * metrics.rowHeight;
  const below = windowed ? (accounts.length - last) * metrics.rowHeight : 0;

  if (!trialBalance || accounts.length === 0) {
    return <Empty title="No trial balance yet.">Load a document to begin.</Empty>;
  }

  // The first row is the way in from the Tab key when nothing is active yet:
  // a grid with no tab stop at all cannot be reached without a mouse.
  const tabStop = activeIndex < 0 ? first : activeIndex;

  return (
    <table
      role="grid"
      aria-label="Trial balance"
      aria-rowcount={accounts.length}
      onKeyDown={onKeyDown}
      // A floor under the fixed columns. `w-full` alone lets a narrow pane
      // compress them below their stated widths until the headings overlap --
      // visible the moment the panes became draggable. Past this width the
      // pane scrolls sideways instead, which is the correct answer: wide
      // content scrolls in its own container and the window never does.
      //
      // The floor is also what keeps the hierarchy honest. Account is the only
      // column that flexes, so it is the one that gives as the pane narrows --
      // and at 38rem it still has 124px against the reporting line's 112px.
      // The name a person reads must never end up narrower than the code a
      // machine reads, at any width the pane can be dragged to.
      className="w-full min-w-[32rem] table-fixed border-collapse"
    >
      {/* The two amount columns are sized for the widest figure a real ledger
          produces, not the widest in the sample: at 7.5rem a total in the
          billions ran straight into the column beside it and the pane grew a
          horizontal scrollbar. Everything else gives way to the figures --
          they are the reason for the grid. */}
      <colgroup>
        <col className="w-[3.25rem]" />
        <col />
        <col className="w-[6rem]" />
        <col className="w-[2.75rem]" />
        <col className="w-[7rem]" />
        <col className="w-[7rem]" />
      </colgroup>
      <thead className="sticky top-0 z-10 bg-surface text-ink-600 shadow-[0_1px_0_var(--ink-200)]">
        <tr>
          <Th>Code</Th>
          <Th>Account</Th>
          <Th>Reporting line</Th>
          <Th className="text-center">Conf.</Th>
          <Th className="text-right">Debit</Th>
          <Th className="pr-3 text-right">Credit</Th>
        </tr>
      </thead>
      {/* Spacer rows stand in for everything outside the window, so the
          scrollbar still measures the whole chart and the position of a row on
          screen is the position it would have if all of them were drawn. */}
      <tbody ref={body}>
        {above > 0 && (
          <tr aria-hidden="true">
            <td colSpan={6} style={{ height: above, padding: 0, border: 0 }} />
          </tr>
        )}
        {visible.map((row, offset) => {
          const index = first + offset;
          return (
            <Row
              key={row.code}
              row={row}
              index={index}
              active={selected?.code === row.code}
              tabStop={index === tabStop}
              settled={settled.has(row.code)}
              onToggle={toggle}
              onFocused={setActiveIndex}
            />
          );
        })}
        {below > 0 && (
          <tr aria-hidden="true">
            <td colSpan={6} style={{ height: below, padding: 0, border: 0 }} />
          </tr>
        )}
      </tbody>
      <tfoot className="sticky bottom-0 bg-surface font-semibold shadow-[0_-1px_0_var(--ink-300)]">
        <tr>
          <td colSpan={4} className="px-2 py-1.5">
            Total
          </td>
          <td className="tabular px-2 py-1.5 text-right">{money(trialBalance.total_debits)}</td>
          <td className="tabular px-2 py-1.5 pr-3 text-right">
            {money(trialBalance.total_credits)}
          </td>
        </tr>
      </tfoot>
    </table>
  );
}

/**
 * One line of the trial balance.
 *
 * Memoised, and the reason is worth stating: without it, changing the selection
 * re-rendered every row in the chart, which at ten thousand accounts cost 2.6
 * seconds per click. With it, exactly two rows re-render -- the one leaving the
 * selection and the one taking it. That is why `onToggle` is a stable callback
 * and the row does its own toggling, rather than being handed a fresh closure
 * per render, which would defeat the memo silently.
 */
const Row = memo(function Row({
  row,
  index,
  active,
  tabStop,
  settled,
  onToggle,
  onFocused,
}: {
  row: AccountRow;
  index: number;
  active: boolean;
  /** The grid's single tab stop. One per grid, so Tab enters and leaves it. */
  tabStop: boolean;
  /** This figure just changed. Flagged by colour, briefly, and never by moving. */
  settled: boolean;
  onToggle: (row: AccountRow) => void;
  onFocused: (index: number) => void;
}) {
  const amount = Number(row.balance);
  const unmapped = !row.line_code && !row.is_subtotal;
  const uncertain = row.confidence > 0 && row.confidence < 0.78;

  return (
    <tr
      data-row=""
      data-index={index}
      // A roving tab stop: exactly one row is tabbable, and the arrow keys move
      // which. Making every row tabbable would put ten thousand stops between
      // this grid and the next control on the screen.
      tabIndex={tabStop ? 0 : -1}
      aria-selected={active}
      aria-rowindex={index + 1}
      onClick={() => onToggle(row)}
      onFocus={() => onFocused(index)}
      className={`cursor-pointer border-b border-ink-200/60 transition-colors duration-75 outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-verified ${
        active ? "bg-verified-wash" : "hover:bg-ink-50"
      } ${settled ? "animate-settle" : ""} ${row.is_subtotal ? "font-medium text-ink-600" : ""}`}
    >
      {/* A selected row is marked on its leading edge as well as by its fill:
          a wash alone is invisible to anyone who cannot separate the two
          tones, and this grid is read for hours. */}
      <td
        className={`tabular truncate py-1.5 pr-2 pl-2 text-ink-500 ${
          active ? "border-l-2 border-verified pl-1.5" : ""
        }`}
      >
        {row.code}
      </td>
      <td className="truncate py-1.5 pr-2" title={row.name}>
        {row.name}
        {row.polarity_note && (
          <span
            className="ml-1.5 rounded bg-verified-wash px-1 text-xs text-verified-ink"
            title={row.polarity_note}
          >
            reclassified
          </span>
        )}
      </td>
      <td className="truncate py-1.5 pr-2" title={row.line_code ?? undefined}>
        {row.is_subtotal ? (
          <span className="text-ink-500">subtotal</span>
        ) : unmapped ? (
          <span className="rounded bg-flagged-wash px-1.5 py-0.5 text-xs font-medium text-flagged-ink">
            unmapped
          </span>
        ) : (
          <span className="tabular text-xs text-ink-500">{row.line_code}</span>
        )}
      </td>
      <td className="tabular py-1.5 text-center text-xs">
        {row.confidence > 0 && (
          <span
            className={uncertain ? "font-medium text-caution-ink" : "text-ink-500"}
            title={uncertain ? "Below the threshold; check this mapping" : undefined}
          >
            {row.confidence.toFixed(2)}
          </span>
        )}
      </td>
      <td className="tabular py-1.5 pr-2 text-right">{amount > 0 ? money(row.balance) : ""}</td>
      <td className="tabular py-1.5 pr-3 text-right">
        {amount < 0 ? money(String(-amount)) : ""}
      </td>
    </tr>
  );
});

/**
 * The face of a statement.
 *
 * Set in the serif, on a sheet with a margin, because this is the one thing on
 * screen that is a deliverable rather than a working paper -- and the change of
 * voice is how a reviewer knows which of the two they are looking at.
 */
function Face({ statement }: { statement: Statement }) {
  return (
    <div className="flex justify-center px-6 py-6">
      <article className="statement w-full max-w-2xl rounded-lg border border-ink-200 bg-raised px-10 py-8 shadow-[var(--shadow-raise)]">
        <header className="border-b border-ink-300 pb-3 text-center">
          <h3 className="text-lg font-semibold">{statement.title}</h3>
          <p className="mt-0.5 text-ink-500">{statement.subtitle}</p>
        </header>

        <table className="mt-5 w-full border-collapse">
          <tbody>
            {statement.sections.map((section, index) => (
              // A section renders several sibling rows, so the group needs an
              // explicit Fragment to hang the key on; the shorthand cannot
              // take one.
              <Fragment key={section.title || `section-${index}`}>
                {section.title && (
                  <tr>
                    <td colSpan={3} className="pt-5 pb-1 font-semibold">
                      {section.title}
                    </td>
                  </tr>
                )}
                {section.lines.map((line) => (
                  <FaceLine key={`${section.title}-${line.line_code}`} line={line} />
                ))}
                {section.title && (
                  <tr className="font-semibold">
                    <td className="py-1 pl-4">{section.total_caption}</td>
                    <td />
                    <td className="tabular border-t border-ink-400 py-1 text-right">
                      {money(section.total)}
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
            {statement.footer.map((line) => (
              <FaceLine key={`footer-${line.line_code}`} line={line} />
            ))}
          </tbody>
        </table>
      </article>
    </div>
  );
}

function FaceLine({ line }: { line: StatementLine }) {
  const border =
    line.emphasis === "total"
      ? "border-t border-b-4 border-double border-ink-800"
      : line.emphasis === "subtotal"
        ? "border-t border-ink-400"
        : "";

  return (
    <tr className={line.emphasis ? "font-semibold" : ""}>
      <td className="py-0.5" style={{ paddingLeft: `${line.indent * 1 + 0.5}rem` }}>
        {line.caption}
      </td>
      <td className="w-10 text-center text-xs text-ink-500">{line.note_number ?? ""}</td>
      <td className={`tabular w-40 py-0.5 text-right ${border}`}>{money(line.current)}</td>
    </tr>
  );
}

function Adjustments({ pack }: { pack: Pack }) {
  return (
    <div className="divide-y divide-ink-200">
      {pack.entries.map((entry) => (
        <article key={entry.ref} className="px-4 py-3.5">
          <header className="flex items-baseline gap-3">
            <span className="tabular rounded bg-ink-100 px-1.5 py-0.5 font-semibold text-ink-700">
              {entry.ref}
            </span>
            <span className="min-w-0 flex-1">{entry.narration}</span>
            <span className="tabular shrink-0 text-xs text-ink-500">{entry.date}</span>
          </header>

          <table className="mt-2 w-full max-w-2xl border-collapse">
            <tbody>
              {entry.lines.map((line, index) => (
                <tr key={`${entry.ref}-${index}`}>
                  <td className="tabular w-16 py-0.5 pl-4 text-ink-500">{line.account}</td>
                  <td className="py-0.5">{line.name}</td>
                  <td className="tabular w-32 py-0.5 text-right">
                    {line.side === "debit" ? money(line.amount) : ""}
                  </td>
                  <td className="tabular w-32 py-0.5 text-right">
                    {line.side === "credit" ? money(line.amount) : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {entry.workings && (
            <pre className="tabular mt-2 max-w-2xl overflow-x-auto rounded-md border border-ink-200 bg-ink-50 px-3 py-2 text-xs whitespace-pre-wrap text-ink-600">
              {entry.workings}
            </pre>
          )}
        </article>
      ))}
    </div>
  );
}

function Notes({ notes }: { notes: Note[] }) {
  return (
    <div className="mx-auto max-w-3xl divide-y divide-ink-200 px-6 py-4">
      {notes.map((note) => (
        <article key={note.number} className="py-4">
          <h3 className="font-semibold">
            <span className="tabular mr-2 text-ink-500">{note.number}.</span>
            {note.title}
          </h3>

          {note.narrative && <p className="mt-1 text-ink-600">{note.narrative}</p>}

          {note.rows.length > 0 && (
            <table className="mt-2 w-full max-w-2xl border-collapse">
              <tbody>
                {note.rows.map((row, index) => (
                  <tr key={index} className={row.emphasis ? "font-medium" : ""}>
                    <td className="py-0.5" style={{ paddingLeft: `${row.indent * 1 + 0.5}rem` }}>
                      {row.caption}
                    </td>
                    <td
                      className={`tabular w-40 py-0.5 text-right ${
                        row.emphasis === "total" ? "border-t border-ink-300" : ""
                      }`}
                    >
                      {money(row.current)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {note.matrix.length > 0 && (
            <div className="mt-2 overflow-x-auto rounded-md border border-ink-200">
              <table className="w-full border-collapse whitespace-nowrap">
                <thead>
                  <tr className="border-b border-ink-200 bg-ink-50 text-ink-600">
                    {note.matrix_headings.map((heading) => (
                      <th
                        key={heading}
                        className="px-2 py-1.5 text-right text-xs font-semibold first:text-left"
                      >
                        {heading}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {note.matrix.map((row, index) => (
                    <tr
                      key={index}
                      className={
                        index === note.matrix.length - 1
                          ? "border-t border-ink-300 font-medium"
                          : ""
                      }
                    >
                      {row.map((cell, column) => (
                        <td
                          key={column}
                          className={`px-2 py-1 text-right first:text-left ${column ? "tabular" : ""}`}
                        >
                          {column === 0 || column === row.length - 1 ? cell : money(cell)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </article>
      ))}
    </div>
  );
}

function Th({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <th
      className={`px-2 py-1.5 text-left text-xs font-medium whitespace-nowrap ${className}`}
    >
      {children}
    </th>
  );
}
