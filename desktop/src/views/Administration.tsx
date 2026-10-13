import { useEffect, useState } from "react";

import { ApiError, api } from "../lib/api";
import { useSession } from "../lib/session";
import type { AdminUser } from "../lib/types";
import { Badge, Button, Field, Input, Notice, Problem, Spinner } from "../components/ui";

export function Administration({ onBack }: { onBack: () => void }) {
  const { user, health } = useSession();
  const [users, setUsers] = useState<AdminUser[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [creating, setCreating] = useState(false);

  // Shown once, in the interface, then gone. There is no route that returns a
  // password again -- an administrator who loses it issues another reset.
  const [issued, setIssued] = useState<{ email: string; password: string } | null>(null);

  async function load() {
    try {
      setUsers(await api.users());
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function act(work: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await work();
      await load();
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="h-full overflow-auto bg-ink-100">
      <header className="flex items-baseline gap-3 border-b border-ink-200 bg-surface px-6 py-3">
        <button onClick={onBack} className="text-ink-500 hover:text-verified-ink">
          ← Engagements
        </button>
        <h1 className="text-xl font-semibold text-ink-900">Users</h1>
      </header>

      <main className="mx-auto max-w-4xl p-6">
        {health && (
          <div className="mb-4 rounded-lg border border-ink-200 bg-surface shadow-[var(--shadow-sink)] px-4 py-3">
            <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1 text-ink-600">
              <span>
                Licence:{" "}
                {health.licensed ? (
                  <span className="text-ink-900">{health.licensed_to}</span>
                ) : (
                  <span className="text-flagged-ink">not licensed</span>
                )}
              </span>
              <span>Version {health.version}</span>
              <span>Taxonomy {health.taxonomy_version}</span>
              <span>Tax rates {health.rate_version}</span>
            </div>
            {health.licence_warning && (
              <div className="mt-2">
                <Notice>{health.licence_warning}</Notice>
              </div>
            )}
            {health.development_build && (
              <p className="mt-2 text-ink-500">
                Development build: the licence signing key has not been replaced.
              </p>
            )}
          </div>
        )}

        {error && <div className="mb-4"><Problem>{error}</Problem></div>}

        {issued && (
          <div className="mb-4 rounded border border-verified/40 bg-verified-wash px-4 py-3">
            <p className="font-medium text-ink-900">One-time password for {issued.email}</p>
            <p className="tabular mt-1 select-all text-base">{issued.password}</p>
            <p className="mt-1 text-ink-500">
              Give this to them directly. It must be changed at first sign-in, and it
              is not shown again.
            </p>
            <div className="mt-2">
              <Button onClick={() => setIssued(null)}>Done</Button>
            </div>
          </div>
        )}

        <div className="flex items-center justify-between">
          <h2 className="font-medium text-ink-800">Accounts</h2>
          <Button primary onClick={() => setCreating(true)}>
            Add user
          </Button>
        </div>

        {creating && (
          <NewUser
            onCancel={() => setCreating(false)}
            onCreated={(email, password) => {
              setCreating(false);
              setIssued({ email, password });
              void load();
            }}
          />
        )}

        {users === null ? (
          <div className="mt-4"><Spinner label="Loading" /></div>
        ) : (
          <ul className="mt-4 divide-y divide-ink-200 rounded-lg border border-ink-200 bg-surface shadow-[var(--shadow-sink)]">
            {users.map((row) => (
              <li key={row.id} className="flex items-center gap-3 px-4 py-2.5">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-ink-900">{row.display_name}</span>
                    {row.org_role === "admin" && <Badge tone="info">administrator</Badge>}
                    {!row.is_active && <Badge tone="bad">disabled</Badge>}
                    {row.is_locked && <Badge tone="bad">locked out</Badge>}
                    {row.must_change_password && <Badge>must change password</Badge>}
                  </div>
                  <div className="text-ink-500">
                    {row.email}
                    {row.last_login_at && (
                      <span className="ml-2 text-ink-500">
                        last signed in {row.last_login_at.replace("T", " ")}
                      </span>
                    )}
                  </div>
                </div>

                <select
                  value={row.org_role}
                  disabled={busy || row.id === user.id}
                  title={row.id === user.id ? "You cannot change your own role" : ""}
                  onChange={(event) => act(() => api.setUserRole(row.id, event.target.value))}
                  className="rounded border border-ink-300 px-2 py-1 disabled:opacity-50"
                >
                  <option value="member">member</option>
                  <option value="admin">admin</option>
                </select>

                <Button
                  disabled={busy}
                  onClick={() =>
                    act(async () => {
                      const result = await api.resetUserPassword(row.id);
                      setIssued({ email: row.email, password: result.one_time_password });
                    })
                  }
                >
                  Reset password
                </Button>

                <Button
                  danger={row.is_active}
                  disabled={busy || row.id === user.id}
                  title={row.id === user.id ? "You cannot disable your own account" : ""}
                  onClick={() => act(() => api.setUserActive(row.id, !row.is_active))}
                >
                  {row.is_active ? "Disable" : "Enable"}
                </Button>
              </li>
            ))}
          </ul>
        )}

        <p className="mt-4 text-ink-500">
          Disabling an account ends its sessions immediately. An installation always
          keeps at least one administrator.
        </p>
      </main>
    </div>
  );
}

function NewUser({
  onCreated,
  onCancel,
}: {
  onCreated: (email: string, password: string) => void;
  onCancel: () => void;
}) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("member");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const created = await api.createUser(email.trim(), name.trim(), role);
      onCreated(created.user.email, created.one_time_password);
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-4 rounded-lg border border-ink-200 bg-surface shadow-[var(--shadow-sink)] p-4">
      <div className="grid gap-3 md:grid-cols-3">
        <Field label="Email">
          <Input
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
            autoFocus
          />
        </Field>
        <Field label="Name">
          <Input value={name} onChange={(event) => setName(event.target.value)} required />
        </Field>
        <Field label="Role">
          <select
            value={role}
            onChange={(event) => setRole(event.target.value)}
            className="mt-1 w-full rounded border border-ink-300 px-2 py-1.5"
          >
            <option value="member">member</option>
            <option value="admin">administrator</option>
          </select>
        </Field>
      </div>

      {error && <div className="mt-3"><Problem>{error}</Problem></div>}

      <div className="mt-4 flex gap-2">
        <Button type="submit" primary disabled={busy || !email.trim() || !name.trim()}>
          {busy ? "Creating…" : "Create"}
        </Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
      <p className="mt-3 text-ink-500">
        A one-time password is generated and shown once. You never choose a password
        on someone else's behalf.
      </p>
    </form>
  );
}
