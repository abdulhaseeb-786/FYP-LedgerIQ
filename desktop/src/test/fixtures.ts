import type {
  AccountRow,
  BankReconciliation,
  Engagement,
  Health,
  JournalTests,
  Me,
  Pack,
  ThreeWay,
  TrialBalance,
  Withholding,
} from "../lib/types";

export const health: Health = {
  status: "ok",
  version: "1.0.0",
  taxonomy: "fifth_schedule",
  taxonomy_version: "2025.1",
  rate_version: "2024-07-01",
  semantic_matching: false,
  vision_enabled: false,
  vision_model: "",
  gpu: "NVIDIA GeForce RTX 3050 Laptop GPU",
  vram_total_mb: 4096,
  vram_free_mb: 2800,
  licensed: true,
  licensed_to: "Alpha Audit Associates",
  licence_warning: "",
  development_build: true,
};

export const me: Me = {
  id: "u1",
  email: "ayesha@firm.pk",
  display_name: "Ayesha Khan",
  org_role: "member",
  must_change_password: false,
};

export const engagement: Engagement = {
  id: "e1",
  client_name: "Alpha Corporation (Private) Limited",
  period_label: "FY2025",
  period_start: "2024-07-01",
  period_end: "2025-06-30",
  standard: "fifth_schedule",
  stage: "compiled",
  is_finalised: false,
  finalised_at: null,
  your_role: "partner",
  accounts: 12,
  documents: 1,
  entries: 4,
};

export function account(overrides: Partial<AccountRow> = {}): AccountRow {
  return {
    code: "1010",
    name: "Cash At Bank",
    balance: "520000.00",
    unadjusted_balance: "520000.00",
    is_subtotal: false,
    element: "asset",
    line_code: "BS.CA.CASH",
    confidence: 0.95,
    classified_by: "lexical",
    polarity_note: "",
    source: { document_id: "d1", page: 1, bbox: [0, 0, 100, 16] },
    ...overrides,
  };
}

export const trialBalance: TrialBalance = {
  period_label: "FY2025",
  currency: "PKR",
  accounts: [
    account(),
    account({
      code: "2010",
      name: "Sundry Creditors",
      balance: "-1810000.00",
      unadjusted_balance: "-1810000.00",
      element: "liability",
      line_code: "BS.CL.TRADE_PAYABLES",
    }),
  ],
  total_debits: "520000.00",
  total_credits: "1810000.00",
  parity_delta: "0.00",
  unclassified: 0,
};

export const pack: Pack = {
  entity_name: "Alpha Corporation (Private) Limited",
  period_label: "FY2025",
  standard: "fifth_schedule",
  currency: "PKR",
  exceptions: [],
  is_issuable: true,
  statements: [
    {
      key: "balance_sheet",
      title: "Statement of Financial Position",
      subtitle: "As at",
      sections: [
        {
          title: "Current assets",
          total_caption: "Total current assets",
          total: "520000.00",
          lines: [
            {
              line_code: "BS.CA.CASH",
              caption: "Cash and bank balances",
              current: "520000.00",
              prior: null,
              note_number: 9,
              indent: 0,
              emphasis: "",
              is_computed: false,
            },
          ],
        },
      ],
      footer: [
        {
          line_code: "COMPUTED.TOTAL_ASSETS",
          caption: "Total assets",
          current: "520000.00",
          prior: null,
          note_number: null,
          indent: 0,
          emphasis: "total",
          is_computed: true,
        },
      ],
    },
  ],
  notes: [
    {
      number: 9,
      title: "Cash and bank balances",
      narrative: "",
      line_codes: ["BS.CA.CASH"],
      rows: [
        { caption: "Cash At Bank", current: "520000.00", prior: null, indent: 0, emphasis: "" },
        {
          caption: "Cash and bank balances",
          current: "520000.00",
          prior: null,
          indent: 0,
          emphasis: "total",
        },
      ],
      matrix_headings: [],
      matrix: [],
    },
  ],
  entries: [
    {
      ref: "AJE-01",
      date: "2025-06-30",
      narration: "Depreciation charged for the year",
      workings: "Plant: 10% reducing balance on 1600000.00 for 364 days = 160000.00",
      lines: [
        { account: "AJE-DEP-EXP", name: "Depreciation", side: "debit", amount: "160000.00" },
        { account: "AJE-ACC-DEP", name: "Accumulated", side: "credit", amount: "160000.00" },
      ],
    },
  ],
};

