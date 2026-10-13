import { ChevronDown, HelpCircle, KeyRound, LogOut, Search, Table2, Users } from "lucide-react";

import { useSession } from "../lib/session";
import { money } from "../lib/format";
import { useTheme } from "../lib/theme";
import type { Engagement, TrialBalance } from "../lib/types";
import type { Screen } from "../views/Workspace";
import { Brand } from "./Brand";
import { Menu, MenuItem, MenuLabel, MenuSeparator } from "./ui";

/**
 * The modules, in the order and under the names the prototype gives them.
 *
 * The module number is part of the label rather than a tooltip. This is a
 * final-year project whose specification is written in modules, and a reviewer
 * holding that document wants to see M4 on the screen that implements M4
 * without hovering to find it.
 */
const SCREENS: { key: Screen; label: string; module: string; hint: string }[] = [
  // Six, matching the prototype. Team is not here: it is not a module, it is
  // read once when an engagement is set up, and adding a seventh item is what
  // pushed Audit analytics off the end of the bar at 1440px. It lives in the
  // engagement menu instead.
  {
    key: "working-files",
    label: "Ingest & scan",
    module: "M7",
    hint: "Read documents into the engagement",
  },
  {
    key: "compilation",
    label: "Statements",
    module: "M1·2·3",
    hint: "Trial balance, adjustments, statements",
  },
  { key: "bank", label: "Bank reconciliation", module: "M4", hint: "Bank against cash book" },
  { key: "tax", label: "Tax & WHT", module: "M5", hint: "Withholding and sales tax" },
  { key: "three-way", label: "3-way match", module: "M6", hint: "Order, receipt, invoice" },
  { key: "journals", label: "Audit analytics", module: "M8", hint: "Analytical procedures" },
];

/**
 * The workspace chrome: one 48px rule carrying everything.
 *
 * This used to be two rows -- a title bar over a tab strip -- and carried the
 * `.plate` dark scope. The prototype collapses both into a single white bar,
 * which is the change that buys back the vertical space the three panes below
 * actually want.
 */
