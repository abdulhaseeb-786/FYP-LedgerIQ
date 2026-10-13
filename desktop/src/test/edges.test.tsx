/**
 * The awkward inputs.
 *
 * Separate from views.test.tsx, which pins the behaviours the interface is
 * responsible for. This file is about what happens when the data is not what
 * the types promised, when there is far more of it than expected, or when the
 * browser withholds something the code assumed was there.
 */

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { CommandConsole, type Action } from "../components/Command";
import { Guide, guideSeen } from "../components/Guide";
import { Setup } from "../components/Setup";
import { SourceSheet } from "../components/SourceSheet";
import { Composition } from "../components/Composition";
import { GridPane } from "../components/GridPane";
import { DocumentPane } from "../components/DocumentPane";
import { WorkingFiles } from "../views/WorkingFiles";
import { InspectorPane } from "../components/InspectorPane";
import { useCounter } from "../lib/counter";
import { isNegative, money, percent, quantity, when } from "../lib/format";
import { readTheme, resolve } from "../lib/theme";
import type { AccountRow, TrialBalance } from "../lib/types";
import * as fixtures from "./fixtures";
import { stubApi } from "./stub";

// --- Presenting figures --------------------------------------------------------

describe("money", () => {
  it("prints accounting conventions", () => {
    expect(money("1234.5")).toBe("1,234.50");
    expect(money("-1234.5")).toBe("(1,234.50)");
    expect(money("0")).toBe("–");
    expect(money("0.00")).toBe("–");
    // Negative zero is still nil, not "(0.00)".
    expect(money("-0.00")).toBe("–");
  });

  it("says nothing rather than something wrong when there is no figure", () => {
    expect(money(null)).toBe("");
    expect(money(undefined)).toBe("");
    expect(money("")).toBe("");
  });

  it("passes an unreadable value through instead of rendering NaN", () => {
    // The backend can no longer produce these, but a figure column reading
    // "NaN" would be worse than one reading back exactly what arrived.
    expect(money("nan")).toBe("nan");
    expect(money("not a number")).toBe("not a number");
    expect(money("Infinity")).toBe("Infinity");
  });

  it("keeps every digit of a figure a real ledger could hold", () => {
    // Rupees, two decimal places. A hundred billion is comfortably inside
    // what a double represents exactly, and the grouping must not drift.
    expect(money("123456789012.34")).toBe("123,456,789,012.34");
    expect(money("-987654321.05")).toBe("(987,654,321.05)");
  });

  it("rounds half away from zero at the presentation boundary", () => {
    expect(money("0.005")).toBe("0.01");
    expect(money("0.004")).toBe("0.00");
  });
});

describe("the other formatters", () => {
  it("handles absent values without throwing", () => {
    expect(quantity(null)).toBe("");
    expect(quantity("")).toBe("");
    expect(quantity("abc")).toBe("abc");
    expect(when(null)).toBe("");
    expect(when("")).toBe("");
    expect(isNegative(null)).toBe(false);
    expect(isNegative(undefined)).toBe(false);
    expect(isNegative("-1")).toBe(true);
  });

  it("renders a percentage as a whole number", () => {
    expect(percent(0)).toBe("0%");
    expect(percent(1)).toBe("100%");
    expect(percent(0.256)).toBe("26%");
  });
});

// --- Hostile rows in the grid ---------------------------------------------------

function balanceOf(accounts: AccountRow[]): TrialBalance {
  return {
    ...fixtures.trialBalance,
    accounts,
    total_debits: "0.00",
    total_credits: "0.00",
  };
}

