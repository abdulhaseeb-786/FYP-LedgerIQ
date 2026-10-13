import { useCallback, useEffect, useState } from "react";

import { api, onSignedOut, setToken } from "./lib/api";
import { SessionContext } from "./lib/session";
import type { Engagement, Health, Me } from "./lib/types";
import { Administration } from "./views/Administration";
import { Engagements } from "./views/Engagements";
import { ChangePassword, SignIn } from "./views/SignIn";
import { Workspace } from "./views/Workspace";

type Route =
  | { name: "engagements" }
  | { name: "workspace"; engagement: Engagement }
  | { name: "admin" }
  | { name: "password" };

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [user, setUser] = useState<Me | null>(null);
  const [route, setRoute] = useState<Route>({ name: "engagements" });
  const [engagements, setEngagements] = useState<Engagement[]>([]);
  const [checked, setChecked] = useState(false);

  const refreshHealth = useCallback(() => {
    api
      .health()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, []);

  useEffect(() => {
    refreshHealth();

    // A session cookie survives a reload, so ask the backend who we are before
    // showing a sign-in screen the user does not need.
    api
      .me()
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setChecked(true));
  }, [refreshHealth]);

  const signOut = useCallback(() => {
    void api.signOut().catch(() => undefined);
    setToken(null);
    setUser(null);
    setRoute({ name: "engagements" });
  }, []);

  useEffect(() => {
    // Any 401 anywhere drops straight back to the sign-in screen rather than
    // leaving a half-loaded workspace showing stale figures.
    onSignedOut(() => {
      setUser(null);
      setRoute({ name: "engagements" });
    });
  }, []);

  const loadEngagements = useCallback(() => {
    api
      .engagements()
      .then(setEngagements)
      .catch(() => setEngagements([]));
  }, []);

  useEffect(() => {
    if (user) loadEngagements();
  }, [user, loadEngagements]);

  if (!checked) {
    return <div className="flex h-full items-center justify-center text-ink-500">Loading…</div>;
  }

  if (!user) {
    return (
      <SignIn
        health={health}
        onSignedIn={(signedIn) => {
          setUser(signedIn);
          refreshHealth();
        }}
      />
    );
  }

  const session = { user, health, signOut, refreshHealth };

  return (
    <SessionContext.Provider value={session}>
      {route.name === "password" && (
        <ChangePassword
          onDone={() => setRoute({ name: "engagements" })}
          onCancel={() => setRoute({ name: "engagements" })}
        />
      )}

      {route.name === "admin" && (
        <Administration onBack={() => setRoute({ name: "engagements" })} />
      )}

      {route.name === "engagements" && (
        <Engagements
          onOpen={(engagement) => {
            loadEngagements();
            setRoute({ name: "workspace", engagement });
          }}
          onAdmin={() => setRoute({ name: "admin" })}
          onChangePassword={() => setRoute({ name: "password" })}
        />
      )}

      {route.name === "workspace" && (
        <Workspace
          engagement={route.engagement}
          engagements={engagements}
          onSwitch={(engagement) => setRoute({ name: "workspace", engagement })}
          onChangePassword={() => setRoute({ name: "password" })}
          onClose={() => {
            loadEngagements();
            setRoute({ name: "engagements" });
          }}
        />
      )}
    </SessionContext.Provider>
  );
}