export function TopBar({
  engagement,
  engagements,
  trialBalance,
  screen,
  onScreen,
  onSwitch,
  onClose,
  onChangePassword,
  onGuide,
}: {
  engagement: Engagement;
  engagements: Engagement[];
  trialBalance: TrialBalance | null;
  screen: Screen;
  onScreen: (screen: Screen) => void;
  onSwitch: (engagement: Engagement) => void;
  onClose: () => void;
  onChangePassword?: () => void;
  onGuide?: () => void;
}) {
  const { health } = useSession();

  return (
    <header className="shrink-0 border-b border-ink-200 bg-surface">
      <div className="flex h-12 items-center gap-3 px-3.5">
        <Brand />

        <Switcher
          engagement={engagement}
          engagements={engagements}
          onSwitch={onSwitch}
          onClose={onClose}
          onScreen={onScreen}
          onChangePassword={onChangePassword}
        />

        <nav
          className="flex min-w-0 items-center overflow-x-auto"
          aria-label="Engagement"
        >
          {SCREENS.map((item) => {
            const active = screen === item.key;
            return (
              <button
                key={item.key}
                onClick={() => onScreen(item.key)}
                title={item.hint}
                aria-current={active ? "page" : undefined}
                // The active tab is a wash on paper and a solid fill on
                // basalt, which is not an inconsistency: `--brand` is a deep
                // forest in the light theme, and a deep forest filling a small
                // pill on warm paper reads as a black block rather than as an
                // accent. Dark keeps the fill, where jade is light enough to
                // be a colour. Both states carry `aria-current`, so the
                // affordance never rests on the fill alone.
                className={`flex h-7 shrink-0 items-center gap-1.5 rounded-md px-2 whitespace-nowrap transition-colors duration-100 ${
                  active
                    ? "bg-brand/[0.16] font-medium text-brand ring-1 ring-brand/35 ring-inset dark:bg-brand dark:text-brand-ink dark:ring-0"
                    : "text-ink-600 hover:bg-ink-100 hover:text-ink-900"
                }`}
              >
                {item.label}
                {item.module && (
                  <span
                    className={`text-2xs ${active ? "text-brand/70 dark:text-brand-ink/65" : "text-ink-500"}`}
                    aria-hidden="true"
                  >
                    {item.module}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="ml-auto flex shrink-0 items-center gap-2">
          {onGuide && (
            <button
              type="button"
              onClick={onGuide}
              title="How LedgerIQ works"
              aria-label="How LedgerIQ works"
              className="grid h-7 w-7 shrink-0 place-items-center rounded-full border border-ink-200 bg-ink-100 text-ink-500 transition-colors duration-150 hover:border-champagne/40 hover:text-ink-800"
            >
              <HelpCircle className="h-3.5 w-3.5" />
            </button>
          )}
          <Console />
          <Telemetry />
          <Parity trialBalance={trialBalance} />
        </div>
      </div>

      {/* A slim rule rather than a filled banner. It has to be permanent, and a
          permanent full-width block of caution colour is either alarming on day
          one or invisible by day three. */}
      {health && !health.licensed && (
        <p className="flex items-center gap-2 border-t border-caution/25 bg-caution-wash px-3 py-1 text-xs text-ink-700">
          <span className="inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-caution" />
          Not licensed — {health.licence_warning || "contact your supplier."}
        </p>
      )}
    </header>
  );
}

/**
 * Where the command console lives, said out loud.
 *
 * A shortcut nobody is told about is not a feature. This is a label rather
 * than a button on purpose -- pressing it opens the same thing the key opens,
 * but the point of it being here is that a reviewer learns the key exists and
 * stops reaching for the mouse.
 */
function Console() {
  return (
    <button
      type="button"
      onClick={() =>
        window.dispatchEvent(
          new KeyboardEvent("keydown", { key: "k", ctrlKey: true, bubbles: true }),
        )
      }
      title="Open the command console"
      className="hidden h-7 shrink-0 items-center gap-1.5 rounded-full border border-ink-200 bg-ink-100 px-2.5 text-ink-500 transition-colors duration-150 hover:border-champagne/40 hover:text-ink-800 lg:flex"
    >
      <Search className="h-3 w-3" />
      <kbd className="tabular text-2xs">Ctrl K</kbd>
    </button>
  );
}

/**
 * The engagement, and everything that is about this session rather than about
 * this screen.
 *
 * The prototype draws a chevron here, and the obvious thing behind a chevron
 * on the engagement name is the list of other engagements -- so that is what
 * opens first. Leaving the engagement, the password and the theme follow it
 * because they have nowhere better to be: the bar is full, and each is used
 * once a session at most.
 */
function Switcher({
  engagement,
  engagements,
  onSwitch,
  onClose,
  onScreen,
  onChangePassword,
}: {
  engagement: Engagement;
  engagements: Engagement[];
  onSwitch: (engagement: Engagement) => void;
  onClose: () => void;
  onScreen: (screen: Screen) => void;
  onChangePassword?: () => void;
}) {
  const { user, signOut } = useSession();
  const { theme, setTheme } = useTheme();

  // The list arrives separately from the open engagement, so on a cold start
  // the current one may not be in it yet.
  const others = engagements.filter((item) => item.id !== engagement.id);

  return (
    <Menu
      label="Engagement and account"
      trigger={(open) => (
        <span
          className={`flex h-7 max-w-[13rem] items-center gap-1.5 rounded-md border px-2.5 transition-colors duration-100 ${
            open
              ? "border-ink-300 bg-ink-100"
              : "border-ink-200 bg-ink-100 hover:border-ink-300"
          }`}
        >
          <span className="truncate font-semibold text-ink-900">{engagement.client_name}</span>
          {/* The period never truncates. "FY..." identifies nothing, and the
              year is half of what names an engagement. */}
          <span className="shrink-0 text-ink-500">{engagement.period_label}</span>
          {engagement.is_finalised && (
            <span
              className="inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-validated"
              title="Finalised"
            />
          )}
          <ChevronDown className="h-3 w-3 shrink-0 text-ink-500" />
        </span>
      )}
    >
      {(close) => (
        <>
          {others.length > 0 && (
            <>
              <MenuLabel>Switch engagement</MenuLabel>
              {others.slice(0, 8).map((item) => (
                <MenuItem
                  key={item.id}
                  icon={<Table2 className="h-3.5 w-3.5" />}
                  onClick={() => {
                    close();
                    onSwitch(item);
                  }}
                >
                  {item.client_name} — {item.period_label}
                </MenuItem>
              ))}
              <MenuSeparator />
            </>
          )}

          <MenuItem
            icon={<Users className="h-3.5 w-3.5" />}
            onClick={() => {
              close();
              onScreen("team");
            }}
          >
            Team
          </MenuItem>
          <MenuItem
            onClick={() => {
              close();
              onClose();
            }}
          >
            All engagements…
          </MenuItem>
          {onChangePassword && (
            <MenuItem
              icon={<KeyRound className="h-3.5 w-3.5" />}
              onClick={() => {
                close();
                onChangePassword();
              }}
            >
              Change password
            </MenuItem>
          )}

          <MenuSeparator />
          <MenuLabel>Theme</MenuLabel>
          {(["light", "system", "dark"] as const).map((option) => (
            <MenuItem
              key={option}
              selected={theme === option}
              onClick={() => setTheme(option)}
            >
              {option === "system" ? "Follow the system" : option === "light" ? "Light" : "Dark"}
            </MenuItem>
          ))}

          <MenuSeparator />
          <MenuItem danger icon={<LogOut className="h-3.5 w-3.5" />} onClick={signOut}>
            Sign out
            <span className="sr-only"> ({user.email})</span>
          </MenuItem>
        </>
      )}
    </Menu>
  );
}

/**
 * Debits against credits, at all times.
 *
 * The one figure on screen that decides whether anything else on screen can be
 * trusted, so it gets the strongest treatment in the chrome and is never
 * abbreviated away at narrow widths.
 */
function Parity({ trialBalance }: { trialBalance: TrialBalance | null }) {
  if (!trialBalance) {
    return (
      <span className="hidden h-7 items-center rounded-full border border-ink-200 bg-ink-100 px-2.5 text-ink-500 lg:flex">
        no balance
      </span>
    );
  }

  const delta = trialBalance.parity_delta;
  const balanced = delta !== null && Number(delta) === 0;

  return (
    <span
      className={`flex h-7 shrink-0 items-center gap-1.5 rounded-full border px-2.5 font-medium ${
        balanced
          ? "border-validated/30 bg-validated-wash text-validated-ink"
          : "border-flagged/30 bg-flagged-wash text-flagged-ink"
      }`}
      title={
        balanced
          ? "Every postable balance sums to nil"
          : "The trial balance does not balance by this much"
      }
    >
      <span
        className={`inline-block h-1.5 w-1.5 rounded-full ${
          balanced ? "bg-validated" : "bg-flagged"
        }`}
      />
      {balanced ? "Debits ≡ Credits" : <span className="tabular">Δ {money(delta)}</span>}
    </span>
  );
}

/**
 * What the machine has, since the machine is the whole product.
 *
 * Free VRAM matters more than total: the desktop shell and the browser process
 * have already taken their share before the model asks for any.
 */
function Telemetry() {
  const { health } = useSession();

  if (!health) {
    return (
      <span className="flex h-7 shrink-0 items-center gap-1.5 rounded-full border border-flagged/30 bg-flagged-wash px-2.5 text-flagged-ink">
        <span className="inline-block h-1.5 w-1.5 rounded-full bg-flagged" />
        backend unreachable
      </span>
    );
  }

  const vram =
    health.vram_free_mb !== null && health.vram_total_mb !== null
      ? `${(health.vram_free_mb / 1024).toFixed(1)} GB free`
      : null;

  // "NVIDIA GeForce RTX 3050 Laptop GPU" is 34 characters of which four carry
  // the information, and at 1440px those thirty characters push the last module
  // off the end of the nav. The vendor and the form factor are dropped; the
  // full string stays in the tooltip.
  const gpu = health.gpu
    ? health.gpu
        .replace(/^NVIDIA\s+GeForce\s+/i, "")
        .replace(/^AMD\s+Radeon\s+/i, "")
        .replace(/^Intel\(R\)\s+/i, "")
        .replace(/\s+Laptop GPU$/i, "")
        .trim()
    : null;

  return (
    <span
      className="hidden h-7 shrink-0 items-center gap-1.5 rounded-full border border-ink-200 bg-ink-100 px-2.5 text-ink-700 xl:flex"
      title={`${health.gpu ?? "CPU only"} · ${vram ?? "no GPU detected"} · nothing leaves this machine`}
    >
      <span
        className={`inline-block h-1.5 w-1.5 rounded-full ${
          gpu ? "phosphor bg-validated text-validated" : "bg-ink-400"
        }`}
      />
      <span className="tabular">{gpu ?? "CPU only"}</span>
      {vram && (
        <span className="hidden items-center gap-1.5 2xl:flex">
          {/* A separator, not content. Hidden from the reader so it is not
              announced, and exempt from contrast for the same reason. */}
          <span className="text-ink-400" aria-hidden="true">
            ·
          </span>
          <span className="tabular">{vram}</span>
        </span>
      )}
    </span>
  );
}