describe("the trial balance grid", () => {
  it("renders a row whose text is far longer than its column", () => {
    const long = "Provision for doubtful debts on long outstanding trade receivables ".repeat(6);
    render(
      <GridPane
        trialBalance={balanceOf([fixtures.account({ code: "9999", name: long })])}
        pack={null}
        selected={null}
        canPrepare
        onSelect={vi.fn()}
        onClassify={vi.fn()}
      />,
    );

    // Present in full for a screen reader and in the tooltip, clipped visually.
    // Queried trimmed because testing-library normalises whitespace before
    // matching, and the repeated phrase leaves a trailing space.
    const cell = screen.getByTitle(long.trim());
    expect(cell).toHaveTextContent(long.trim());
    expect(cell).toHaveClass("truncate");
  });

  it("does not invent a figure for a row that has none", () => {
    render(
      <GridPane
        trialBalance={balanceOf([
          fixtures.account({ code: "1", name: "Nil balance", balance: "0.00" }),
        ])}
        pack={null}
        selected={null}
        canPrepare
        onSelect={vi.fn()}
        onClassify={vi.fn()}
      />,
    );

    const row = screen.getByText("Nil balance").closest("tr")!;
    // Zero belongs in neither the debit nor the credit column.
    expect(within(row).queryByText("–")).not.toBeInTheDocument();
    expect(within(row).queryByText("0.00")).not.toBeInTheDocument();
  });

  it("marks an unmapped row without a reporting line", () => {
    render(
      <GridPane
        trialBalance={balanceOf([
          fixtures.account({ code: "7777", name: "Suspense", line_code: null, confidence: 0 }),
        ])}
        pack={null}
        selected={null}
        canPrepare
        onSelect={vi.fn()}
        onClassify={vi.fn()}
      />,
    );
    expect(screen.getByText("unmapped")).toBeInTheDocument();
  });

  it("says so plainly when there is nothing to show", () => {
    render(
      <GridPane
        trialBalance={balanceOf([])}
        pack={null}
        selected={null}
        canPrepare
        onSelect={vi.fn()}
        onClassify={vi.fn()}
      />,
    );
    expect(screen.getByText(/no trial balance yet/i)).toBeInTheDocument();
  });

  it("renders only the visible slice once it can measure itself", () => {
    // jsdom reports every box as zero, so the grid deliberately renders whole
    // under test. Lending it a viewport and a row height turns the windowing
    // on, which is the only way to assert it from here.
    //
    // What this pins is the hole that made the first version useless: the pane
    // is measured once before any rows exist, so it comes back with a real
    // height and a row height of zero. Treating that as "measured" sent the
    // arriving chart down the render-everything path, and the whole point was
    // lost -- 10,000 rows drawn once, freezing the main thread for 3.4s,
    // before the second measurement quietly corrected it.
    // `clientHeight` is defined on Element.prototype and `offsetHeight` on
    // HTMLElement.prototype, so a stub placed on HTMLElement shadows one and
    // replaces the other. Restoring has to know which it did: getting this
    // wrong leaks a fake viewport into every test that follows, and the next
    // one along fails somewhere unrelated.
    const stub = (name: string, value: number) => {
      const own = Object.getOwnPropertyDescriptor(HTMLElement.prototype, name);
      Object.defineProperty(HTMLElement.prototype, name, {
        configurable: true,
        get: () => value,
      });
      return () => {
        if (own) Object.defineProperty(HTMLElement.prototype, name, own);
        else Reflect.deleteProperty(HTMLElement.prototype, name);
      };
    };

    const restore = [stub("clientHeight", 600), stub("offsetHeight", 30)];

    try {
      const many = Array.from({ length: 5000 }, (_, index) =>
        fixtures.account({ code: String(200000 + index), name: `Row ${index}` }),
      );
      render(
        <GridPane
          trialBalance={balanceOf(many)}
          pack={null}
          selected={null}
          canPrepare
          onSelect={vi.fn()}
          onClassify={vi.fn()}
        />,
      );

      const drawn = document.querySelectorAll("tr[data-row]").length;
      // A 600px viewport at 30px a row is 20 rows, plus overscan either side.
      expect(drawn).toBeGreaterThan(10);
      expect(drawn).toBeLessThan(120);

      // The scrollbar must still measure the whole chart, or the position of a
      // row on screen stops meaning anything.
      const spacers = document.querySelectorAll("tbody tr[aria-hidden='true']");
      expect(spacers.length).toBeGreaterThan(0);
      const reserved = Array.from(spacers).reduce(
        (sum, row) => sum + Number.parseFloat((row.firstElementChild as HTMLElement).style.height),
        0,
      );
      expect(reserved).toBeCloseTo((5000 - drawn) * 30, 0);
    } finally {
      restore.forEach((undo) => undo());
      // Proven, not assumed: a leaked stub is invisible here and fails a later
      // test instead.
      expect(document.createElement("div").clientHeight).toBe(0);
      expect(document.createElement("div").offsetHeight).toBe(0);
    }
  });

  // --- Working the chart from the keyboard ------------------------------------
  //
  // The whole job of this screen is choosing a figure and seeing where it came
  // from. Until these existed that was reachable with a mouse and by no other
  // means, which on a chart of ten thousand rows is not a small omission.

  const viewport = (height: number, row: number) => {
    const stub = (name: string, value: number) => {
      const own = Object.getOwnPropertyDescriptor(HTMLElement.prototype, name);
      Object.defineProperty(HTMLElement.prototype, name, { configurable: true, get: () => value });
      return () => {
        if (own) Object.defineProperty(HTMLElement.prototype, name, own);
        else Reflect.deleteProperty(HTMLElement.prototype, name);
      };
    };
    return [stub("clientHeight", height), stub("offsetHeight", row)];
  };

  const chart = (count: number) =>
    Array.from({ length: count }, (_, index) =>
      fixtures.account({ code: String(400000 + index), name: `Row ${index}` }),
    );

  const cursorAt = () => {
    const el = document.activeElement as HTMLElement | null;
    return el?.dataset?.index === undefined ? -1 : Number(el.dataset.index);
  };

  it("can be reached and driven from the keyboard", async () => {
    const onSelect = vi.fn();
    render(
      <GridPane
        trialBalance={balanceOf(chart(6))}
        pack={null}
        selected={null}
        canPrepare
        onSelect={onSelect}
        onClassify={vi.fn()}
      />,
    );

    const grid = screen.getByRole("grid", { name: /trial balance/i });
    expect(grid).toHaveAttribute("aria-rowcount", "6");

    // Exactly one tab stop: a grid with one per row would put six stops
    // between this pane and the next control, and ten thousand on a real chart.
    expect(document.querySelectorAll('tr[data-row][tabindex="0"]')).toHaveLength(1);

    const rows = document.querySelectorAll<HTMLElement>("tr[data-row]");
    act(() => rows[0].focus());
    expect(cursorAt()).toBe(0);

    await userEvent.keyboard("{ArrowDown}");
    expect(cursorAt()).toBe(1);

    // Moving is not choosing: arrowing through a chart must not fire a lookup
    // for every row passed over.
    expect(onSelect).not.toHaveBeenCalled();

    await userEvent.keyboard("{Enter}");
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ name: "Row 1" }));

    await userEvent.keyboard("{ArrowUp}");
    expect(cursorAt()).toBe(0);

    await userEvent.keyboard("{End}");
    expect(cursorAt()).toBe(5);

    await userEvent.keyboard("{Home}");
    expect(cursorAt()).toBe(0);
  });

  it("marks the chosen row for a reader rather than by colour alone", () => {
    const accounts = chart(3);
    render(
      <GridPane
        trialBalance={balanceOf(accounts)}
        pack={null}
        selected={accounts[1]}
        canPrepare
        onSelect={vi.fn()}
        onClassify={vi.fn()}
      />,
    );

    const chosen = screen.getByText("Row 1").closest("tr")!;
    expect(chosen).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Row 0").closest("tr")).toHaveAttribute("aria-selected", "false");
  });

  it("clears the choice on Escape without losing the reader's place", async () => {
    const onSelect = vi.fn();
    const accounts = chart(4);
    render(
      <GridPane
        trialBalance={balanceOf(accounts)}
        pack={null}
        selected={accounts[2]}
        canPrepare
        onSelect={onSelect}
        onClassify={vi.fn()}
      />,
    );

    act(() => document.querySelectorAll<HTMLElement>("tr[data-row]")[2].focus());
    await userEvent.keyboard("{Escape}");

    expect(onSelect).toHaveBeenCalledWith(null);
    // The cursor stays put: clearing a selection is not a reason to be thrown
    // back to the top of a chart you have scrolled into.
    expect(cursorAt()).toBe(2);
  });

  it("carries the cursor into rows that are not drawn yet", async () => {
    // The case the windowing makes hard. Beyond the visible slice there is no
    // element to move to -- only a spacer standing in for thousands of rows --
    // so jumping to the end has to move the window first and then take focus.
    const restore = viewport(600, 30);
    try {
      render(
        <GridPane
          trialBalance={balanceOf(chart(5000))}
          pack={null}
          selected={null}
          canPrepare
          onSelect={vi.fn()}
          onClassify={vi.fn()}
        />,
      );

      // Windowed: the last row is emphatically not in the document.
      expect(document.querySelectorAll("tr[data-row]").length).toBeLessThan(120);
      expect(screen.queryByText("Row 4999")).not.toBeInTheDocument();

      act(() => document.querySelectorAll<HTMLElement>("tr[data-row]")[0].focus());
      await userEvent.keyboard("{End}");

      expect(screen.getByText("Row 4999")).toBeInTheDocument();
      expect(cursorAt()).toBe(4999);

      await userEvent.keyboard("{Home}");
      expect(screen.getByText("Row 0")).toBeInTheDocument();
      expect(cursorAt()).toBe(0);
    } finally {
      restore.forEach((undo) => undo());
      expect(document.createElement("div").clientHeight).toBe(0);
    }
  });

  it("renders a chart the size the benchmark claims without falling over", () => {
    // The project's own benchmark quotes a 10,000-row chart. Half of that is
    // enough to catch an accidental O(n^2) in the row renderer while keeping
    // the suite quick.
    const many = Array.from({ length: 5000 }, (_, index) =>
      fixtures.account({
        code: String(100000 + index),
        name: `Account ${index}`,
        balance: `${index}.00`,
      }),
    );

    const started = performance.now();
    render(
      <GridPane
        trialBalance={balanceOf(many)}
        pack={null}
        selected={null}
        canPrepare
        onSelect={vi.fn()}
        onClassify={vi.fn()}
      />,
    );
    const elapsed = performance.now() - started;

    expect(screen.getByText("Account 4999")).toBeInTheDocument();
    // Generous: jsdom is far slower than a browser, and this is a smoke test
    // for pathological cost, not a performance budget.
    expect(elapsed).toBeLessThan(15000);
  });
});

