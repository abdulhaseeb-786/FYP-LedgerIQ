import type {
  AccountRow,
  AdminUser,
  ApiProblem,
  AuditEvent,
  BankReconciliation,
  CreatedUser,
  DatasetSummary,
  Engagement,
  Health,
  IngestReport,
  JournalTests,
  Me,
  Member,
  Pack,
  Ratio,
  SalesTax,
  SignedIn,
  ThreeWay,
  TrialBalance,
  UploadedDataset,
  Withholding,
} from "./types";

// The backend binds to loopback. In a packaged build the desktop shell starts
// it on the same port before the window opens.
const BASE = import.meta.env.VITE_API ?? "http://127.0.0.1:8000";

/**
 * The session token.
 *
 * Held in memory rather than localStorage. A token in localStorage is readable
 * by any script that reaches the page, and it survives a crash in a way a
 * session token should not. The backend also sets an httpOnly cookie, so a
 * reload re-authenticates without the token ever being reachable from
 * JavaScript.
 */
let token: string | null = null;
let onUnauthenticated: (() => void) | null = null;

export function setToken(value: string | null) {
  token = value;
}

export function onSignedOut(handler: () => void) {
  onUnauthenticated = handler;
}

export class ApiError extends Error {
  constructor(
    readonly problem: ApiProblem,
    readonly status: number,
  ) {
    super(problem.message);
    this.name = "ApiError";
  }

  /** The line to put in front of the user. */
  get text(): string {
    if (this.problem.problems?.length) {
      return this.problem.problems
        .map((p) => (p.field ? `${p.field}: ${p.problem}` : p.problem))
        .join("; ");
    }
    return this.problem.detail
      ? `${this.problem.message} — ${this.problem.detail}`
      : this.problem.message;
  }

  get isAuth(): boolean {
    return this.status === 401;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      ...init,
      headers,
      credentials: "include",
    });
  } catch {
    throw new ApiError(
      {
        code: "unreachable",
        category: "internal",
        message: "the backend is not responding",
        detail: "check that LedgerIQ is running",
        retryable: true,
      },
      0,
    );
  }

  if (!response.ok) {
    let problem: ApiProblem = {
      code: "unknown",
      category: "internal",
      message: response.statusText || `request failed (${response.status})`,
      retryable: false,
    };
    try {
      problem = { ...problem, ...(await response.json()) };
    } catch {
      // A non-JSON error body is rare enough to leave as the status text.
    }

    const error = new ApiError(problem, response.status);
    if (error.isAuth) {
      token = null;
      onUnauthenticated?.();
    }
    throw error;
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/**
 * Fetch a file the way the rest of the API is fetched, and hand back the bytes.
 *
 * The export used to be an `<a href download>` pointing straight at the
 * backend, which cannot work from inside the desktop shell and did not: the
 * href is a different origin from the renderer (`file://` when packaged), and
 * a browser silently *ignores* `download` on a cross-origin href. The click
 * therefore became a navigation, which `will-navigate` in the Electron main
 * process refuses and hands to the system browser -- where there is no session,
 * so the user's default browser opened a 401 and nothing was ever saved.
 *
 * Going through `fetch` keeps the Authorization header and the session cookie
 * on the request, and the caller saves the resulting blob itself.
 */
async function download(path: string): Promise<{ blob: Blob; filename: string }> {
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, { headers, credentials: "include" });
  } catch {
    throw new ApiError(
      {
        code: "unreachable",
        category: "internal",
        message: "the backend is not responding",
        detail: "check that LedgerIQ is running",
        retryable: true,
      },
      0,
    );
  }

  if (!response.ok) {
    let problem: ApiProblem = {
      code: "unknown",
      category: "internal",
      message: response.statusText || `request failed (${response.status})`,
      retryable: false,
    };
    try {
      problem = { ...problem, ...(await response.json()) };
    } catch {
      // A non-JSON error body is rare enough to leave as the status text.
    }
    const error = new ApiError(problem, response.status);
    if (error.isAuth) {
      token = null;
      onUnauthenticated?.();
    }
    throw error;
  }

  // The service names the file in Content-Disposition; fall back to the last
  // path segment rather than inventing one.
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
  const filename = decodeURIComponent(match?.[1] ?? path.split("/").pop() ?? "download");

  return { blob: await response.blob(), filename };
}

function body(payload: unknown, method = "POST"): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  };
}

function form(fields: Record<string, string>, file: File): RequestInit {
  const data = new FormData();
  for (const [key, value] of Object.entries(fields)) data.append(key, value);
  data.append("file", file);
  return { method: "POST", body: data };
}

const engagement = (id: string) => `/engagements/${encodeURIComponent(id)}`;

