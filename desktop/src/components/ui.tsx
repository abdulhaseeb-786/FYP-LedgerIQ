import type { ButtonHTMLAttributes, CSSProperties, ReactNode } from "react";
import { Fragment, useEffect, useId, useRef, useState } from "react";

import { useCounter } from "../lib/counter";
import plate from "../assets/ledger-wide.webp";

/**
 * The handful of shapes the whole interface is built from.
 *
 * Deliberately small. A dense working tool wants five components used
 * consistently far more than it wants forty used once each, and every one here
 * exists because the same markup appeared in three views.
 *
 * Everything is written against the `ink` ramp and the four status tokens, so
 * nothing in this file knows which theme it is rendering into.
 */

/* --- The display register ---------------------------------------------------
   Shared with the web property. These belong on the screens a person looks at
   -- sign in, the engagement list, an empty state -- and deliberately not in
   the working panes, where the job is density rather than voice. */

/**
 * A film of static over everything.
 *
 * Held still rather than animated: grain that moves is a effect, grain that
 * sits there is a material. At 3.5% nobody will name it and every flat fill
 * behind it stops looking like a swatch.
 */
export function Grain() {
  return <div className="grain" aria-hidden="true" />;
}

/**
 * The bracketed mono label the site uses above every heading.
 *
 * The brackets are drawn rather than typed so they cannot be selected, copied
 * into a search box, or read aloud by a screen reader as punctuation.
 */
export function Eyebrow({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <p
      className={`tabular flex items-center gap-1.5 text-2xs tracking-[0.22em] text-ink-500 uppercase ${className}`}
    >
      <span aria-hidden="true" className="opacity-50">
        [
      </span>
      {children}
      <span aria-hidden="true" className="opacity-50">
        ]
      </span>
    </p>
  );
}

/** A line of the vertical telemetry that frames a display screen. */
export function Rail({ side, children }: { side: "left" | "right"; children: ReactNode }) {
  return (
    <div className={`rail rail--${side} text-ink-500`} aria-hidden="true">
      {children}
    </div>
  );
}

/**
 * A label that rolls to a second copy of itself on hover.
 *
 * Both copies carry the same words, so the effect is motion rather than a
 * message that changes under the pointer -- and the accessible name is the
 * first copy alone, because the second is marked away from the reader.
 */
export function Roll({ children }: { children: string }) {
  return (
    <span className="roll">
      <span>{children}</span>
      <span aria-hidden="true">{children}</span>
    </span>
  );
}

/**
 * A line set word by word.
 *
 * Each word rises from behind its own edge, a beat after the one before it, so
 * the heading reads as type being set rather than as a block fading in. The
 * words are separate elements but the spaces between them are real text
 * nodes, so the line is still one string to anyone reading it aloud or
 * selecting it.
 *
 * Kept to headings. Running this over a paragraph produces a wall of staggered
 * words that has to be waited out before it can be read.
 */
export function Rising({
  children,
  from = 0,
  step = 70,
}: {
  children: string;
  /** Milliseconds before the first word moves. */
  from?: number;
  /** Milliseconds between one word and the next. */
  step?: number;
}) {
  const words = children.split(" ");
  return (
    <>
      {words.map((word, index) => (
        <Fragment key={`${word}-${index}`}>
          <span
            className="rising"
            style={{ "--enter-delay": `${from + index * step}ms` } as CSSProperties}
          >
            <span>{word}</span>
          </span>
          {index < words.length - 1 ? " " : null}
        </Fragment>
      ))}
    </>
  );
}

/* --- Chrome ---------------------------------------------------------------- */

/**
 * The bar that names a pane.
 *
 * Sentence case at body size rather than the small caps this used to be. The
 * prototype sets every pane title as a plain semibold line and hangs its
 * metadata at the far right of the same rule -- so the title reads as a title
 * and the file name, row number or timing reads as an annotation on it, which
 * is what those strings actually are.
 */
export function PaneHeader({
  title,
  subtitle,
  children,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="flex h-[33px] shrink-0 items-center gap-3 border-b border-ink-200 bg-surface px-3">
      <h2 className="shrink-0 font-semibold text-ink-900">{title}</h2>
      <div className="ml-auto flex min-w-0 items-center gap-2">
        {subtitle && <span className="truncate text-ink-500">{subtitle}</span>}
        {children}
      </div>
    </div>
  );
}