// --- The inspector --------------------------------------------------------------

describe("the inspector", () => {
  it("invites a selection rather than showing an empty pane", () => {
    render(
      <InspectorPane
        engagement={fixtures.engagement}
        selected={null}
        pack={null}
        canPrepare
        onCorrect={vi.fn()}
        onRevert={vi.fn()}
        onReclassify={vi.fn()}
        trialBalance={null}
        onSelect={vi.fn()}
      />,
    );
    expect(screen.getByText(/nothing selected/i)).toBeInTheDocument();
  });

  it("will not offer to apply a correction that is not a number", async () => {
    const onCorrect = vi.fn();
    stubApi({});
    render(
      <InspectorPane
        engagement={fixtures.engagement}
        selected={fixtures.account({ balance: "520000.00" })}
        pack={null}
        canPrepare
        onCorrect={onCorrect}
        onRevert={vi.fn()}
        onReclassify={vi.fn()}
        trialBalance={null}
        onSelect={vi.fn()}
      />,
    );

    const { default: userEvent } = await import("@testing-library/user-event");
    const figure = screen.getByLabelText(/figure/i);
    await userEvent.clear(figure);
    await userEvent.type(figure, "nan");
    await userEvent.type(screen.getByLabelText(/reason/i), "misread");

    expect(screen.getByText(/that is not a number/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /apply correction/i })).toBeDisabled();
    expect(onCorrect).not.toHaveBeenCalled();
  });

  it("will not submit a correction that changes nothing", async () => {
    stubApi({});
    render(
      <InspectorPane
        engagement={fixtures.engagement}
        selected={fixtures.account({ balance: "520000.00" })}
        pack={null}
        canPrepare
        onCorrect={vi.fn()}
        onRevert={vi.fn()}
        onReclassify={vi.fn()}
        trialBalance={null}
        onSelect={vi.fn()}
      />,
    );

    const { default: userEvent } = await import("@testing-library/user-event");
    await userEvent.type(screen.getByLabelText(/reason/i), "no change");
    expect(screen.getByRole("button", { name: /apply correction/i })).toBeDisabled();
  });
});

