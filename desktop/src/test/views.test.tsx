/**
 * Rendering tests.
 *
 * The build and the type checker prove the code compiles; they say nothing
 * about whether a screen throws on its first render. These do, and they pin
 * the handful of behaviours the interface is actually responsible for: showing
 * every candidate rather than one, disabling what the user's role forbids, and
 * never doing arithmetic on a figure.
 */

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { SessionContext } from "../lib/session";
import type { SessionState } from "../lib/session";
import { BankRecon } from "../views/BankRecon";
import { Engagements } from "../views/Engagements";
import { JournalTests } from "../views/JournalTests";
import { SignIn } from "../views/SignIn";
import { TaxReview } from "../views/TaxReview";
import { ThreeWay } from "../views/ThreeWay";
import { WorkingFiles } from "../views/WorkingFiles";
import { BottomDock } from "../components/BottomDock";
import { DocumentPane } from "../components/DocumentPane";
import { GridPane } from "../components/GridPane";
import * as fixtures from "./fixtures";
import { stubApi } from "./stub";

function session(overrides: Partial<SessionState> = {}): SessionState {
  return {
    user: fixtures.me,
    health: fixtures.health,
    signOut: vi.fn(),
    refreshHealth: vi.fn(),
    ...overrides,
  };
}

function withSession(node: React.ReactNode, state = session()) {
  return render(<SessionContext.Provider value={state}>{node}</SessionContext.Provider>);
}

// --- Signing in ---------------------------------------------------------------

describe("sign in", () => {
  it("renders and reports the licence state", () => {
    render(<SignIn health={fixtures.health} onSignedIn={vi.fn()} />);
    expect(screen.getByRole("heading", { name: /sign in/i })).toBeInTheDocument();
    expect(screen.getByText(/taxonomy 2025.1/)).toBeInTheDocument();
  });

  it("warns when the installation is not licensed", () => {
    render(
      <SignIn
        health={{ ...fixtures.health, licensed: false, licence_warning: "" }}
        onSignedIn={vi.fn()}
      />,
    );
    expect(screen.getByText(/not licensed/i)).toBeInTheDocument();
  });

  it("says so when the backend is unreachable", () => {
    render(<SignIn health={null} onSignedIn={vi.fn()} />);
    expect(screen.getByText(/backend is not responding/i)).toBeInTheDocument();
  });

  it("shows the reason a sign-in failed", async () => {
    stubApi({
      "POST /auth/sign-in": {
        status: 401,
        body: { code: "not_authenticated", message: "that email and password do not match" },
      },
    });
    render(<SignIn health={fixtures.health} onSignedIn={vi.fn()} />);

    await userEvent.type(screen.getByLabelText(/email/i), "a@firm.pk");
    await userEvent.type(screen.getByLabelText(/password/i), "wrong");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));

    expect(await screen.findByText(/do not match/i)).toBeInTheDocument();
  });

  it("demands a new password when one was issued", async () => {
    stubApi({
      "POST /auth/sign-in": {
        body: {
          token: "t",
          expires_at: "2025-01-01T00:00:00",
          must_change_password: true,
          user: fixtures.me,
        },
      },
    });
    const onSignedIn = vi.fn();
    render(<SignIn health={fixtures.health} onSignedIn={onSignedIn} />);

    await userEvent.type(screen.getByLabelText(/email/i), "a@firm.pk");
    await userEvent.type(screen.getByLabelText(/^password$/i), "one-time");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));

    expect(await screen.findByText(/choose a password/i)).toBeInTheDocument();
    expect(onSignedIn).not.toHaveBeenCalled();
  });
});

// --- The engagement list ------------------------------------------------------

