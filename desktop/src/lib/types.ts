// Amounts arrive as strings. They are formatted for display and compared as
// strings; nothing in the interface does arithmetic on a figure, because the
// engine already did it in decimal and doing it again in a double would be the
// one place the guarantee could be lost.

export interface ApiProblem {
  code: string;
  category: string;
  message: string;
  detail?: string;
  retryable: boolean;
  correlation_id?: string;
  problems?: { field: string; problem: string }[];
}

export interface Health {
  status: string;
  version: string;
  taxonomy: string;
  taxonomy_version: string;
  rate_version: string;
  semantic_matching: boolean;
  vision_enabled: boolean;
  vision_model: string;
  gpu: string | null;
  vram_total_mb: number | null;
  vram_free_mb: number | null;
  licensed: boolean;
  licensed_to: string;
  licence_warning: string;
  development_build: boolean;
}

export type OrgRole = "admin" | "member";
export type EngagementRole = "viewer" | "preparer" | "reviewer" | "partner";

export interface Me {
  id: string;
  email: string;
  display_name: string;
  org_role: OrgRole;
  must_change_password: boolean;
}

export interface SignedIn {
  token: string;
  expires_at: string;
  must_change_password: boolean;
  user: Me;
}

export interface Engagement {
  id: string;
  client_name: string;
  period_label: string;
  period_start: string;
  period_end: string;
  standard: string;
  stage: string;
  is_finalised: boolean;
  finalised_at: string | null;
  your_role: EngagementRole | null;
  accounts: number;
  documents: number;
  entries: number;
}

export interface Member {
  user_id: string;
  email: string;
  display_name: string;
  role: EngagementRole;
}

export interface Source {
  document_id: string | null;
  page: number | null;
  bbox: number[] | null;
}

export interface AccountRow {
  code: string;
  name: string;
  balance: string;
  unadjusted_balance: string;
  is_subtotal: boolean;
  element: string | null;
  line_code: string | null;
  confidence: number;
  classified_by: string;
  polarity_note: string;
  source: Source | null;
}

export interface TrialBalance {
  period_label: string;
  currency: string;
  accounts: AccountRow[];
  total_debits: string;
  total_credits: string;
  parity_delta: string;
  unclassified: number;
}

export interface Suspect {
  cell_key: string;
  label: string;
  old_value: string;
  new_value: string;
  rationale: string;
  plausibility: number;
  source: Source | null;
}

export interface SheetCandidate {
  sheet: string;
  describes: string;
  rows: number;
  debits: string;
  credits: string;
  balanced: boolean;
}

export interface IngestReport {
  document_id: string;
  filename: string;
  backend: string;
  pages: number;
  rows: number;
  columns: string;
  parity_delta: string;
  violations: string[];
  escalations: string[];
  skipped_rows: string[];
  /** What the reader decided for you: which sheet, which table. */
  notes: string[];
  /** Other trial balances in the same file. Empty unless there is a choice. */
  candidates: SheetCandidate[];
  ambiguous: boolean;
  suspects: Suspect[];
}

export interface StatementLine {
  line_code: string;
  caption: string;
  current: string;
  prior: string | null;
  note_number: number | null;
  indent: number;
  emphasis: string;
  is_computed: boolean;
}

export interface Section {
  title: string;
  total_caption: string;
  total: string;
  lines: StatementLine[];
}

export interface Statement {
  key: string;
  title: string;
  subtitle: string;
  sections: Section[];
  footer: StatementLine[];
}

export interface NoteRow {
  caption: string;
  current: string | null;
  prior: string | null;
  indent: number;
  emphasis: string;
}

export interface Note {
  number: number;
  title: string;
  narrative: string;
  line_codes: string[];
  rows: NoteRow[];
  matrix_headings: string[];
  matrix: string[][];
}

export interface JournalLine {
  account: string;
  name: string;
  side: string;
  amount: string;
}

export interface JournalEntry {
  ref: string;
  date: string;
  narration: string;
  workings: string;
  lines: JournalLine[];
}

export interface Pack {
  entity_name: string;
  period_label: string;
  standard: string;
  currency: string;
  statements: Statement[];
  notes: Note[];
  exceptions: string[];
  is_issuable: boolean;
  entries: JournalEntry[];
}