// --- The theme ------------------------------------------------------------------

describe("theme preference", () => {
  it("falls back to following the system when storage is unavailable", () => {
    // Chromium throws on *access*, not on write, when storage is blocked --
    // which is a real state for a locked-down Electron partition.
    const original = Object.getOwnPropertyDescriptor(window, "localStorage");
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      get() {
        throw new DOMException("Access is denied", "SecurityError");
      },
    });

    try {
      expect(readTheme()).toBe("system");
    } finally {
      if (original) Object.defineProperty(window, "localStorage", original);
    }
  });

  it("treats a corrupted stored value as no preference", () => {
    window.localStorage.setItem("ledgeriq.theme", "chartreuse");
    expect(readTheme()).toBe("system");
    window.localStorage.removeItem("ledgeriq.theme");
  });

  it("resolves without matchMedia, which jsdom does not implement", () => {
    // Guarding this is why importing the module in a test does not throw.
    expect(typeof window.matchMedia).not.toBe("function");
    expect(resolve("dark")).toBe(true);
    expect(resolve("light")).toBe(false);
    expect(resolve("system")).toBe(false);
  });
});

// --- Figures that move ---------------------------------------------------------

/**
 * The counter animates money. Anything it gets wrong, it gets wrong about a
 * figure a partner is about to sign, so the properties worth pinning are the
 * ones about *not* inventing one.
 */
