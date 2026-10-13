import { useState } from "react";
import { Eye, EyeOff } from "lucide-react";

import { ApiError, api, setToken } from "../lib/api";
import type { Health, Me } from "../lib/types";
import { AuthAside } from "../components/AuthAside";
import { Logomark, Wordmark } from "../components/Brand";
import { ThemeToggle } from "../components/ThemeToggle";
import { Button, Eyebrow, Field, Grain, Input, Notice, Problem, Rail, Roll } from "../components/ui";

interface Props {
  health: Health | null;
  onSignedIn: (user: Me) => void;
}

/**
 * One step of the entrance.
 *
 * The form is the thing the visitor came to use, so it leads: its first line
 * is already arriving while the panel beside it is still assembling. Reversing
 * that -- panel first, form last -- makes someone who only wants to sign in
 * wait for an illustration.
 */
function step(index: number): React.CSSProperties {
  return { "--enter-delay": `${60 + index * 70}ms` } as React.CSSProperties;
}

export function SignIn({ health, onSignedIn }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // A first sign-in with a one-time password lands here instead of the
  // workspace: the account is not usable until the password is replaced.
  const [mustChange, setMustChange] = useState<Me | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const issued = await api.signIn(email.trim(), password);
      setToken(issued.token);
      if (issued.must_change_password) {
        setMustChange(issued.user);
      } else {
        onSignedIn(issued.user);
      }
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
    } finally {
      setBusy(false);
    }
  }

  if (mustChange) {
    return (
      <ChangePassword
        currentPassword={password}
        onDone={() => onSignedIn(mustChange)}
        reason="This account was issued a one-time password. Choose your own before continuing."
      />
    );
  }

  return (
    <Centre health={health}>
      <form onSubmit={submit} noValidate>
        {/* The visible heading is a statement, in the register the site uses.
            The screen still has to say what it is for, though, so the page's
            own heading stays -- named, in the accessibility tree, and out of
            the way of the design. */}
        <h1 className="sr-only">Sign in</h1>

        <div className="enter" style={step(0)}>
          <Eyebrow>{health?.licensed_to ? health.licensed_to : "Local installation"}</Eyebrow>
          <h2 className="display display--sm mt-3 text-ink-900">
            The ledger stays <em>on this machine.</em>
          </h2>
        </div>
        <p className="enter mt-3 text-ink-600" style={step(1)}>
          Sign in to continue. Your session is held in this window and nowhere
          else — there is no directory to authenticate against and no server
          holding your figures.
        </p>

        <div className="enter mt-6 space-y-3.5" style={step(2)}>
          <Field label="Email">
            <Input
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              autoFocus
              required
              autoComplete="username"
              placeholder="you@firm.pk"
              invalid={Boolean(error)}
            />
          </Field>
          <Field label="Password">
            <Secret
              value={password}
              onChange={setPassword}
              autoComplete="current-password"
              invalid={Boolean(error)}
            />
          </Field>
        </div>

        {error && <div className="mt-4">{<Problem>{error}</Problem>}</div>}

        <div className="enter mt-6" style={step(3)}>
          <Button
            type="submit"
            primary
            loading={busy}
            disabled={!email.trim() || !password}
            className="h-9 w-full"
          >
            {busy ? "Signing in…" : <Roll>Sign in</Roll>}
          </Button>
        </div>

        <p className="enter mt-6 border-t border-ink-200 pt-4 text-xs text-ink-500" style={step(4)}>
          No account? An administrator creates one for you. If this is a new
          installation, run <code className="tabular text-ink-500">ledgeriq bootstrap</code> once.
        </p>
      </form>
    </Centre>
  );
}

export function ChangePassword({
  currentPassword = "",
  reason,
  onDone,
  onCancel,
}: {
  currentPassword?: string;
  reason?: string;
  onDone: () => void;
  onCancel?: () => void;
}) {
  const [current, setCurrent] = useState(currentPassword);
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const mismatch = again.length > 0 && next !== again;
  const strength = measure(next);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (mismatch || busy) return;
    setBusy(true);
    setError("");
    try {
      await api.changePassword(current, next);
      onDone();
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Centre health={null}>
      <form onSubmit={submit} noValidate>
        <h2 className="font-serif text-2xl font-semibold tracking-[-0.022em] text-ink-900">Choose a password</h2>
        {reason && <p className="mt-1.5 text-ink-500">{reason}</p>}

        <div className="mt-6 space-y-3.5">
          {!currentPassword && (
            <Field label="Current password">
              <Secret value={current} onChange={setCurrent} autoComplete="current-password" />
            </Field>
          )}
          <Field
            label="New password"
            hint="At least 12 characters. A short phrase is stronger than a mangled word."
          >
            <Secret value={next} onChange={setNext} autoComplete="new-password" autoFocus />
          </Field>

          {next.length > 0 && <Strength strength={strength} />}

          <Field label="New password again" error={mismatch ? "Those two do not match." : undefined}>
            <Secret
              value={again}
              onChange={setAgain}
              autoComplete="new-password"
              invalid={mismatch}
            />
          </Field>
        </div>

        {error && <div className="mt-4">{<Problem>{error}</Problem>}</div>}

        <div className="mt-6 flex gap-2">
          <Button
            type="submit"
            primary
            loading={busy}
            disabled={!next || mismatch}
            className="h-9 flex-1"
          >
            {busy ? "Saving…" : "Set password"}
          </Button>
          {onCancel && (
            <Button onClick={onCancel} className="h-9">
              Cancel
            </Button>
          )}
        </div>

        <p className="mt-6 border-t border-ink-200 pt-4 text-xs text-ink-500">
          Changing your password signs you out everywhere else.
        </p>
      </form>
    </Centre>
  );
}