export interface Ratio {
  name: string;
  current: string | null;
  prior: string | null;
  unit: string;
  basis: string;
  direction: string;
  is_flagged: boolean;
}

export interface AuditEvent {
  at: string;
  action: string;
  detail: string;
  actor_name: string;
  correlation_id: string;
}

// --- Working files and the review modules -----------------------------------

export interface DatasetSummary {
  kind: string;
  title: string;
  describes: string;
  filename: string;
  rows: number;
  problems: string[];
  mapping: string;
  uploaded_at: string;
  is_present: boolean;
}

export interface UploadedDataset {
  kind: string;
  rows: number;
  skipped: number;
  mapping: string;
  unmapped: string[];
  problems: string[];
  is_usable: boolean;
}

export interface BankMatch {
  left: string[];
  right: string[];
  score: number;
  reasons: string[];
  is_split: boolean;
}

export interface ReconcilingItem {
  ref: string;
  category: string;
  amount: string;
  when: string | null;
  description: string;
}

export interface BankReconciliation {
  as_at: string;
  bank_balance: string;
  cash_book_balance: string;
  unpresented_cheques: string;
  uncleared_deposits: string;
  bank_only_movements: string;
  adjusted_bank_balance: string;
  adjusted_cash_book_balance: string;
  residual: string;
  is_reconciled: boolean;
  match_rate: number;
  matches: BankMatch[];
  items: ReconcilingItem[];
}

export interface MatchRow {
  description: string;
  verdict: string;
  ordered: string;
  received: string;
  invoiced: string;
  order_price: string | null;
  invoice_price: string | null;
  quantity_variance: string;
  price_variance: string | null;
  value_variance: string;
  notes: string[];
}

export interface ThreeWay {
  rows: MatchRow[];
  exceptions: number;
  total_variance: string;
  clean_rate: number;
}

export interface Assessment {
  ref: string;
  payee: string;
  when: string;
  gross_amount: string;
  category: string;
  section: string;
  applicable_rate: string;
  required: string;
  deducted: string;
  variance: string;
  finding: string;
  workings: string;
}

export interface Withholding {
  rate_version: string;
  assessments: Assessment[];
  exceptions: number;
  under_deducted: string;
  over_deducted: string;
  total_required: string;
  total_deducted: string;
  compliance_rate: number;
}

export interface InputAssessment {
  ref: string;
  supplier: string;
  when: string;
  taxable_value: string;
  applicable_rate: string;
  claimed: string;
  allowable: string;
  variance: string;
  finding: string;
  workings: string;
}

export interface SalesTax {
  period: string;
  rate_version: string;
  output_tax: string;
  claimed_input_tax: string;
  allowable_input_tax: string;
  admissible_input_tax: string;
  carried_forward: string;
  net_payable: string;
  over_claimed: string;
  assessments: InputAssessment[];
  exceptions: number;
}

export interface RiskEntry {
  ref: string;
  posted_at: string;
  effective_date: string;
  account_code: string;
  amount: string;
  user: string;
  narration: string;
  flags: string[];
  anomaly_score: number;
  risk: number;
  explanation: string;
}

export interface BenfordDigit {
  digit: number;
  observed: number;
  expected: number;
  observed_proportion: number;
  expected_proportion: number;
  excess: number;
}

export interface Benford {
  sample_size: number;
  conformity: string;
  mad: number;
  chi_square: number;
  chi_square_critical: number;
  is_usable: boolean;
  is_conforming: boolean;
  note: string;
  digits: BenfordDigit[];
}

export interface JournalTests {
  population: number;
  model_used: boolean;
  note: string;
  flagged: number;
  by_flag: Record<string, number>;
  entries: RiskEntry[];
  benford: Benford;
}

// --- Administration ----------------------------------------------------------

export interface AdminUser {
  id: string;
  email: string;
  display_name: string;
  org_role: OrgRole;
  is_active: boolean;
  must_change_password: boolean;
  is_locked: boolean;
  last_login_at: string | null;
}

export interface CreatedUser {
  user: AdminUser;
  one_time_password: string;
}