/**
 * The tab strip that stands in for a pane header where one pane holds several
 * views of the same figures. The prototype underlines the active tab against
 * the pane's own bottom rule rather than filling it, so the strip reads as
 * part of the pane rather than as a control sitting on top of it.
 */
export function PaneTabs<T extends string>({
  value,
  options,
  onChange,
  label,
  children,
}: {
  value: T;
  options: { value: T; label: ReactNode; title?: string }[];
  onChange: (value: T) => void;
  label: string;
  children?: ReactNode;
}) {
  return (
    <div className="flex h-[33px] shrink-0 items-center gap-1 border-b border-ink-200 bg-surface px-3">
      <div role="tablist" aria-label={label} className="flex min-w-0 items-center gap-1">
        {options.map((option) => {
          const active = option.value === value;
          return (
            <button
              key={option.value}
              type="button"
              role="tab"
              aria-selected={active}
              title={option.title}
              onClick={() => onChange(option.value)}
              // The underline is drawn on the element's own bottom edge and
              // pulled down a pixel so it sits *on* the pane rule rather than
              // above it, which is what makes the tab look cut out of the bar.
              className={`-mb-px shrink-0 border-b-2 px-1.5 pt-1.5 pb-[7px] whitespace-nowrap transition-colors duration-100 ${
                active
                  ? "border-ink-900 font-semibold text-ink-900"
                  : "border-transparent text-ink-500 hover:text-ink-800"
              }`}
            >
              {option.label}
            </button>
          );
        })}
      </div>
      {children && <div className="ml-auto flex items-center gap-2">{children}</div>}
    </div>
  );
}

/**
 * The heading that opens a full-width module screen.
 *
 * The rule underneath is hairline and stops at the text rather than running the
 * full width, which is the difference between a heading and a divider.
 */
export function ScreenHeading({
  title,
  children,
  actions,
}: {
  title: string;
  children?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex items-start gap-4 pb-5">
      <div className="min-w-0 flex-1">
        <h3 className="font-serif text-xl font-semibold tracking-[-0.02em] text-ink-900">{title}</h3>
        {children && <p className="mt-1 max-w-2xl text-ink-500">{children}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2 pt-1">{actions}</div>}
    </header>
  );
}

/** A bordered container. The one box shape in the product. */
export function Card({
  children,
  className = "",
  inset,
}: {
  children: ReactNode;
  className?: string;
  inset?: boolean;
}) {
  return (
    <div
      className={`rounded-lg border border-ink-200 bg-surface shadow-[var(--shadow-sink)] ${
        inset ? "p-4" : ""
      } ${className}`}
    >
      {children}
    </div>
  );
}

export function CardHeader({ title, children }: { title: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex items-center gap-3 border-b border-ink-200 px-4 py-2.5">
      <h4 className="font-semibold text-ink-800">{title}</h4>
      <div className="ml-auto flex items-center gap-2">{children}</div>
    </div>
  );
}

/* --- Controls -------------------------------------------------------------- */

type ButtonProps = {
  children: ReactNode;
  onClick?: () => void;
  disabled?: boolean;
  /** Filled. One per view at most: two primaries is no primary. */
  primary?: boolean;
  danger?: boolean;
  /** No border until hovered. For actions that sit in a row of text. */
  ghost?: boolean;
  small?: boolean;
  title?: string;
  type?: "button" | "submit";
  icon?: ReactNode;
  loading?: boolean;
  className?: string;
} & Pick<ButtonHTMLAttributes<HTMLButtonElement>, "aria-label" | "aria-pressed" | "autoFocus">;

export function Button({
  children,
  onClick,
  disabled,
  primary,
  danger,
  ghost,
  small,
  title,
  type = "button",
  icon,
  loading,
  className = "",
  ...rest
}: ButtonProps) {
  // The filled button carries a one-pixel light edge along its top. It is the
  // oldest trick there is for making a control look struck rather than
  // printed, and it is why Raycast's buttons read as physical keys.
  const tone = danger
    ? "border-flagged/35 text-flagged-ink hover:border-flagged/60 hover:bg-flagged-wash active:bg-flagged/20"
    : primary
      ? "border-brand bg-brand text-brand-ink shadow-[var(--shadow-sink),inset_0_1px_0_oklch(1_0_0_/_0.14)] hover:border-brand-hover hover:bg-brand-hover"
      : ghost
        ? "border-transparent text-ink-600 hover:border-ink-200 hover:bg-ink-50 hover:text-ink-900"
        : "border-ink-200 bg-surface text-ink-800 shadow-[var(--shadow-sink)] hover:border-ink-300 hover:bg-ink-50 active:bg-ink-100";

  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled || loading}
      title={title}
      className={`focus-inset inline-flex shrink-0 items-center justify-center gap-1.5 rounded-md border font-medium whitespace-nowrap transition-[background-color,border-color,color,box-shadow] duration-100 ease-[var(--ease-out-quick)] select-none active:translate-y-px disabled:pointer-events-none disabled:opacity-40 disabled:shadow-none ${
        small ? "h-6 px-2 text-xs" : "h-7 px-2.5"
      } ${tone} ${className}`}
      {...rest}
    >
      {loading ? <Spinner bare /> : icon}
      {children}
    </button>
  );
}

