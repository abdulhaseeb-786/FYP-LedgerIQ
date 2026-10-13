import { createContext, useContext } from "react";

import type { EngagementRole, Health, Me } from "./types";

export interface SessionState {
  user: Me;
  health: Health | null;
  signOut: () => void;
  refreshHealth: () => void;
}

export const SessionContext = createContext<SessionState | null>(null);

export function useSession(): SessionState {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside a signed-in tree");
  return value;
}

const RANK: Record<EngagementRole, number> = {
  viewer: 0,
  preparer: 1,
  reviewer: 2,
  partner: 3,
};

/**
 * Whether the interface should offer an action.
 *
 * This mirrors the backend's permission model but is not the enforcement --
 * the server checks every request regardless. Hiding a button the server would
 * refuse is a courtesy, not a control, and treating it as one is how
 * client-side authorisation bugs happen.
 */
export function atLeast(role: EngagementRole | null, required: EngagementRole): boolean {
  return role !== null && RANK[role] >= RANK[required];
}