describe("engagements", () => {
  it("lists what you are on", async () => {
    stubApi({ "/engagements": [fixtures.engagement] });
    withSession(
      <Engagements onOpen={vi.fn()} onAdmin={vi.fn()} onChangePassword={vi.fn()} />,
    );

    expect(await screen.findByText(/Alpha Corporation/)).toBeInTheDocument();
    expect(screen.getByText("partner")).toBeInTheDocument();
  });

  it("says plainly when you are on none", async () => {
    stubApi({ "/engagements": [] });
    withSession(<Engagements onOpen={vi.fn()} onAdmin={vi.fn()} onChangePassword={vi.fn()} />);
    expect(await screen.findByText(/not on any engagements/i)).toBeInTheDocument();
  });

  it("only offers user administration to an administrator", async () => {
    stubApi({ "/engagements": [] });
    withSession(<Engagements onOpen={vi.fn()} onAdmin={vi.fn()} onChangePassword={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /^users$/i })).not.toBeInTheDocument();

    stubApi({ "/engagements": [] });
    withSession(
      <Engagements onOpen={vi.fn()} onAdmin={vi.fn()} onChangePassword={vi.fn()} />,
      session({ user: { ...fixtures.me, org_role: "admin" } }),
    );
    expect(await screen.findAllByRole("button", { name: /^users$/i })).not.toHaveLength(0);
  });
});

// --- The compilation panes ----------------------------------------------------

describe("document pane", () => {
  it("shows every candidate when the localiser is ambiguous", () => {
    render(
      <DocumentPane
        canUpload
        onUpload={vi.fn()}
        onAccept={vi.fn()}
        trialBalance={null}
        onSelect={vi.fn()}
        selected={null}
        report={{
          document_id: "d1",
          filename: "tb.csv",
          backend: "spreadsheet",
          pages: 1,
          rows: 12,
          columns: "code=col0",
          parity_delta: "30000.00",
          violations: ["debit_credit_parity: out by 30000.00"],
          escalations: ["4 figures could each explain the imbalance"],
          skipped_rows: [],
          notes: [],
          candidates: [],
          ambiguous: true,
          suspects: [
            {
              cell_key: "tb:1400",
              label: "Furniture",
              old_value: "180000.00",
              new_value: "150000.00",
              rationale: "single digit 8 -> 5",
              plausibility: 0.95,
              source: null,
            },
            {
              cell_key: "tb:1050",
              label: "Debtors",
              old_value: "342000.00",
              new_value: "312000.00",
              rationale: "single digit 4 -> 1",
              plausibility: 0.8,
              source: null,
            },
          ],
        }}
      />,
    );

    // Both are offered. Showing only the best would be the exact failure the
    // engine is designed to avoid.
    expect(screen.getByText("Furniture")).toBeInTheDocument();
    expect(screen.getByText("Debtors")).toBeInTheDocument();
    expect(screen.getByText(/Re-read them against the scan/i)).toBeInTheDocument();
  });

  it("disables uploading when the role forbids it", () => {
    render(
      <DocumentPane
        canUpload={false}
        onUpload={vi.fn()}
        onAccept={vi.fn()}
        trialBalance={null}
        onSelect={vi.fn()}
        selected={null}
        report={null}
      />,
    );
    expect(screen.getByRole("button", { name: /open file/i })).toBeDisabled();
  });
});

describe("grid pane", () => {
  it("renders a trial balance with debits and credits in separate columns", () => {
    render(
      <GridPane
        trialBalance={fixtures.trialBalance}
        pack={null}
        selected={null}
        canPrepare
        onSelect={vi.fn()}
        onClassify={vi.fn()}
      />,
    );

    const row = screen.getByText("Cash At Bank").closest("tr")!;
    expect(within(row).getByText("520,000.00")).toBeInTheDocument();

    const creditor = screen.getByText("Sundry Creditors").closest("tr")!;
    // A credit balance appears in the credit column, unbracketed.
    expect(within(creditor).getByText("1,810,000.00")).toBeInTheDocument();
  });

  it("selects a row when it is clicked", async () => {
    const onSelect = vi.fn();
    render(
      <GridPane
        trialBalance={fixtures.trialBalance}
        pack={null}
        selected={null}
        canPrepare
        onSelect={onSelect}
        onClassify={vi.fn()}
      />,
    );

    await userEvent.click(screen.getByText("Cash At Bank"));
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ code: "1010" }));
  });

  it("shows the compiled statements as tabs once a pack exists", async () => {
    render(
      <GridPane
        trialBalance={fixtures.trialBalance}
        pack={fixtures.pack}
        selected={null}
        canPrepare
        onSelect={vi.fn()}
        onClassify={vi.fn()}
      />,
    );

    await userEvent.click(screen.getByRole("tab", { name: /balance sheet/i }));
    expect(screen.getByText("Statement of Financial Position")).toBeInTheDocument();
    expect(screen.getByText("Cash and bank balances")).toBeInTheDocument();
  });
});

