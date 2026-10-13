import type { ReactNode } from "react";

import { moduleFor, type ModuleSpec } from "../lib/modules";
import type { Screen } from "../views/Workspace";
import { Button, Empty, Eyebrow, Problem, Roll, Spinner } from "./ui";

/**
 * The screen a review module shows before it has run.
 *
 * It used to be a title, a sentence and a button, and it left a first-time
 * user with two questions it never answered: what does this need from me, and
 * what will I be looking at when it finishes. Both are answerable before the
 * run, and answering them is the difference between a button somebody presses
 * to find out and a button somebody presses on purpose.
 *
 * The "needs / gives you" split repeats the device the guide uses — champagne
 * for what the person supplies, jade for what the machine returns. Three
 * screens using one visual grammar for the same idea is worth more than three
 * screens each solving it prettily.
 *
 * Lives here rather than inside one of the five views that use it. It was
 * previously exported from `ThreeWay.tsx` and imported by two siblings, which
 * meant deleting a feature would have taken the shared component with it.
 */
export function Setup({
  screen,
  title,
  blurb,
  action,
  busyLabel,
  permitted,
  ready,
  busy,
  error,
  onRun,
  children,
}: {
  /** Which check this is. Pulls its description from the shared catalogue. */
  screen?: Screen;
  /** Overrides the catalogue, for a module that has no entry yet. */
  title?: string;
  blurb?: string;
  action: string;
  busyLabel?: string;
  /** Whether this user's role may run the check at all. */
  permitted: boolean;
  /** Whether the inputs the check needs are present. Defaults to permitted. */
  ready?: boolean;
  busy: boolean;
  error?: string;
  onRun: () => void;
  /** The form the check needs before it can run. */
  children?: ReactNode;
}) {
  const spec: ModuleSpec | undefined = screen ? moduleFor(screen) : undefined;

  // Two different reasons a run cannot start, and they need different words. A
  // preparer missing a cash book has work to do; a reviewer without the role
  // has nothing to do but find a colleague, and telling them to "add the
  // documents above" sends them looking for a problem that is not theirs.
  const enabled = permitted && (ready ?? true);
  const blocked = !permitted
    ? "Your role cannot run this check."
    : spec
      ? `Waiting on ${spec.needs.join(", ").toLowerCase()} — add ${
          spec.needs.length === 1 ? "it" : "them"
        } under Ingest & scan.`
      : "Some of what this check needs is missing.";
  const heading = title ?? spec?.title ?? "This check";
  const description = blurb ?? spec?.produces ?? "";

  return (
    <div className="mx-auto max-w-3xl px-8 py-10">
      <Eyebrow>
        Step 2 of 3 · Checks{spec ? ` · ${spec.code}` : ""}
      </Eyebrow>
      <h3 className="display display--sm mt-3 text-ink-900">{heading}</h3>
      <p className="mt-3 max-w-[58ch] text-ink-600">{description}</p>

      {spec && (
        <dl className="mt-6 grid gap-4 sm:grid-cols-2">
          <div className="rounded-lg border-l-2 border-champagne py-0.5 pl-3.5">
            <dt className="text-2xs tracking-[0.16em] text-ink-500 uppercase">
              What it needs
            </dt>
            <dd className="mt-1.5 text-ink-700">
              {spec.needs.join(", ")} — added under{" "}
              <span className="text-ink-800">Ingest &amp; scan</span>.
            </dd>
          </div>
          <div className="rounded-lg border-l-2 border-brand py-0.5 pl-3.5">
            <dt className="text-2xs tracking-[0.16em] text-ink-500 uppercase">
              What you get
            </dt>
            <dd className="mt-1.5 leading-relaxed text-ink-700">{spec.yields}</dd>
          </div>
        </dl>
      )}

      {children}

      <div className="mt-6 flex items-center gap-3">
        <Button primary onClick={onRun} disabled={busy || !enabled} className="h-8">
          <Roll>{action}</Roll>
        </Button>
        {!enabled && !busy && <span className="text-ink-500">{blocked}</span>}
      </div>

      {error && (
        <div className="mt-4">
          <Problem>{error}</Problem>
        </div>
      )}
      {busy && busyLabel && (
        <div className="mt-6">
          <Spinner label={busyLabel} />
        </div>
      )}
      {!busy && !error && (
        <div className="mt-8">
          <Empty title="Nothing to show yet">
            The report appears here once the check has run.
          </Empty>
        </div>
      )}
    </div>
  );
}