export const bankReconciliation: BankReconciliation = {
  as_at: "2025-06-30",
  bank_balance: "301550.00",
  cash_book_balance: "145000.00",
  unpresented_cheques: "-140000.00",
  uncleared_deposits: "0.00",
  bank_only_movements: "16550.00",
  adjusted_bank_balance: "161550.00",
  adjusted_cash_book_balance: "161550.00",
  residual: "0.00",
  is_reconciled: true,
  match_rate: 0.66,
  matches: [
    {
      left: ["CB-1"],
      right: ["BK-1"],
      score: 0.78,
      reasons: ["amount agrees", "instrument 88123 appears on both sides"],
      is_split: false,
    },
    {
      left: ["CB-5", "CB-6"],
      right: ["BK-3"],
      score: 0.68,
      reasons: ["2 items sum to the amount"],
      is_split: true,
    },
  ],
  items: [
    {
      ref: "CB-2",
      category: "unpresented cheque",
      amount: "-48000.00",
      when: "2025-06-26",
      description: "Cheque 88124 to Delta Supplies",
    },
    {
      ref: "BK-4",
      category: "direct bank deduction",
      amount: "-1450.00",
      when: "2025-06-30",
      description: "SERVICE CHARGES JUN",
    },
  ],
};

export const threeWay: ThreeWay = {
  exceptions: 2,
  total_variance: "10700.00",
  clean_rate: 0.25,
  rows: [
    {
      description: "M8 Hex Bolts Zinc",
      verdict: "matched",
      ordered: "2400.0000",
      received: "1440.0000",
      invoiced: "1440.0000",
      order_price: "100.0000",
      invoice_price: "100.0000",
      quantity_variance: "0.0000",
      price_variance: "0.0000",
      value_variance: "0.00",
      notes: ["ordered in carton, invoiced in piece; compared in base units"],
    },
    {
      description: "Rubber Gasket 50mm",
      verdict: "price variance",
      ordered: "960.0000",
      received: "960.0000",
      invoiced: "960.0000",
      order_price: "75.0000",
      invoice_price: "82.5000",
      quantity_variance: "0.0000",
      price_variance: "7.5000",
      value_variance: "7200.00",
      notes: ["invoiced at 82.5000 against 75.0000 ordered"],
    },
  ],
};

export const withholding: Withholding = {
  rate_version: "2024-07-01",
  exceptions: 1,
  under_deducted: "15000.00",
  over_deducted: "0.00",
  total_required: "52000.00",
  total_deducted: "37000.00",
  compliance_rate: 0.5,
  assessments: [
    {
      ref: "PV-1",
      payee: "Delta Supplies",
      when: "2025-01-15",
      gross_amount: "500000.00",
      category: "goods",
      section: "153(1)(a)",
      applicable_rate: "5.0",
      required: "25000.00",
      deducted: "25000.00",
      variance: "0.00",
      finding: "correct",
      workings: "Section 153(1)(a) at 5.0% (company, on the active taxpayer list) on 500000.00",
    },
    {
      ref: "PV-2",
      payee: "Gamma Services",
      when: "2025-01-20",
      gross_amount: "300000.00",
      category: "services",
      section: "153(1)(b)",
      applicable_rate: "9.0",
      required: "27000.00",
      deducted: "12000.00",
      variance: "15000.00",
      finding: "under deducted",
      workings: "Section 153(1)(b) at 9.0% (company, on the active taxpayer list) on 300000.00",
    },
  ],
};

export const journalTests: JournalTests = {
  population: 401,
  model_used: true,
  note: "",
  flagged: 12,
  by_flag: { "posted at a weekend": 3, "posted without a narration": 1 },
  entries: [
    {
      ref: "JV-ODD",
      posted_at: "2025-06-29T03:05",
      effective_date: "2025-06-30",
      account_code: "3020",
      amount: "2500000.00",
      user: "finance.director",
      narration: "",
      flags: ["posted at a weekend", "posted outside business hours"],
      anomaly_score: 0.98,
      risk: 4.98,
      explanation: "posted at a weekend; posted outside business hours",
    },
  ],
  benford: {
    sample_size: 401,
    conformity: "acceptable conformity",
    mad: 0.009,
    chi_square: 9.1,
    chi_square_critical: 15.507,
    is_usable: true,
    is_conforming: true,
    note: "",
    digits: Array.from({ length: 9 }, (_, index) => {
      const digit = index + 1;
      const expected = Math.log10(1 + 1 / digit);
      return {
        digit,
        observed: Math.round(expected * 401),
        expected: expected * 401,
        observed_proportion: expected,
        expected_proportion: expected,
        excess: 0,
      };
    }),
  },
};