/** A square button that is only an icon. Always needs a label for the reader. */
export function IconButton({
  children,
  label,
  onClick,
  disabled,
  active,
  className = "",
}: {
  children: ReactNode;
  label: string;
  onClick?: () => void;
  disabled?: boolean;
  active?: boolean;
  className?: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={label}
      aria-label={label}
      aria-pressed={active}
      className={`inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border transition-[background-color,border-color,color] duration-100 ease-[var(--ease-out-quick)] disabled:pointer-events-none disabled:opacity-40 ${
        active
          ? "border-ink-300 bg-ink-100 text-ink-900"
          : "border-transparent text-ink-500 hover:bg-ink-100 hover:text-ink-900"
      } ${className}`}
    >
      {children}
    </button>
  );
}

/**
 * A menu hung off a trigger.
 *
 * The prototype's top bar is full: brand, engagement, six modules and two
 * status pills, with nothing left over. The affordances it does not draw but
 * the product still needs -- leaving the engagement, changing a password, the
 * theme, signing out -- collect here rather than being wedged into the row and
 * pushing the modules off the end at 1280px.
 *
 * Dismissal is handled on `pointerdown` rather than `click` so that pressing
 * on a control outside the menu both closes it and actuates that control, and
 * on `focusin` so tabbing out closes it too.
 */
export function Menu({
  label,
  trigger,
  children,
  align = "left",
}: {
  label: string;
  trigger: (open: boolean) => ReactNode;
  children: (close: () => void) => ReactNode;
  align?: "left" | "right";
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;

    const dismiss = (event: Event) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        // Send focus back to the trigger, or it lands on <body> and the next
        // Tab restarts from the top of the document.
        root.current?.querySelector("button")?.focus();
      }
    };

    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("focusin", dismiss);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("focusin", dismiss);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={root} className="relative shrink-0">
      <button
        type="button"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        {trigger(open)}
      </button>
      {open && (
        <div
          role="menu"
          className={`animate-rise absolute top-[calc(100%+4px)] z-50 min-w-56 rounded-lg border border-ink-200 bg-raised p-1 shadow-[var(--shadow-float)] ${
            align === "right" ? "right-0" : "left-0"
          }`}
        >
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  );
}