describe("the kinetic counter", () => {
  function Rolled({ value }: { value: string }) {
    return <span data-testid="figure">{useCounter(value)}</span>;
  }

  it("lands exactly on the figure it was given", async () => {
    const { rerender } = render(<Rolled value="0.00" />);
    rerender(<Rolled value="1,810,000.00" />);

    // Mid-flight it may show anything between the two; when it stops it must
    // show the target string and not a rounding of it.
    await vi.waitFor(
      () => expect(screen.getByTestId("figure")).toHaveTextContent("1,810,000.00"),
      { timeout: 3000 },
    );
  });

  it("shows a value it cannot parse immediately rather than animating toward one", () => {
    render(<Rolled value="—" />);
    expect(screen.getByTestId("figure")).toHaveTextContent("—");
  });

  it("shows the real figure even if no frame is ever drawn", async () => {
    // What a minimised or occluded window does: timers keep running, frame
    // callbacks do not. Without a deadline the counter would sit on its first
    // interpolated frame -- zero -- and report a chart of 1,810,000 as nothing.
    const frames = vi
      .spyOn(window, "requestAnimationFrame")
      .mockImplementation(() => 0 as unknown as number);

    try {
      const { rerender } = render(<Rolled value="0.00" />);
      rerender(<Rolled value="1,810,000.00" />);
      await vi.waitFor(
        () => expect(screen.getByTestId("figure")).toHaveTextContent("1,810,000.00"),
        { timeout: 3000 },
      );
    } finally {
      frames.mockRestore();
    }
  });

  it("keeps the brackets that carry the sign", async () => {
    const { rerender } = render(<Rolled value="(100.00)" />);
    rerender(<Rolled value="(4,500.00)" />);
    await vi.waitFor(
      () => expect(screen.getByTestId("figure")).toHaveTextContent("(4,500.00)"),
      { timeout: 3000 },
    );
  });
});

// --- What the chart is made of --------------------------------------------------

describe("the composition visualiser", () => {
  const chart: AccountRow[] = [
    fixtures.account({ code: "1100", name: "Cash", balance: "300000", element: "asset" }),
    fixtures.account({ code: "1200", name: "Debtors", balance: "100000", element: "asset" }),
    fixtures.account({ code: "3100", name: "Capital", balance: "-200000", element: "equity" }),
    fixtures.account({ code: "4100", name: "Sales", balance: "-200000", element: "income" }),
    // A subtotal repeating figures already counted above it.
    fixtures.account({
      code: "1999",
      name: "Total assets",
      balance: "400000",
      element: "asset",
      is_subtotal: true,
    }),
    fixtures.account({ code: "9000", name: "Suspense", balance: "5000", element: null }),
  ];

  it("does not count subtotals twice", () => {
    render(<Composition accounts={chart} currency="PKR" onSelect={vi.fn()} />);
    // Assets are 400,000 of an 800,000 chart, so 50%. Counting the subtotal
    // too would make them 800,000 of 1,200,000 -- 66.7%. Equity and income
    // are 25% each, so the figure is unambiguous either way.
    expect(screen.getByText("50.0%")).toBeInTheDocument();
    expect(screen.queryByText("66.7%")).not.toBeInTheDocument();
  });

  it("says how much of the chart it is not showing", () => {
    render(<Composition accounts={chart} currency="PKR" onSelect={vi.fn()} />);
    expect(screen.getByText(/1 account is not mapped/)).toBeInTheDocument();
  });

  it("opens the largest account in a band", async () => {
    const onSelect = vi.fn();
    render(<Composition accounts={chart} currency="PKR" onSelect={onSelect} />);
    await userEvent.click(screen.getByRole("button", { name: /^Assets/ }));
    expect(onSelect.mock.calls[0][0].code).toBe("1100");
  });
});

// --- The command console --------------------------------------------------------

describe("the command console", () => {
  const actions: Action[] = [
    { id: "a", label: "Bank reconciliation", group: "Go to", run: vi.fn() },
    { id: "b", label: "Tax review", group: "Go to", keywords: "fbr", run: vi.fn() },
  ];

  it("finds a command by a word that is never displayed", async () => {
    render(<CommandConsole actions={actions} open onClose={vi.fn()} />);
    await userEvent.keyboard("fbr");
    expect(screen.getByRole("button", { name: /Tax review/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Bank/ })).not.toBeInTheDocument();
  });

  it("never fires a command the filter has removed", async () => {
    const onClose = vi.fn();
    render(<CommandConsole actions={actions} open onClose={onClose} />);

    // Walk the highlight to the second row, then type something only the first
    // matches. The highlight has to come back inside the list before Enter.
    await userEvent.keyboard("{ArrowDown}");
    await userEvent.keyboard("bank");
    await userEvent.keyboard("{Enter}");

    expect(actions[0].run).toHaveBeenCalled();
    expect(actions[1].run).not.toHaveBeenCalled();
  });

  it("closes on escape without running anything", async () => {
    const onClose = vi.fn();
    render(<CommandConsole actions={actions} open onClose={onClose} />);
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalled();
  });
});

