import { useEffect, useMemo, useRef, useState } from "react";
import { CornerDownLeft, Search } from "lucide-react";

import { useTheme } from "../lib/theme";
import type { Engagement } from "../lib/types";
import type { Screen } from "../views/Workspace";

export interface Action {
  id: string;
  label: string;
  /** What kind of thing this is, shown as the group heading. */
  group: string;
  /** Extra words a person might type to find it, never displayed. */
  keywords?: string;
  /** Shown right-aligned: a keyboard shortcut, a period, a role. */
  note?: string;
  run: () => void;
}

/**
 * The command console.
 *
 * An auditor working a file keeps one hand on the keyboard and the other on
 * the source document, and every module switch here costs a trip to the top
 * bar. ⌘K puts all of them, plus every engagement on the machine, one phrase
 * away.
 *
 * It is deliberately not a search over the *ledger*. Typing "3110" here will
 * not find an account, because a console that sometimes returns commands and
 * sometimes returns figures makes the reviewer check which one they got before
 * pressing Enter — and pressing Enter is how a correction gets accepted.
 */
export function CommandConsole({
  actions,
  open,
  onClose,
}: {
  actions: Action[];
  open: boolean;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const listRef = useRef<HTMLDivElement>(null);

  // Each opening starts clean. A console that remembers the last thing typed
  // means the first keystroke lands after it and matches nothing.
  useEffect(() => {
    if (open) {
      setQuery("");
      setActive(0);
    }
  }, [open]);

  const matches = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return actions;
    return actions.filter((action) =>
      `${action.label} ${action.group} ${action.keywords ?? ""}`.toLowerCase().includes(needle),
    );
  }, [actions, query]);

  // The highlight has to stay inside the list as it shortens under typing,
  // otherwise Enter fires nothing while a row still looks selected.
  const index = Math.min(active, Math.max(0, matches.length - 1));

  useEffect(() => {
    const row = listRef.current?.querySelector('[data-active="true"]');
    // Guarded rather than called: keeping the highlight in view is a comfort,
    // and an environment without `scrollIntoView` should lose the scrolling,
    // not the console.
    row?.scrollIntoView?.({ block: "nearest" });
  }, [index, matches.length]);

  if (!open) return null;

  function choose(action: Action | undefined) {
    if (!action) return;
    onClose();
    action.run();
  }

  function onKeyDown(event: React.KeyboardEvent) {
    if (event.key === "ArrowDown" || (event.key === "n" && event.ctrlKey)) {
      event.preventDefault();
      setActive((current) => (current + 1) % Math.max(1, matches.length));
    } else if (event.key === "ArrowUp" || (event.key === "p" && event.ctrlKey)) {
      event.preventDefault();
      setActive((current) => (current - 1 + matches.length) % Math.max(1, matches.length));
    } else if (event.key === "Enter") {
      event.preventDefault();
      choose(matches[index]);
    } else if (event.key === "Escape") {
      event.preventDefault();
      onClose();
    }
  }

  // Group headings are emitted as the list is walked rather than by grouping
  // first, so the order under a filter stays the order of the match.
  let heading = "";

  return (
    <div
      className="scrim fixed inset-0 z-50 flex items-start justify-center bg-canvas/60 pt-[14vh]"
      onMouseDown={onClose}
      role="presentation"
    >
      <div
        className="palette glass w-full max-w-[34rem] overflow-hidden rounded-xl shadow-[var(--shadow-lift)]"
        onMouseDown={(event) => event.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Command console"
      >
        <div className="flex items-center gap-2.5 border-b border-ink-200 px-3.5">
          <Search className="h-3.5 w-3.5 shrink-0 text-ink-500" />
          <input
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setActive(0);
            }}
            onKeyDown={onKeyDown}
            autoFocus
            placeholder="Go to a module, an engagement, a setting…"
            aria-label="Command"
            className="h-11 min-w-0 flex-1 bg-transparent text-ink-900 outline-none placeholder:text-ink-400"
          />
          <kbd className="tabular shrink-0 rounded border border-ink-200 px-1.5 py-0.5 text-2xs text-ink-500">
            esc
          </kbd>
        </div>

        <div ref={listRef} className="max-h-[52vh] overflow-auto py-1.5">
          {matches.length === 0 ? (
            <p className="px-4 py-6 text-center text-ink-500">
              Nothing here matches “{query.trim()}”.
            </p>
          ) : (
            matches.map((action, position) => {
              const first = action.group !== heading;
              heading = action.group;
              const on = position === index;

              return (
                <div key={action.id}>
                  {first && (
                    <div className="px-4 pt-2.5 pb-1 text-2xs tracking-[0.16em] text-ink-500 uppercase">
                      {action.group}
                    </div>
                  )}
                  <button
                    type="button"
                    data-active={on}
                    onMouseMove={() => setActive(position)}
                    onClick={() => choose(action)}
                    className={`flex w-full items-center gap-2.5 px-4 py-2 text-left ${
                      on ? "bg-ink-200/70 text-ink-900" : "text-ink-700"
                    }`}
                  >
                    <span className="min-w-0 flex-1 truncate">{action.label}</span>
                    {action.note && (
                      <span className="tabular shrink-0 text-xs text-ink-500">{action.note}</span>
                    )}
                    {on && <CornerDownLeft className="h-3 w-3 shrink-0 text-ink-500" />}
                  </button>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}

/**
 * Bind ⌘K / Ctrl-K.
 *
 * On the window rather than on a container, so it works from anywhere —
 * including inside the grid's cells and the inspector's fields. Opening over a
 * half-written correction is safe: the console is an overlay and the draft is
 * held in the pane's own state, so dismissing it puts the caret back.
 */
export function useCommandKey(onOpen: () => void) {
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key.toLowerCase() !== "k" || !(event.metaKey || event.ctrlKey)) return;
      event.preventDefault();
      onOpen();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onOpen]);
}

/**
 * The standing set of commands for a workspace.
 *
 * Built here rather than inside the console so the console stays a list
 * renderer, and so the caller keeps the one thing it cannot delegate: which of
 * these the current user is actually allowed to do.
 */
export function workspaceActions({
  screen,
  onScreen,
  engagements,
  current,
  onSwitch,
  onClose,
  onChangePassword,
}: {
  screen: Screen;
  onScreen: (screen: Screen) => void;
  engagements: Engagement[];
  current: Engagement;
  onSwitch: (engagement: Engagement) => void;
  onClose: () => void;
  onChangePassword?: () => void;
}): Action[] {
  const modules: { screen: Screen; label: string; keywords: string }[] = [
    { screen: "compilation", label: "Statement compilation", keywords: "trial balance grid pack" },
    { screen: "working-files", label: "Working files", keywords: "documents evidence upload" },
    { screen: "bank", label: "Bank reconciliation", keywords: "statement matching" },
    { screen: "three-way", label: "Three-way match", keywords: "purchase order grn invoice" },
    { screen: "tax", label: "Tax review", keywords: "sales income withholding fbr" },
    { screen: "journals", label: "Journal tests", keywords: "benford anomaly weekend" },
    { screen: "team", label: "Team", keywords: "colleagues roles partner" },
  ];

  return [
    ...modules
      .filter((module) => module.screen !== screen)
      .map<Action>((module) => ({
        id: `go:${module.screen}`,
        label: module.label,
        group: "Go to",
        keywords: module.keywords,
        run: () => onScreen(module.screen),
      })),

    ...engagements
      .filter((item) => item.id !== current.id)
      .slice(0, 8)
      .map<Action>((item) => ({
        id: `open:${item.id}`,
        label: item.client_name,
        group: "Open engagement",
        keywords: item.period_label,
        note: item.period_label,
        run: () => onSwitch(item),
      })),

    ...(onChangePassword
      ? [
          {
            id: "password",
            label: "Change your password",
            group: "This machine",
            run: onChangePassword,
          } satisfies Action,
        ]
      : []),
    {
      id: "close",
      label: "Close this engagement",
      group: "This machine",
      keywords: "back list leave",
      run: onClose,
    },
  ];
}

/** Theme commands, split out because they need the theme hook. */
export function useThemeActions(): Action[] {
  const { theme, setTheme } = useTheme();
  return [
    { id: "theme:light", label: "Light", value: "light" as const },
    { id: "theme:dark", label: "Dark", value: "dark" as const },
    { id: "theme:system", label: "Follow the system", value: "system" as const },
  ]
    .filter((option) => option.value !== theme)
    .map<Action>((option) => ({
      id: option.id,
      label: option.label,
      group: "Appearance",
      keywords: "theme colour dark light",
      run: () => setTheme(option.value),
    }));
}