export function MenuItem({
  children,
  onClick,
  icon,
  danger,
  selected,
}: {
  children: ReactNode;
  onClick?: () => void;
  icon?: ReactNode;
  danger?: boolean;
  selected?: boolean;
}) {
  return (
    <button
      type="button"
      role="menuitem"
      onClick={onClick}
      className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left transition-colors duration-100 ${
        danger
          ? "text-flagged-ink hover:bg-flagged-wash"
          : "text-ink-800 hover:bg-ink-100 hover:text-ink-900"
      }`}
    >
      {icon && <span className="shrink-0 text-ink-500">{icon}</span>}
      <span className="min-w-0 flex-1 truncate">{children}</span>
      {selected && <CheckGlyph />}
    </button>
  );
}

export function MenuLabel({ children }: { children: ReactNode }) {
  return <p className="px-2 pt-2 pb-1 text-2xs font-medium text-ink-500 uppercase">{children}</p>;
}

export function MenuSeparator() {
  return <hr className="my-1 border-0 border-t border-ink-200" />;
}

function CheckGlyph() {
  return (
    <svg
      viewBox="0 0 16 16"
      aria-hidden="true"
      className="h-3.5 w-3.5 shrink-0 text-brand"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M3.5 8.5l3 3 6-6.5" />
    </svg>
  );
}

/**
 * A row of mutually exclusive choices.
 *
 * Used instead of a select wherever there are three or fewer options: a select
 * hides two of them behind a click for no gain.
 */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { value: T; label: ReactNode; title?: string }[];
  onChange: (value: T) => void;
  label: string;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="inline-flex items-center gap-0.5 rounded-md border border-ink-200 bg-ink-100 p-0.5"
    >
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            onClick={() => onChange(option.value)}
            title={option.title}
            aria-pressed={selected}
            className={`inline-flex h-5 items-center justify-center gap-1 rounded px-2 text-xs font-medium transition-[background-color,color,box-shadow] duration-100 ease-[var(--ease-out-quick)] ${
              selected
                ? "bg-surface text-ink-900 shadow-[var(--shadow-sink)]"
                : "text-ink-500 hover:text-ink-800"
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

/**
 * A labelled control.
 *
 * The label wraps its input rather than pointing at one by id, so association
 * survives a component being rendered twice on the same screen -- which is
 * exactly what happens on the sign-in form's two password fields.
 */
export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: string;
  error?: string;
  children: ReactNode;
}) {
  const described = useId();
  return (
    <label className="block">
      <span className="text-xs font-medium text-ink-600">{label}</span>
      {children}
      {error ? (
        <span id={described} role="alert" className="mt-1 block text-xs text-flagged-ink">
          {error}
        </span>
      ) : (
        hint && (
          <span id={described} className="mt-1 block text-xs text-ink-500">
            {hint}
          </span>
        )
      )}
    </label>
  );
}

export function Input({
  invalid,
  className = "",
  ...props
}: React.InputHTMLAttributes<HTMLInputElement> & { invalid?: boolean }) {
  return (
    <input
      {...props}
      aria-invalid={invalid || undefined}
      className={`mt-1 h-7 w-full rounded-md border bg-surface px-2 text-ink-900 shadow-[var(--shadow-sink)] transition-[border-color,box-shadow] duration-100 ease-[var(--ease-out-quick)] outline-none placeholder:text-ink-500 focus:border-verified focus:ring-2 focus:ring-verified/25 disabled:cursor-not-allowed disabled:opacity-50 ${
        invalid ? "border-flagged focus:border-flagged focus:ring-flagged/25" : "border-ink-300"
      } ${className}`}
    />
  );
}

export function Select({
  className = "",
  children,
  ...props
}: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      {...props}
      className={`mt-1 h-7 w-full rounded-md border border-ink-300 bg-surface px-2 text-ink-900 shadow-[var(--shadow-sink)] transition-[border-color,box-shadow] duration-100 outline-none focus:border-verified focus:ring-2 focus:ring-verified/25 disabled:cursor-not-allowed disabled:opacity-50 ${className}`}
    >
      {children}
    </select>
  );
}

/** A keyboard key. Styled with the same struck-edge trick as the filled button. */
export function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="tabular inline-flex h-4 min-w-4 items-center justify-center rounded border border-ink-300 bg-ink-50 px-1 text-2xs text-ink-500 shadow-[inset_0_-1px_0_var(--ink-200)]">
      {children}
    </kbd>
  );
}

/* --- Status ---------------------------------------------------------------- */

export function Problem({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <p
      role="alert"
      className="animate-rise flex items-start gap-2 rounded-md border border-flagged/35 bg-flagged-wash px-3 py-2 text-flagged-ink"
    >
      <AlertGlyph />
      <span className="min-w-0">{children}</span>
    </p>
  );
}

export function Notice({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <p className="flex items-start gap-2 rounded-md border border-caution/35 bg-caution-wash px-3 py-2 text-ink-800">
      <AlertGlyph className="text-caution-ink" />
      <span className="min-w-0">{children}</span>
    </p>
  );
}

function AlertGlyph({ className = "" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 16 16"
      aria-hidden="true"
      className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${className}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
    >
      <circle cx="8" cy="8" r="6.4" />
      <path d="M8 4.9v3.7M8 11.1v.1" />
    </svg>
  );
}