// --- Ingest & scan ----------------------------------------------------------------

describe("ingest and scan", () => {
  const dataset = (kind: string, title: string, present: boolean) => ({
    kind,
    title,
    describes: `the ${title.toLowerCase()}`,
    filename: present ? `${kind}.xlsx` : "",
    rows: present ? 120 : 0,
    problems: [],
    mapping: "",
    uploaded_at: present ? "2025-07-02T09:14:00" : "",
    is_present: present,
  });

  it("accepts a file dropped on a slot", async () => {
    // The screen this replaced drew a dashed panel captioned "Add a working
    // file" and bound no drop handler at all: the first thing every user tries
    // silently did nothing.
    const upload = vi.fn(async () => ({
      kind: "cash_book",
      rows: 121,
      skipped: 0,
      mapping: "date -> Dt",
      unmapped: [],
      problems: [],
      is_usable: true,
    }));
    stubApi({
      "GET /engagements/e1/datasets": [
        dataset("bank_statement", "Bank statement", true),
        dataset("cash_book", "Cash book", false),
      ],
      "POST /engagements/e1/datasets": await upload(),
    });

    render(<WorkingFiles engagementId="e1" canEdit />);
    const slot = (await screen.findByText("Cash book")).closest("div[class*=rounded-lg]")!;

    const file = new File(["a,b"], "cash.csv", { type: "text/csv" });
    fireEvent.drop(slot, { dataTransfer: { files: [file] } });

    // Re-queried on each attempt rather than holding the first node found:
    // the upload is followed by a reload, so the node that satisfies the query
    // at one moment can be replaced by an equivalent one a tick later.
    await waitFor(() => expect(screen.getByText(/rows read/i)).toBeInTheDocument());
  });

  it("says what each check is for, not just which file it wants", async () => {
    stubApi({
      "GET /engagements/e1/datasets": [dataset("general_ledger", "General ledger", true)],
    });
    render(<WorkingFiles engagementId="e1" canEdit />);
    expect(
      await screen.findByText(/round numbers, weekend postings/i),
    ).toBeInTheDocument();
  });

  it("draws no card for a check whose documents the backend does not know", async () => {
    stubApi({
      "GET /engagements/e1/datasets": [dataset("general_ledger", "General ledger", true)],
    });
    render(<WorkingFiles engagementId="e1" canEdit />);
    expect(await screen.findByRole("region", { name: "Journal testing" })).toBeInTheDocument();
    // The other three modules have no datasets here, so promising them would
    // be promising something the service cannot do.
    expect(screen.queryByRole("region", { name: "Bank reconciliation" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Tax review" })).not.toBeInTheDocument();
  });
});

// --- The guide --------------------------------------------------------------------

describe("the guide", () => {
  it("does not offer itself every launch when storage is blocked", () => {
    const blocked = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("access denied");
    });
    try {
      // An administrator can block storage for the window's partition. Treating
      // that as "never seen" would reopen the guide over the workspace on every
      // single launch, forever.
      expect(guideSeen()).toBe(true);
    } finally {
      blocked.mockRestore();
    }
  });

  it("reaches any step directly", async () => {
    render(<Guide open onClose={vi.fn()} />);
    expect(screen.getByText("Read the trial balance")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Step 6:/ }));
    expect(screen.getByText("Finalise and export")).toBeInTheDocument();
  });

  it("separates what the person does from what the machine does", () => {
    render(<Guide open onClose={vi.fn()} />);
    expect(screen.getByText("What you do")).toBeInTheDocument();
    expect(screen.getByText("What it does")).toBeInTheDocument();
  });
});

// --- The pre-run screen -------------------------------------------------------