describe("bottom dock", () => {
  it("offers finalise to a partner and locks it behind a clean pack", () => {
    const { rerender } = render(
      <BottomDock
        engagement={fixtures.engagement}
        trialBalance={fixtures.trialBalance}
        pack={fixtures.pack}
        busy=""
        onFinalise={vi.fn()}
        onReopen={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: /finalise/i })).toBeEnabled();

    rerender(
      <BottomDock
        engagement={fixtures.engagement}
        trialBalance={fixtures.trialBalance}
        pack={{ ...fixtures.pack, is_issuable: false, exceptions: ["a note disagrees"] }}
        busy=""
        onFinalise={vi.fn()}
        onReopen={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: /finalise/i })).toBeDisabled();
    expect(screen.getByText(/1 exception to clear/i)).toBeInTheDocument();
  });

  it("hides finalise from anyone below partner", () => {
    render(
      <BottomDock
        engagement={{ ...fixtures.engagement, your_role: "preparer" }}
        trialBalance={fixtures.trialBalance}
        pack={fixtures.pack}
        busy=""
        onFinalise={vi.fn()}
        onReopen={vi.fn()}
      />,
    );
    expect(screen.queryByRole("button", { name: /finalise/i })).not.toBeInTheDocument();
  });

  it("requires a reason before reopening a signed file", async () => {
    const onReopen = vi.fn();
    render(
      <BottomDock
        engagement={{ ...fixtures.engagement, is_finalised: true }}
        trialBalance={fixtures.trialBalance}
        pack={fixtures.pack}
        busy=""
        onFinalise={vi.fn()}
        onReopen={onReopen}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /reopen/i }));
    const confirm = screen.getAllByRole("button", { name: /reopen/i }).at(-1)!;
    expect(confirm).toBeDisabled();

    await userEvent.type(screen.getByPlaceholderText(/revised trial balance/i), "client resent it");
    await userEvent.click(screen.getAllByRole("button", { name: /reopen/i }).at(-1)!);
    expect(onReopen).toHaveBeenCalledWith("client resent it");
  });
});

// --- The review modules --------------------------------------------------------

describe("bank reconciliation", () => {
  it("renders the statement in the order it is filed", async () => {
    stubApi({ "POST /engagements/e1/reconcile/bank": fixtures.bankReconciliation });
    render(<BankRecon engagementId="e1" canRun />);

    await userEvent.type(screen.getByLabelText(/balance per bank statement/i), "301550");
    await userEvent.type(screen.getByLabelText(/balance per cash book/i), "145000");
    await userEvent.click(screen.getByRole("button", { name: /reconcile/i }));

    expect(
      await screen.findByRole("heading", { name: /Reconciliation statement/ }),
    ).toBeInTheDocument();
    expect(screen.getByText("Adjusted bank balance")).toBeInTheDocument();
    expect(screen.getAllByText("161,550.00")).toHaveLength(2);
  });

  it("marks a split match so a reviewer can see why", async () => {
    stubApi({ "POST /engagements/e1/reconcile/bank": fixtures.bankReconciliation });
    render(<BankRecon engagementId="e1" canRun />);

    await userEvent.type(screen.getByLabelText(/balance per bank statement/i), "1");
    await userEvent.type(screen.getByLabelText(/balance per cash book/i), "1");
    await userEvent.click(screen.getByRole("button", { name: /reconcile/i }));

    expect(await screen.findByText("split")).toBeInTheDocument();
    expect(screen.getByText(/CB-5 \+ CB-6 ↔ BK-3/)).toBeInTheDocument();
  });

  it("reports a missing working file rather than failing silently", async () => {
    stubApi({
      "POST /engagements/e1/reconcile/bank": {
        status: 404,
        body: { code: "not_found", message: "no bank statement" },
      },
    });
    render(<BankRecon engagementId="e1" canRun />);

    await userEvent.type(screen.getByLabelText(/balance per bank statement/i), "1");
    await userEvent.type(screen.getByLabelText(/balance per cash book/i), "1");
    await userEvent.click(screen.getByRole("button", { name: /reconcile/i }));

    expect(await screen.findByText(/no bank statement/i)).toBeInTheDocument();
  });

  it("will not run for a role that is not permitted", () => {
    render(<BankRecon engagementId="e1" canRun={false} />);
    expect(screen.getByRole("button", { name: /reconcile/i })).toBeDisabled();
    expect(screen.getByText(/role cannot run this/i)).toBeInTheDocument();
  });
});