export function Empty({
  title,
  icon,
  children,
}: {
  title: string;
  icon?: ReactNode;
  children?: ReactNode;
}) {
  return (
    // An idle pane is the one place inside the workspace with room for
    // material. The plate sits behind at low key and fades out well before the
    // text, so a pane waiting for a document looks like paper waiting for a
    // document rather than like a blank div.
    //
    // Only on basalt, though. The plate is a photograph of a near-black page,
    // and laid over warm paper at any opacity that reads as material it also
    // reads as a smudge -- the pane looks soiled rather than empty. Light gets
    // a radial breath of the accent through the same mask instead: material,
    // in a colour the paper can carry. `Engagements` reached the same
    // conclusion about the wide plate and solved it with luminosity blending;
    // this surface is smaller and closer to the text, so it drops the
    // photograph altogether.
    <div className="animate-fade relative mx-auto mt-16 max-w-sm px-6 text-center">
      <span
        aria-hidden="true"
        className="pointer-events-none absolute -inset-x-24 -inset-y-16 -z-10 bg-brand/[0.10] dark:hidden"
        style={{
          maskImage: "radial-gradient(80% 70% at 50% 45%, black 0%, transparent 70%)",
          WebkitMaskImage: "radial-gradient(80% 70% at 50% 45%, black 0%, transparent 70%)",
        }}
      />
      <span
        aria-hidden="true"
        className="pointer-events-none absolute -inset-x-24 -inset-y-16 -z-10 hidden bg-cover bg-center opacity-[0.42] dark:block"
        style={{
          backgroundImage: `url(${plate})`,
          maskImage: "radial-gradient(80% 70% at 50% 45%, black 0%, transparent 70%)",
          WebkitMaskImage: "radial-gradient(80% 70% at 50% 45%, black 0%, transparent 70%)",
        }}
      />
      {icon && (
        <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-full border border-ink-200 bg-ink-50/80 text-ink-400 backdrop-blur-[2px]">
          {icon}
        </div>
      )}
      <p className="font-medium text-ink-700">{title}</p>
      {children && <div className="mt-1.5 text-ink-500">{children}</div>}
    </div>
  );
}

export function Badge({
  children,
  tone = "neutral",
  title,
}: {
  children: ReactNode;
  tone?: "neutral" | "good" | "bad" | "info" | "warn";
  title?: string;
}) {
  const tones = {
    neutral: "border-ink-200 bg-ink-100 text-ink-600",
    good: "border-validated/30 bg-validated-wash text-validated-ink",
    bad: "border-flagged/30 bg-flagged-wash text-flagged-ink",
    info: "border-verified/30 bg-verified-wash text-verified-ink",
    warn: "border-caution/35 bg-caution-wash text-caution-ink",
  };
  return (
    <span
      className={`inline-flex h-[18px] shrink-0 items-center gap-1 rounded border px-1.5 text-xs font-medium whitespace-nowrap ${tones[tone]}`}
      title={title}
    >
      {children}
    </span>
  );
}

/** A badge whose dot carries the state, for statuses read at a glance. */
export function StatusDot({
  tone,
  live,
}: {
  tone: "good" | "bad" | "warn" | "idle";
  /**
   * Pulse, for a dot that reports something still happening.
   *
   * Off by default, and never on for `idle`. A dot that pulses when nothing is
   * moving is a lie about the state of the machine, and once every dot pulses
   * none of them mean anything.
   */
  live?: boolean;
}) {
  const colour = {
    good: "bg-validated text-validated",
    bad: "bg-flagged text-flagged",
    warn: "bg-caution text-caution",
    idle: "bg-ink-300 text-ink-300",
  }[tone];
  return (
    <span
      className={`inline-block h-1.5 w-1.5 shrink-0 rounded-full ${colour} ${
        live && tone !== "idle" ? "phosphor" : ""
      }`}
      aria-hidden="true"
    />
  );
}

/**
 * A figure that rolls into place.
 *
 * Only when it is given a plain string: a value built out of elements is
 * already something more than a number, and interpolating one would mean
 * guessing which part of it is the figure.
 */
function Figure({ value, className }: { value: ReactNode; className: string }) {
  const rolled = useCounter(typeof value === "string" ? value : "");
  return <div className={className}>{typeof value === "string" ? rolled : value}</div>;
}

/**
 * A figure with its name.
 *
 * Two orders, because the prototype uses both and they are not the same
 * statement. Label first reads as "here is a measure, and its value" -- the
 * ratio cards on the analytics screen, where the four labels are the point of
 * the row. Value first (`lead`) reads as "here is a number, and what it
 * counts" -- the variance tiles on the 3-way match, where the figures are
 * scanned and the words are only there to disambiguate them.
 */