describe("a check that cannot run yet", () => {
  /**
   * A permission problem and a missing-document problem look identical to the
   * button -- both leave it disabled -- and they are completely different
   * problems for the person reading it. Collapsing them into one message sends
   * a reviewer hunting for a file that is not theirs to supply.
   */
  it("tells a reviewer it is their role, not a missing file", () => {
    render(<Setup screen="bank" action="Reconcile" permitted={false} busy={false} onRun={vi.fn()} />);
    expect(screen.getByText(/role cannot run this/i)).toBeInTheDocument();
    expect(screen.queryByText(/Ingest & scan\./)).not.toBeInTheDocument();
  });

  it("tells a preparer which document is missing", () => {
    render(
      <Setup screen="bank" action="Reconcile" permitted ready={false} busy={false} onRun={vi.fn()} />,
    );
    // The phrase also appears in the "What it needs" panel above, which is
    // correct -- the point is that the blocked message names them too.
    expect(screen.getByText(/Waiting on bank statement, cash book/i)).toBeInTheDocument();
    expect(screen.queryByText(/role cannot run/i)).not.toBeInTheDocument();
  });

  it("says what the check will give back before it is run", () => {
    render(<Setup screen="three-way" action="Run" permitted busy={false} onRun={vi.fn()} />);
    expect(screen.getByText("What it needs")).toBeInTheDocument();
    expect(screen.getByText("What you get")).toBeInTheDocument();
    expect(screen.getByText(/short-delivered, over-billed/)).toBeInTheDocument();
  });
});

// --- The source sheet ---------------------------------------------------------

describe("the source document and the grid are one document", () => {
  const chart = balanceOf([
    fixtures.account({ code: "1004", name: "Trade Receivables", balance: "77671960.00", confidence: 0.62 }),
    fixtures.account({ code: "2002", name: "Drawings", balance: "-61005626.68", confidence: 0.94 }),
  ]);

  it("puts a debit and a credit in their own columns", () => {
    render(<SourceSheet trialBalance={chart} selected={null} onSelect={vi.fn()} />);
    const debit = screen.getByText("Trade Receivables").closest("tr")!;
    const credit = screen.getByText("Drawings").closest("tr")!;

    // Third cell is the credit column. A credit balance is carried as a
    // negative internally; showing it as "(61,005,626.68)" in the debit column
    // would be the same mistake as reading a bank overdraft as a negative asset.
    expect(within(debit).getAllByRole("cell")[1]).toHaveTextContent("77,671,960.00");
    expect(within(credit).getAllByRole("cell")[2]).toHaveTextContent("61,005,626.68");
  });

  it("marks a row the extractor was unsure of", () => {
    render(<SourceSheet trialBalance={chart} selected={null} onSelect={vi.fn()} />);
    // 0.62 is below the threshold; 0.94 is not, so exactly one row is flagged.
    expect(screen.getByText("62% read")).toBeInTheDocument();
    expect(screen.queryByText("94% read")).not.toBeInTheDocument();
  });

  it("reports which row the grid has selected", () => {
    const chosen = chart.accounts[1];
    render(<SourceSheet trialBalance={chart} selected={chosen} onSelect={vi.fn()} />);
    expect(screen.getByText("Drawings").closest("tr")).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("Trade Receivables").closest("tr")).toHaveAttribute(
      "aria-selected",
      "false",
    );
  });

  it("selects into the grid when a row on the document is clicked", async () => {
    const onSelect = vi.fn();
    render(<SourceSheet trialBalance={chart} selected={null} onSelect={onSelect} />);
    await userEvent.click(screen.getByText("Trade Receivables"));
    expect(onSelect.mock.calls[0][0].code).toBe("1004");
  });
});

// --- The reclassify control ---------------------------------------------------

describe("the reporting line control", () => {
  /**
   * A `<select>` whose value matches no option displays the first one instead
   * of going blank. The option list is filtered to the lines the compiled pack
   * actually contains, so an account mapped outside that set was reported as
   * being on a line it is not on -- in the one panel a reviewer opens to check
   * exactly that.
   */
  it("shows the account's own line even when the pack has no rows on it", () => {
    render(
      <InspectorPane
        engagement={fixtures.engagement}
        selected={fixtures.account({ code: "2010", line_code: "BS.CL.TRADE_PAYABLES" })}
        trialBalance={null}
        pack={fixtures.pack}
        canPrepare
        onCorrect={vi.fn()}
        onRevert={vi.fn()}
        onReclassify={vi.fn()}
        onSelect={vi.fn()}
      />,
    );

    const control = screen.getByRole("combobox", { name: /reporting line/i }) as HTMLSelectElement;
    expect(control.value).toBe("BS.CL.TRADE_PAYABLES");

    // And it is labelled as absent from the pack rather than passed off as an
    // ordinary choice.
    const chosen = Array.from(control.options).find((o) => o.value === "BS.CL.TRADE_PAYABLES");
    expect(chosen?.textContent).toMatch(/not a line in this pack/i);
  });
});

