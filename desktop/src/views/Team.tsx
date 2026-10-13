import { useEffect, useState } from "react";

import { ApiError, api } from "../lib/api";
import { atLeast, useSession } from "../lib/session";
import type { AdminUser, EngagementRole, Member } from "../lib/types";
import { Badge, Button, Field, Problem, Spinner } from "../components/ui";

const ROLES: { value: EngagementRole; does: string }[] = [
  { value: "viewer", does: "read the file and export it; change nothing" },
  { value: "preparer", does: "do the work: upload, map, correct, reconcile" },
  { value: "reviewer", does: "review it and clear exceptions" },
  { value: "partner", does: "sign it off" },
];

export function Team({
  engagementId,
  yourRole,
}: {
  engagementId: string;
  yourRole: EngagementRole | null;
}) {
  const { user } = useSession();
  const [members, setMembers] = useState<Member[] | null>(null);
  const [candidates, setCandidates] = useState<AdminUser[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const canManage = atLeast(yourRole, "reviewer");

  async function load() {
    try {
      setMembers(await api.team(engagementId));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
    }
    // The directory is administrator-only. Without it, a reviewer adds people
    // by pasting an id, which is unusable -- so the field degrades to that only
    // when the listing is genuinely unavailable.
    if (user.org_role === "admin") {
      try {
        setCandidates(await api.users());
      } catch {
        setCandidates([]);
      }
    }
  }

  useEffect(() => {
    void load();
  }, [engagementId]);

  async function change(userId: string, role: string) {
    setBusy(true);
    setError("");
    try {
      setMembers(await api.setMember(engagementId, userId, role));
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
    } finally {
      setBusy(false);
    }
  }

  async function remove(userId: string) {
    setBusy(true);
    setError("");
    try {
      await api.removeMember(engagementId, userId);
      await load();
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
    } finally {
      setBusy(false);
    }
  }

  if (members === null) return <div className="p-6"><Spinner label="Loading" /></div>;

  const onEngagement = new Set(members.map((member) => member.user_id));
  const available = candidates.filter(
    (candidate) => candidate.is_active && !onEngagement.has(candidate.id),
  );

  return (
    <div className="mx-auto max-w-3xl p-6">
      <h3 className="text-xl font-semibold text-ink-900">Who is on this engagement</h3>
      <p className="mt-1 text-ink-500">
        Nobody outside this list can see that this client exists. That is deliberate:
        conflict-of-interest walls inside a firm are real, and an administrator is not
        automatically given access either.
      </p>

      {error && <div className="mt-4"><Problem>{error}</Problem></div>}

      <ul className="mt-4 divide-y divide-ink-200 rounded-lg border border-ink-200 bg-surface shadow-[var(--shadow-sink)]">
        {members.map((member) => (
          <li key={member.user_id} className="flex items-center gap-3 px-4 py-2.5">
            <div className="min-w-0 flex-1">
              <div className="font-medium text-ink-900">
                {member.display_name}
                {member.user_id === user.id && <span className="ml-2 text-ink-500">(you)</span>}
              </div>
              <div className="text-ink-500">{member.email}</div>
            </div>

            {canManage ? (
              <select
                value={member.role}
                disabled={busy}
                onChange={(event) => change(member.user_id, event.target.value)}
                className="rounded border border-ink-300 px-2 py-1"
              >
                {ROLES.map((role) => (
                  <option key={role.value} value={role.value}>
                    {role.value}
                  </option>
                ))}
              </select>
            ) : (
              <Badge>{member.role}</Badge>
            )}

            {canManage && (
              <Button danger disabled={busy} onClick={() => remove(member.user_id)}>
                Remove
              </Button>
            )}
          </li>
        ))}
      </ul>

      {canManage && available.length > 0 && (
        <div className="mt-4 rounded-lg border border-ink-200 bg-surface shadow-[var(--shadow-sink)] p-4">
          <Field label="Add someone">
            <select
              defaultValue=""
              disabled={busy}
              onChange={(event) => {
                if (event.target.value) change(event.target.value, "preparer");
                event.target.value = "";
              }}
              className="mt-1 w-full rounded border border-ink-300 px-2 py-1.5"
            >
              <option value="">Choose a colleague…</option>
              {available.map((candidate) => (
                <option key={candidate.id} value={candidate.id}>
                  {candidate.display_name} — {candidate.email}
                </option>
              ))}
            </select>
          </Field>
          <p className="mt-2 text-ink-500">
            Added as a preparer; change the role afterwards if needed.
          </p>
        </div>
      )}

      <dl className="mt-6 space-y-1 text-ink-500">
        {ROLES.map((role) => (
          <div key={role.value} className="flex gap-2">
            <dt className="w-20 font-medium text-ink-700">{role.value}</dt>
            <dd>{role.does}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