export function Stat({
  label,
  value,
  tone,
  hint,
  sub,
  lead,
  size = "md",
}: {
  label: ReactNode;
  value: ReactNode;
  tone?: "good" | "bad" | "warn" | "info";
  hint?: string;
  sub?: ReactNode;
  /** Value above label, for a tile read as a count rather than a measure. */
  lead?: boolean;
  size?: "sm" | "md" | "lg";
}) {
  const colour = {
    good: "text-validated-ink",
    bad: "text-flagged-ink",
    warn: "text-caution-ink",
    info: "text-verified-ink",
    undefined: "text-ink-900",
  }[String(tone)];

  const figure = { sm: "text-lg", md: "text-2xl", lg: "text-3xl" }[size];
  // Not truncated. These labels are two or three words that name the figure
  // above them ("partial delivery"), and "partial deliv…" names nothing.
  const name = <div className="text-xs leading-tight text-ink-500">{label}</div>;
  const amount = (
    <Figure value={value} className={`tabular ${figure} leading-tight font-semibold ${colour}`} />
  );

  return (
    <div
      className="glass min-w-0 rounded-lg px-3.5 py-2.5 shadow-[var(--shadow-sink)]"
      title={hint}
    >
      {lead ? (
        <>
          {amount}
          <div className="mt-0.5">{name}</div>
        </>
      ) : (
        <>
          {name}
          <div className="mt-1">{amount}</div>
        </>
      )}
      {sub && <div className="mt-1 truncate text-xs text-ink-500">{sub}</div>}
    </div>
  );
}

/* --- Tables ---------------------------------------------------------------- */

export function Table({ head, children }: { head: ReactNode; children: ReactNode }) {
  return (
    <table className="w-full border-collapse">
      <thead className="sticky top-0 z-10 bg-surface text-ink-600 shadow-[0_1px_0_var(--ink-200)]">
        <tr>{head}</tr>
      </thead>
      <tbody>{children}</tbody>
    </table>
  );
}

/**
 * Sentence case, not small caps.
 *
 * The prototype sets its column heads as ordinary words a step down in size
 * and colour. Uppercasing them costs the word shape a reader scans for -- and
 * in a table whose heads are "Unadjusted", "Adjustments" and "Adjusted", word
 * shape is doing most of the work of telling three similar strings apart.
 */
export function Th({
  children,
  className = "",
  right,
}: {
  children: ReactNode;
  className?: string;
  right?: boolean;
}) {
  return (
    <th
      className={`px-2 py-1.5 text-xs font-medium whitespace-nowrap ${
        right ? "text-right" : "text-left"
      } ${className}`}
    >
      {children}
    </th>
  );
}

/* --- Waiting --------------------------------------------------------------- */

export function Spinner({ label, bare }: { label?: string; bare?: boolean }) {
  const ring = (
    <span
      className="inline-block h-3 w-3 shrink-0 animate-spin rounded-full border-[1.5px] border-ink-300 border-t-verified"
      aria-hidden="true"
    />
  );
  if (bare) return ring;
  return (
    <span role="status" className="inline-flex items-center gap-2 text-ink-500">
      {ring}
      {label}
    </span>
  );
}

/**
 * A placeholder with the shape of the thing that is coming.
 *
 * Used in place of a spinner wherever the layout is known in advance, because
 * a block that becomes content is less disruptive than a spinner that is
 * replaced by one.
 */
export function Skeleton({
  className = "",
  style,
}: {
  className?: string;
  style?: React.CSSProperties;
}) {
  return (
    <div
      aria-hidden="true"
      className={`animate-pulse rounded bg-ink-200/70 ${className}`}
      style={{ animationDuration: "1.6s", ...style }}
    />
  );
}

export function TableSkeleton({ rows = 8, columns = 4 }: { rows?: number; columns?: number }) {
  return (
    <div className="space-y-2 p-3" aria-hidden="true">
      {Array.from({ length: rows }, (_, row) => (
        <div key={row} className="flex gap-3">
          {Array.from({ length: columns }, (_, column) => (
            // Uneven widths. A grid of identical bars reads as a loading
            // graphic; uneven ones read as text that has not arrived.
            <Skeleton
              key={column}
              className="h-3.5"
              style={{
                width: `${[34, 22, 16, 13][column % 4] + ((row * 7 + column * 11) % 9)}%`,
              }}
            />
          ))}
        </div>
      ))}
    </div>
  );
}