describe("three-way matching", () => {
  it("shows exceptions with the unit conversion explained", async () => {
    stubApi({ "POST /engagements/e1/reconcile/three-way": fixtures.threeWay });
    render(<ThreeWay engagementId="e1" canRun />);

    await userEvent.click(screen.getByRole("button", { name: /run matching/i }));

    // The line is listed once per document, so the verdict appears three times.
    expect(await screen.findAllByText(/price variance/)).toHaveLength(3);
    // Once in the invoice's variance column, once in the total beneath it.
    expect(screen.getAllByText("10,700.00")).toHaveLength(2);
  });

  it("can show the clean lines too", async () => {
    stubApi({ "POST /engagements/e1/reconcile/three-way": fixtures.threeWay });
    render(<ThreeWay engagementId="e1" canRun />);
    await userEvent.click(screen.getByRole("button", { name: /run matching/i }));
    await screen.findAllByText(/price variance/);

    expect(screen.queryByText("M8 Hex Bolts Zinc")).not.toBeInTheDocument();
    await userEvent.click(screen.getByLabelText(/exceptions only/i));

    // Filtering applies to all three panes at once, which is what keeps them
    // showing the same line on the same row.
    expect(screen.getAllByText("M8 Hex Bolts Zinc")).toHaveLength(3);
    expect(screen.getAllByText(/compared in base units/)).toHaveLength(3);
  });
});

describe("tax review", () => {
  /** The registers each half reads from, as the datasets endpoint reports them. */
  const registers = (present: string[]) =>
    ["payment_register", "purchase_register"].map((kind) => ({
      kind,
      title: kind,
      describes: "",
      filename: present.includes(kind) ? `${kind}.csv` : "",
      rows: present.includes(kind) ? 3 : 0,
      problems: [],
      mapping: "",
      uploaded_at: "",
      is_present: present.includes(kind),
    }));

  it("shows the workings behind every finding", async () => {
    stubApi({
      "/engagements/e1/datasets": registers(["payment_register", "purchase_register"]),
      "POST /engagements/e1/tax/withholding": fixtures.withholding,
    });
    render(<TaxReview engagementId="e1" canRun />);

    await userEvent.click(await screen.findByRole("button", { name: /review withholding/i }));

    expect(await screen.findByText("under deducted")).toBeInTheDocument();
    expect(screen.getByText(/Section 153\(1\)\(b\) at 9.0%/)).toBeInTheDocument();
    // The rail tile, the row it came from, and the total under its column.
    expect(screen.getAllByText("15,000.00")).toHaveLength(3);
  });

  it("switches to the sales tax half", async () => {
    stubApi({
      "/engagements/e1/datasets": registers(["payment_register", "purchase_register"]),
    });
    render(<TaxReview engagementId="e1" canRun />);
    await userEvent.click(screen.getByRole("tab", { name: /sales tax input/i }));
    expect(screen.getByLabelText(/output tax/i)).toBeInTheDocument();
  });

  /**
   * The half used to offer its button regardless and answer a 404 -- "no
   * purchase register" -- only once it had been pressed. The register the half
   * reads from is known before the click, so the screen says so instead.
   */
  it("says which file is missing rather than failing on the click", async () => {
    stubApi({ "/engagements/e1/datasets": registers(["payment_register"]) });
    render(<TaxReview engagementId="e1" canRun />);

    await userEvent.click(screen.getByRole("tab", { name: /sales tax input/i }));

    expect(await screen.findByText(/upload the/i)).toHaveTextContent(
      /purchase register.*ingest & scan/i,
    );
    expect(screen.queryByRole("button", { name: /validate input tax/i })).not.toBeInTheDocument();
  });
});