export const api = {
  // --- System ---------------------------------------------------------------
  health: () => request<Health>("/health"),

  // --- Account --------------------------------------------------------------
  signIn: (email: string, password: string) =>
    request<SignedIn>("/auth/sign-in", body({ email, password })),

  signOut: () => request<void>("/auth/sign-out", { method: "POST" }),

  signOutEverywhere: () => request<void>("/auth/sign-out-everywhere", { method: "POST" }),

  me: () => request<Me>("/auth/me"),

  changePassword: (currentPassword: string, newPassword: string) =>
    request<void>(
      "/auth/password",
      body({ current_password: currentPassword, new_password: newPassword }),
    ),

  // --- Engagements ----------------------------------------------------------
  engagements: () => request<Engagement[]>("/engagements"),

  engagement: (id: string) => request<Engagement>(engagement(id)),

  createEngagement: (payload: {
    client_name: string;
    period_label: string;
    period_start: string;
    period_end: string;
  }) => request<Engagement>("/engagements", body(payload)),

  deleteEngagement: (id: string) => request<void>(engagement(id), { method: "DELETE" }),

  finalise: (id: string) => request<Engagement>(`${engagement(id)}/finalise`, body({})),

  reopen: (id: string, reason: string) =>
    request<Engagement>(`${engagement(id)}/reopen`, body({ reason })),

  team: (id: string) => request<Member[]>(`${engagement(id)}/team`),

  setMember: (id: string, userId: string, role: string) =>
    request<Member[]>(`${engagement(id)}/team`, body({ user_id: userId, role }, "PUT")),

  removeMember: (id: string, userId: string) =>
    request<void>(`${engagement(id)}/team/${encodeURIComponent(userId)}`, { method: "DELETE" }),

  // --- The trial balance ----------------------------------------------------
  upload: (id: string, file: File, sheet?: string) =>
    request<IngestReport>(
      `${engagement(id)}/documents`,
      form(sheet ? { sheet } : {}, file),
    ),

  trialBalance: (id: string) => request<TrialBalance>(`${engagement(id)}/trial-balance`),

  classify: (id: string) => request<unknown>(`${engagement(id)}/classify`, body({})),

  reclassify: (id: string, code: string, lineCode: string) =>
    request<AccountRow>(`${engagement(id)}/reclassify`, body({ code, line_code: lineCode })),

  correct: (id: string, code: string, value: string, reason: string) =>
    request<AccountRow>(`${engagement(id)}/corrections`, body({ code, value, reason })),

  revertCorrection: (id: string, code: string) =>
    request<AccountRow>(`${engagement(id)}/corrections/${encodeURIComponent(code)}`, {
      method: "DELETE",
    }),

  // --- Schedules and statements ---------------------------------------------
  setSchedule: (id: string, kind: string, rows: unknown[]) =>
    request<void>(`${engagement(id)}/schedules`, body({ kind, rows }, "PUT")),

  schedule: (id: string, kind: string) =>
    request<{ kind: string; rows: Record<string, string>[] }>(
      `${engagement(id)}/schedules/${kind}`,
    ),

  pack: (id: string) => request<Pack>(`${engagement(id)}/pack`),

  analytics: (id: string) => request<Ratio[]>(`${engagement(id)}/analytics`),

  history: (id: string) => request<AuditEvent[]>(`${engagement(id)}/history`),

  /**
   * The audit pack, as bytes.
   *
   * Deliberately not a URL. This was `exportUrl`, handed to an `<a download>`,
   * and it could not work from inside the desktop shell -- see `download`.
   */
  exportPack: (id: string) => download(`${engagement(id)}/export`),

  // --- Working files and the review modules ---------------------------------
  datasets: (id: string) => request<DatasetSummary[]>(`${engagement(id)}/datasets`),

  uploadDataset: (id: string, kind: string, file: File) =>
    request<UploadedDataset>(`${engagement(id)}/datasets`, form({ kind }, file)),

  expectedColumns: (id: string, kind: string) =>
    request<{
      title: string;
      describes: string;
      columns: { name: string; required: boolean; type: string; recognised_headings: string[] }[];
    }>(`${engagement(id)}/datasets/${kind}/expected`),

  reconcileBank: (
    id: string,
    payload: { bank_balance: string; cash_book_balance: string; as_at?: string; window_days?: number },
  ) => request<BankReconciliation>(`${engagement(id)}/reconcile/bank`, body(payload)),

  threeWay: (id: string) => request<ThreeWay>(`${engagement(id)}/reconcile/three-way`, body({})),

  withholding: (id: string) => request<Withholding>(`${engagement(id)}/tax/withholding`, body({})),

  salesTax: (id: string, outputTax: string) =>
    request<SalesTax>(`${engagement(id)}/tax/sales`, body({ output_tax: outputTax })),

  journalTests: (id: string) =>
    request<JournalTests>(`${engagement(id)}/analytics/journals`, body({})),

  // --- Administration -------------------------------------------------------
  users: () => request<AdminUser[]>("/admin/users"),

  createUser: (email: string, displayName: string, orgRole: string) =>
    request<CreatedUser>(
      "/admin/users",
      body({ email, display_name: displayName, org_role: orgRole }),
    ),

  resetUserPassword: (userId: string) =>
    request<CreatedUser>(`/admin/users/${encodeURIComponent(userId)}/reset-password`, body({})),

  setUserActive: (userId: string, active: boolean) =>
    request<AdminUser>(
      `/admin/users/${encodeURIComponent(userId)}/${active ? "enable" : "disable"}`,
      body({}),
    ),

  setUserRole: (userId: string, orgRole: string) =>
    request<AdminUser>(`/admin/users/${encodeURIComponent(userId)}/role`, body({ org_role: orgRole })),
};