// --- A workbook holding several trial balances --------------------------------

describe("choosing which trial balance is this engagement", () => {
  const report = {
    document_id: "d1",
    filename: "TB 2.xlsx",
    backend: "spreadsheet",
    pages: 1,
    rows: 27,
    columns: "name, debit, credit",
    parity_delta: "0.00",
    violations: [],
    escalations: [],
    skipped_rows: [],
    notes: [],
    ambiguous: false,
    suspects: [],
    candidates: [
      { sheet: "Sheet3", describes: "ABC (Private) Limited", rows: 28, debits: "82400000.00", credits: "82400000.00", balanced: true },
      { sheet: "Sheet2", describes: "Trial balance", rows: 14, debits: "2780966.00", credits: "2780966.00", balanced: true },
      { sheet: "Sheet1", describes: "Trial balance", rows: 13, debits: "11425000.00", credits: "11425000.00", balanced: true },
    ],
  };

  function pane(onPickSheet?: (sheet: string) => void) {
    render(
      <DocumentPane
        report={report}
        trialBalance={null}
        selected={null}
        canUpload
        onUpload={vi.fn()}
        onAccept={vi.fn()}
        onSelect={vi.fn()}
        onPickSheet={onPickSheet}
      />,
    );
  }

  it("offers every trial balance in the file, described well enough to tell apart", () => {
    pane(vi.fn());
    expect(screen.getByText(/holds 3 trial balances/i)).toBeInTheDocument();
    expect(screen.getByText("ABC (Private) Limited")).toBeInTheDocument();
    // The totals are what distinguish two sheets both called "Trial balance".
    expect(screen.getByText(/2,780,966/)).toBeInTheDocument();
    expect(screen.getByText(/11,425,000/)).toBeInTheDocument();
  });

  it("re-reads the file with the sheet that was chosen", async () => {
    const onPick = vi.fn();
    pane(onPick);
    await userEvent.click(screen.getByRole("button", { name: /ABC \(Private\) Limited/ }));
    expect(onPick).toHaveBeenCalledWith("Sheet3");
  });

  it("switches without ceremony when there is nothing to lose", async () => {
    const onPick = vi.fn();
    pane(onPick);
    await userEvent.click(screen.getByRole("button", { name: /ABC \(Private\) Limited/ }));
    // A fresh upload with no corrections on it: one click, no confirmation.
    expect(onPick).toHaveBeenCalledWith("Sheet3");
  });

  it("names what will be lost before discarding corrected work", async () => {
    const onPick = vi.fn();
    render(
      <DocumentPane
        report={report}
        trialBalance={balanceOf([
          fixtures.account({ code: "1", balance: "999.00", unadjusted_balance: "100.00" }),
          fixtures.account({ code: "2", classified_by: "manual" }),
          fixtures.account({ code: "3" }),
        ])}
        selected={null}
        canUpload
        onUpload={vi.fn()}
        onAccept={vi.fn()}
        onSelect={vi.fn()}
        onPickSheet={onPick}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /ABC \(Private\) Limited/ }));
    // The first click asks rather than acts.
    expect(onPick).not.toHaveBeenCalled();
    expect(screen.getByText(/1 correction/)).toBeInTheDocument();
    expect(screen.getByText(/1 reporting line you set by hand/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /read it anyway/i }));
    expect(onPick).toHaveBeenCalledWith("Sheet3");
  });

  it("lets the reader keep the sheet they are on", async () => {
    const onPick = vi.fn();
    render(
      <DocumentPane
        report={report}
        trialBalance={balanceOf([
          fixtures.account({ code: "1", balance: "999.00", unadjusted_balance: "100.00" }),
        ])}
        selected={null}
        canUpload
        onUpload={vi.fn()}
        onAccept={vi.fn()}
        onSelect={vi.fn()}
        onPickSheet={onPick}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /ABC \(Private\) Limited/ }));
    await userEvent.click(screen.getByRole("button", { name: /keep this one/i }));
    expect(onPick).not.toHaveBeenCalled();
  });

  it("says nothing when the file holds only one", () => {
    render(
      <DocumentPane
        report={{ ...report, candidates: [] }}
        trialBalance={null}
        selected={null}
        canUpload
        onUpload={vi.fn()}
        onAccept={vi.fn()}
        onSelect={vi.fn()}
        onPickSheet={vi.fn()}
      />,
    );
    expect(screen.queryByText(/trial balances/i)).not.toBeInTheDocument();
  });
});