describe("journal testing", () => {
  it("ranks the planted entry first with the reason it was ranked", async () => {
    stubApi({ "POST /engagements/e1/analytics/journals": fixtures.journalTests });
    render(<JournalTests engagementId="e1" canRun />);

    await userEvent.click(screen.getByRole("button", { name: /run tests/i }));

    expect(await screen.findByText(/JV-ODD/)).toBeInTheDocument();
    expect(
      screen.getByText(/posted at a weekend; posted outside business hours/),
    ).toBeInTheDocument();
  });

  it("draws the Benford chart with all nine digits", async () => {
    stubApi({ "POST /engagements/e1/analytics/journals": fixtures.journalTests });
    render(<JournalTests engagementId="e1" canRun />);
    await userEvent.click(screen.getByRole("button", { name: /run tests/i }));

    await screen.findByRole("heading", { name: /Benford's law/ });
    for (const digit of [1, 2, 3, 4, 5, 6, 7, 8, 9]) {
      expect(screen.getAllByTitle(new RegExp(`records start with ${digit}$`))).toHaveLength(1);
    }
  });

  it("draws each Benford bar with a real height, anchored to its track", async () => {
    // This chart once rendered nine bars of zero height: the track was sized by
    // its content, so `height: n%` on the bar had nothing to resolve against.
    //
    // Being honest about what this can and cannot prove -- jsdom computes no
    // layout, so it cannot see a collapsed bar, and only a rendered screenshot
    // caught the original. What is pinned here is the arithmetic (a nil peak
    // used to yield `NaN%`, which the browser drops on the floor) and the one
    // structural property the fix depends on: the bar is positioned against its
    // track rather than being a flex child sized by content. If someone returns
    // it to a flex child, this fails and points at the reason.
    stubApi({ "POST /engagements/e1/analytics/journals": fixtures.journalTests });
    render(<JournalTests engagementId="e1" canRun />);
    await userEvent.click(screen.getByRole("button", { name: /run tests/i }));
    await screen.findByRole("heading", { name: /Benford's law/ });

    const bars = screen.getAllByTitle(/records start with \d$/);
    expect(bars).toHaveLength(9);

    for (const bar of bars) {
      const height = (bar as HTMLElement).style.height;
      expect(height).toMatch(/^[\d.]+%$/);
      expect(Number.parseFloat(height)).toBeGreaterThan(0);
    }

    // The tallest digit must reach the top of the track, or the chart is
    // scaled against something other than its own peak.
    const tallest = Math.max(
      ...bars.map((bar) => Number.parseFloat((bar as HTMLElement).style.height)),
    );
    expect(tallest).toBeCloseTo(100, 5);

    // A percentage height is only meaningful against a definite containing
    // block. Absolute positioning is what gives it one here.
    for (const bar of bars) {
      expect(bar).toHaveClass("absolute");
      expect(bar.parentElement).toHaveClass("relative");
      expect(bar.parentElement).toHaveClass("flex-1");
    }
  });

  it("explains rather than charts when the population is too small", async () => {
    stubApi({
      "POST /engagements/e1/analytics/journals": {
        ...fixtures.journalTests,
        model_used: false,
        benford: {
          ...fixtures.journalTests.benford,
          is_usable: false,
          note: "2 usable amounts is below the 300 needed",
          digits: [],
        },
      },
    });
    render(<JournalTests engagementId="e1" canRun />);
    await userEvent.click(screen.getByRole("button", { name: /run tests/i }));

    expect(await screen.findByText(/below the 300 needed/)).toBeInTheDocument();
  });
});

describe("working files", () => {
  it("shows what is still missing", async () => {
    stubApi({
      "/engagements/e1/datasets": [
        {
          kind: "bank_statement",
          title: "Bank statement",
          describes: "the statement as issued by the bank",
          filename: "bank.csv",
          rows: 5,
          problems: [],
          mapping: "amount, when",
          uploaded_at: "2025-06-30T10:00:00",
          is_present: true,
        },
        {
          kind: "cash_book",
          title: "Cash book",
          describes: "the bank account as recorded in the client's own ledger",
          filename: "",
          rows: 0,
          problems: [],
          mapping: "",
          uploaded_at: "",
          is_present: false,
        },
      ],
    });
    render(<WorkingFiles engagementId="e1" canEdit />);

    expect(await screen.findByText("Bank statement")).toBeInTheDocument();
    expect(screen.getByText(/5 rows/)).toBeInTheDocument();

    // What is missing is now named in the card's own footer rather than left
    // as a "Not supplied" chip beside a row: a chip says a file is absent, and
    // this says which check is being held up by which absent file.
    expect(screen.getByText(/Waiting on/)).toBeInTheDocument();
    expect(screen.getByText("cash book")).toBeInTheDocument();
  });

  it("offers no way to add a file to a role that cannot edit", async () => {
    stubApi({
      "/engagements/e1/datasets": [
        {
          kind: "general_ledger",
          title: "General ledger",
          describes: "every posting in the period",
          filename: "",
          rows: 0,
          problems: [],
          mapping: "",
          uploaded_at: "",
          is_present: false,
        },
      ],
    });
    render(<WorkingFiles engagementId="e1" canEdit={false} />);

    // The card still renders -- a reviewer is entitled to see what the file is
    // waiting on -- but nothing on it puts a document into the engagement.
    expect(await screen.findByRole("region", { name: "Journal testing" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^add$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^replace$/i })).not.toBeInTheDocument();
  });
});

// --- Exporting ----------------------------------------------------------------

describe("exporting the audit pack", () => {
  /**
   * The export used to be an `<a href download>` aimed at the backend. That
   * cannot work inside the desktop shell: the href is a different origin from
   * the renderer, browsers ignore `download` on a cross-origin href, and the
   * resulting navigation is refused by the main process and handed to the
   * system browser -- which has no session. Nothing was ever saved.
   */
  it("fetches the workbook rather than linking to it", async () => {
    const fetchMock = stubApi({
      "GET /engagements/e1/export": { body: {} },
    });

    // stubApi answers JSON; the component only needs a blob and a filename.
    globalThis.fetch = vi.fn(async () =>
      new Response(new Blob(["PK"]), {
        status: 200,
        headers: { "Content-Disposition": 'attachment; filename="pack.xlsx"' },
      }),
    ) as unknown as typeof fetch;

    const url = vi.fn(() => "blob:pack");
    globalThis.URL.createObjectURL = url as unknown as typeof URL.createObjectURL;
    globalThis.URL.revokeObjectURL = vi.fn();

    withSession(
      <BottomDock
        engagement={fixtures.engagement}
        trialBalance={fixtures.trialBalance}
        pack={fixtures.pack}
        busy=""
        onFinalise={vi.fn()}
        onReopen={vi.fn()}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /export audit pack/i }));

    await waitFor(() => expect(url).toHaveBeenCalled());
    // The request carried credentials, which a plain link never would.
    const [, init] = (globalThis.fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(init.credentials).toBe("include");
    expect(fetchMock).toBeDefined();
  });

  it("reports a failed export instead of doing nothing", async () => {
    globalThis.fetch = vi.fn(async () =>
      new Response(JSON.stringify({ code: "not_found", message: "no pack compiled" }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      }),
    ) as unknown as typeof fetch;

    withSession(
      <BottomDock
        engagement={fixtures.engagement}
        trialBalance={fixtures.trialBalance}
        pack={fixtures.pack}
        busy=""
        onFinalise={vi.fn()}
        onReopen={vi.fn()}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /export audit pack/i }));
    expect(await screen.findByText(/no pack compiled/i)).toBeInTheDocument();
  });
});