/**
 * A password field with a reveal.
 *
 * The toggle is labelled "characters" rather than "password" on purpose: an
 * `aria-label` containing the word would collide with the field's own label
 * whenever anything queries the form by accessible name.
 */
function Secret({
  value,
  onChange,
  autoComplete,
  autoFocus,
  invalid,
}: {
  value: string;
  onChange: (value: string) => void;
  autoComplete: string;
  autoFocus?: boolean;
  invalid?: boolean;
}) {
  const [shown, setShown] = useState(false);

  return (
    <span className="relative block">
      <Input
        type={shown ? "text" : "password"}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        required
        autoFocus={autoFocus}
        autoComplete={autoComplete}
        invalid={invalid}
        className="h-9 pr-9"
      />
      <button
        type="button"
        // Not in the tab order: a keyboard user tabbing from the password
        // field wants the submit button, not a display option.
        tabIndex={-1}
        onClick={() => setShown((current) => !current)}
        aria-label={shown ? "Hide characters" : "Show characters"}
        title={shown ? "Hide characters" : "Show characters"}
        className="absolute top-1 right-0 flex h-9 w-9 items-center justify-center rounded-md text-ink-500 transition-colors hover:text-ink-700"
      >
        {shown ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
      </button>
    </span>
  );
}

/**
 * A hint, not a gate.
 *
 * The backend owns the actual policy; repeating its rules here would mean two
 * places to change when the policy does. This only reflects length and variety,
 * which is what a person can act on while typing.
 */
function measure(value: string): { score: 0 | 1 | 2 | 3; label: string } {
  if (value.length === 0) return { score: 0, label: "" };
  const classes = [/[a-z]/, /[A-Z]/, /\d/, /[^\w\s]/, /\s/].filter((test) =>
    test.test(value),
  ).length;
  if (value.length < 12) return { score: 1, label: `${12 - value.length} more to go` };
  if (value.length >= 20 || classes >= 3) return { score: 3, label: "Strong" };
  return { score: 2, label: "Acceptable" };
}

function Strength({ strength }: { strength: { score: 0 | 1 | 2 | 3; label: string } }) {
  const tone = ["bg-ink-300", "bg-flagged", "bg-caution", "bg-validated"][strength.score];
  const text = ["text-ink-500", "text-flagged-ink", "text-caution-ink", "text-validated-ink"][strength.score];

  return (
    <div className="flex items-center gap-2">
      <div className="flex h-1 flex-1 gap-1">
        {[1, 2, 3].map((step) => (
          <span
            key={step}
            className={`h-1 flex-1 rounded-full transition-colors duration-200 ${
              step <= strength.score ? tone : "bg-ink-200"
            }`}
          />
        ))}
      </div>
      <span className={`w-28 text-right text-xs ${text}`}>{strength.label}</span>
    </div>
  );
}

/**
 * The two-column frame.
 *
 * Asymmetric rather than a centred card: the form sits on a column of its own
 * and the panel carries the explanation, which is the arrangement every tool
 * that is opened on a shared office machine ends up at.
 */
/**
 * The front of house.
 *
 * This is the one screen in the product that is looked at before it is worked
 * in, so it carries the web property's register in full: the instrument ground,
 * a vertical telemetry rail down each edge, a film of grain, and the licence
 * stated in mono as a fact about the machine rather than a badge.
 */
function Centre({ health, children }: { health: Health | null; children: React.ReactNode }) {
  return (
    <div className="plate relative grid h-full grid-cols-1 overflow-hidden bg-ink-100 lg:grid-cols-[1fr_minmax(30rem,44%)]">
      <Grain />
      <Rail side="left">LedgerIQ · Fifth Schedule · Co. Act 2017</Rail>
      <Rail side="right">
        {health ? `Taxonomy ${health.taxonomy_version} · Rates ${health.rate_version}` : "Backend offline"}
      </Rail>

      <AuthAside />

      <div className="relative flex min-h-0 flex-col overflow-auto">
        <div className="flex items-center justify-between px-6 pt-5 lg:px-12">
          <span className="flex items-center gap-2 lg:invisible">
            <Logomark className="h-5 w-5" />
            <Wordmark className="text-sm text-ink-900" />
          </span>
          <ThemeToggle />
        </div>

        <div className="flex min-h-0 flex-1 items-center justify-center px-6 py-10 lg:px-12">
          <div className="w-full max-w-[24rem]">
            {health && !health.licensed && (
              <div className="mb-5">
                <Notice>
                  This installation is not licensed. It will still run; contact your
                  supplier for a licence file.
                </Notice>
              </div>
            )}
            {health?.licence_warning && health.licensed && (
              <div className="mb-5">
                <Notice>{health.licence_warning}</Notice>
              </div>
            )}
            {!health && (
              <div className="mb-5">
                <Problem>
                  The backend is not responding. Start it, then reload this window.
                </Problem>
              </div>
            )}

            {children}
          </div>
        </div>

        {health && (
          <p className="tabular px-6 pb-5 text-center text-2xs tracking-[0.18em] text-ink-500 uppercase lg:px-12">
            v{health.version} · taxonomy {health.taxonomy_version} · rates {health.rate_version}
            {health.gpu ? ` · ${health.gpu.replace(/^NVIDIA\s+GeForce\s+/i, "")}` : " · CPU only"}
          </p>
        )}
      </div>
    </div>
  );
}
