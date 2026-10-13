import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, FolderOpen, Plus, Search, X } from "lucide-react";

import { ApiError, api } from "../lib/api";
import { useCounter } from "../lib/counter";
import { usePointerLean } from "../lib/lean";
import { useSession } from "../lib/session";
import type { Engagement } from "../lib/types";
import { Brand } from "../components/Brand";
import { ThemeToggle } from "../components/ThemeToggle";
import {
  Badge,
  Button,
  Card,
  Empty,
  Eyebrow,
  Field,
  Grain,
  Input,
  Notice,
  Problem,
  Rail,
  Rising,
  Roll,
  Skeleton,
} from "../components/ui";
import plate from "../assets/ledger-wide.webp";

interface Props {
  onOpen: (engagement: Engagement) => void;
  onAdmin: () => void;
  onChangePassword: () => void;
}

/**
 * The six states a file is persisted in, in order.
 *
 * Mirrors `Stage` in the backend rather than the dock's five gates, which are
 * a different measurement: the gates are recomputed from the data every time
 * they are drawn, where this is the stage the file was actually left at. Both
 * are true; they answer different questions, and a row in a list can only
 * honestly report the second.
 */
const STAGES = ["created", "ingested", "classified", "adjusted", "compiled", "finalised"] as const;

function reached(stage: string): number {
  const at = STAGES.indexOf(stage.toLowerCase() as (typeof STAGES)[number]);
  // An unknown stage reports nothing rather than guessing at a position. A
  // track that fills to a made-up point is worse than a track that stays dark.
  return at < 0 ? 0 : at;
}

export function Engagements({ onOpen, onAdmin, onChangePassword }: Props) {
  const { user, health, signOut } = useSession();
  const [engagements, setEngagements] = useState<Engagement[] | null>(null);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [filter, setFilter] = useState("");

  // The backdrop drifts against the pointer. The stage is the whole screen and
  // the plate is what moves inside it, which is the same arrangement the
  // sign-in aside uses -- so the two screens feel like one room.
  const stage = useRef<HTMLDivElement>(null);
  const backdrop = useRef<HTMLDivElement>(null);
  usePointerLean(stage, backdrop, { tilt: 2, shift: 7 });

  async function load() {
    try {
      setEngagements(await api.engagements());
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
    }
  }

  useEffect(() => {
    void load();
  }, []);

  // Open files first and finalised ones after, each newest first. A partner
  // signing off in March does not want last year's pack at the top of the list
  // for the rest of the year.
  const { open, closed } = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    const matching = (engagements ?? []).filter(
      (item) =>
        !needle ||
        item.client_name.toLowerCase().includes(needle) ||
        item.period_label.toLowerCase().includes(needle),
    );
    return {
      open: matching.filter((item) => !item.is_finalised),
      closed: matching.filter((item) => item.is_finalised),
    };
  }, [engagements, filter]);

  const total = engagements?.length ?? 0;
  const found = open.length + closed.length;

  return (
    <div ref={stage} className="canvas relative flex h-full flex-col overflow-hidden bg-ink-100">
      {/* The ruled page, far down and drifting. Behind everything, including
          the grain, so the texture sits on top of it the way it would on a
          photograph rather than beside it. */}
      <div
        ref={backdrop}
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 -z-10"
        style={{
          transform:
            "translate3d(calc(var(--lean-shift, 0px) * -1), calc(var(--lean-rise, 0px) * -0.8), 0)",
          transition: "transform 700ms var(--ease-out-quick)",
        }}
      >
        <img
          src={plate}
          alt=""
          // Lighter on paper than on basalt. The same opacity that reads as a
          // faint texture on a dark ground reads as a stain on a warm light
          // one, because the plate's own mid-tones are close to the paper.
          className="h-full w-full scale-110 object-cover opacity-[0.09] mix-blend-luminosity dark:opacity-[0.24]"
        />
      </div>

      <Grain />
      <Rail side="left">LedgerIQ · Fifth Schedule · Co. Act 2017</Rail>
      <Rail side="right">
        {health ? `Taxonomy ${health.taxonomy_version} · Rates ${health.rate_version}` : "Backend offline"}
      </Rail>

      <header className="relative flex h-12 shrink-0 items-center gap-3 border-b border-ink-200 bg-surface px-5">
        <Brand size="sm" />
        {health?.licensed_to && (
          <span className="hidden truncate border-l border-ink-200 pl-3 text-ink-500 sm:block">
            {health.licensed_to}
          </span>
        )}

        <div className="ml-auto flex items-center gap-1">
          <ThemeToggle />
          <span className="mx-1.5 h-4 w-px bg-ink-200" />
          <span className="hidden px-1 text-ink-500 sm:block" title={user.email}>
            {user.display_name}
          </span>
          {user.org_role === "admin" && (
            <Button ghost small onClick={onAdmin}>
              Users
            </Button>
          )}
          <Button ghost small onClick={onChangePassword}>
            Password
          </Button>
          <Button ghost small onClick={signOut}>
            Sign out
          </Button>
        </div>
      </header>

      <main className="relative min-h-0 flex-1 overflow-auto">
        <div className="mx-auto max-w-5xl px-6 py-7">
          {health && !health.licensed && (
            <div className="mb-5">
              <Notice>
                Not licensed —{" "}
                {health.licence_warning || "contact your supplier for a licence file."}
              </Notice>
            </div>
          )}
          {error && (
            <div className="mb-5">
              <Problem>{error}</Problem>
            </div>
          )}

          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <Eyebrow>
                {engagements === null
                  ? "Loading"
                  : total === 0
                    ? "Nothing open"
                    : `${open.length} open${closed.length ? ` · ${closed.length} finalised` : ""}`}
              </Eyebrow>
              <h2 className="display display--sm mt-3 text-ink-900">
                <Rising from={80}>Your</Rising> <em><Rising from={150}>engagements.</Rising></em>
              </h2>
              <p className="enter mt-2 max-w-[46ch] text-ink-600" style={{ "--enter-delay": "300ms" } as React.CSSProperties}>
                Each one is a period, a chart of accounts, and the evidence
                supporting it. Open one to pick up where the file was left.
              </p>
            </div>

            <div className="flex items-center gap-2">
              {total > 4 && (
                <label className="relative">
                  <span className="sr-only">Filter engagements</span>
                  <Search className="pointer-events-none absolute top-2 left-2 h-3.5 w-3.5 text-ink-400" />
                  <Input
                    value={filter}
                    onChange={(event) => setFilter(event.target.value)}
                    placeholder="Filter by client"
                    className="!mt-0 h-8 w-52 pl-7"
                  />
                  {filter && (
                    <button
                      type="button"
                      onClick={() => setFilter("")}
                      aria-label="Clear filter"
                      className="absolute top-2 right-2 text-ink-500 hover:text-ink-800"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  )}
                </label>
              )}
              <Button
                primary
                icon={<Plus className="h-3.5 w-3.5" />}
                onClick={() => setCreating((value) => !value)}
                className="h-8"
              >
                <Roll>New engagement</Roll>
              </Button>
            </div>
          </div>

          {engagements !== null && total > 0 && <Portfolio engagements={engagements} />}

          {creating && (
            <NewEngagement
              onCancel={() => setCreating(false)}
              onCreated={(created) => {
                setCreating(false);
                setEngagements((current) => [created, ...(current ?? [])]);
                onOpen(created);
              }}
            />
          )}

          <div className="mt-5">
            {engagements === null ? (
              <ListSkeleton />
            ) : total === 0 ? (
              <Empty
                title="You are not on any engagements yet."
                icon={<FolderOpen className="h-4 w-4" />}
              >
                Create one, or ask a colleague to add you to theirs.
              </Empty>
            ) : found === 0 ? (
              <Empty title={`Nothing matches “${filter.trim()}”.`}>
                <button onClick={() => setFilter("")} className="text-verified-ink hover:underline">
                  Clear the filter
                </button>
              </Empty>
            ) : (
              <div className="space-y-6">
                {open.length > 0 && <Group items={open} onOpen={onOpen} />}
                {closed.length > 0 && (
                  <Group items={closed} onOpen={onOpen} caption="Finalised" />
                )}
              </div>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}

/**
 * What is on this machine, totalled.
 *
 * Four figures, all of them sums of the list underneath rather than anything
 * fetched separately -- so the strip cannot disagree with the rows it sits
 * above. They roll in on load, which is the one place in the product where a
 * count arriving is worth watching: it is the first thing shown after sign-in
 * and there is nothing else on the screen competing for that attention.
 *
 * Not four big tiles. With one engagement open, four cards each reporting a
 * single-digit number is furniture; one line reads correctly whether the firm
 * has one file or forty.
 */
function Portfolio({ engagements }: { engagements: Engagement[] }) {
  const sum = (pick: (item: Engagement) => number) =>
    engagements.reduce((running, item) => running + pick(item), 0);

  /* "1 engagements" is the tell that a number was dropped into a sentence
     without anyone reading it back. The counts are small often enough here --
     a sole practitioner with one file -- that it would be read back often. */
  const naming = (count: number, singular: string) =>
    count === 1 ? singular : `${singular}s`;

  const readings = [
    { count: engagements.length, noun: "engagement" },
    { count: sum((item) => item.accounts), noun: "account" },
    { count: sum((item) => item.entries), noun: "entry", plural: "entries" },
    { count: sum((item) => item.documents), noun: "document" },
  ].map((reading) => ({
    label:
      reading.count === 1 ? reading.noun : (reading.plural ?? naming(reading.count, reading.noun)),
    value: reading.count.toLocaleString("en-PK"),
  }));

  return (
    <div
      className="glass enter mt-5 flex flex-wrap items-center gap-x-8 gap-y-3 rounded-lg px-4 py-3"
      style={{ "--enter-delay": "380ms" } as React.CSSProperties}
    >
      {readings.map((reading, index) => (
        <Reading key={reading.label} {...reading} delay={index * 90} />
      ))}
      <span className="ml-auto text-2xs tracking-[0.18em] text-ink-500 uppercase">
        On this machine
      </span>
    </div>
  );
}

function Reading({ label, value, delay }: { label: string; value: string; delay: number }) {
  // Held at zero until its turn, so the four figures climb one after another
  // rather than all at once -- which is the difference between a readout
  // coming up and a page finishing loading.
  const [target, setTarget] = useState("0");
  useEffect(() => {
    const timer = window.setTimeout(() => setTarget(value), 420 + delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);

  const rolled = useCounter(target, 900);

  return (
    <span className="flex items-baseline gap-1.5">
      <span className="tabular text-xl leading-none font-semibold text-ink-900">{rolled}</span>
      <span className="text-xs text-ink-500">{label}</span>
    </span>
  );
}

function Group({
  items,
  onOpen,
  caption,
}: {
  items: Engagement[];
  onOpen: (engagement: Engagement) => void;
  caption?: string;
}) {
  return (
    <section>
      {caption && (
        <div className="mb-2.5">
          <Eyebrow>{caption}</Eyebrow>
        </div>
      )}
      <Card className="overflow-hidden">
        <ul className="divide-y divide-ink-200">
          {items.map((item, index) => (
            // Arriving in sequence rather than all at once. The delay is
            // capped: past the eighth row nobody is watching an entrance, and
            // a list of forty engagements should not take four seconds to
            // finish appearing.
            <li
              key={item.id}
              className="enter"
              style={
                { "--enter-delay": `${480 + Math.min(index, 8) * 45}ms` } as React.CSSProperties
              }
            >
              <Row item={item} onOpen={() => onOpen(item)} />
            </li>
          ))}
        </ul>
      </Card>
    </section>
  );
}

function Row({ item, onOpen }: { item: Engagement; onOpen: () => void }) {
  return (
    <button
      onClick={onOpen}
      // `group` so the chevron and the edge can respond to the row rather than
      // to themselves: a target that only reacts when the cursor is exactly on
      // it feels broken.
      className="group relative flex w-full items-center gap-3 px-4 py-3 text-left transition-colors duration-150 hover:bg-ink-50"
    >
      {/* A champagne edge that grows down the left of the row under the
          pointer. Scaled rather than sized, so it costs no layout. */}
      <span
        aria-hidden="true"
        className="absolute inset-y-0 left-0 w-px origin-center scale-y-0 bg-champagne transition-transform duration-300 ease-[var(--ease-out-quick)] group-hover:scale-y-100"
      />

      <div className="min-w-0 flex-1">
        <div className="truncate font-medium text-ink-900">{item.client_name}</div>
        <div className="tabular mt-0.5 text-xs text-ink-500">
          {item.period_label} · {item.period_start} to {item.period_end}
        </div>
      </div>

      <Track stage={item.stage} finalised={item.is_finalised} />

      <div className="tabular hidden text-xs text-ink-500 sm:block">
        {item.accounts} accounts · {item.entries} entries
      </div>

      {item.your_role && <Badge>{item.your_role}</Badge>}
      {item.is_finalised ? (
        <Badge tone="good" title={`Signed off ${item.finalised_at ?? ""}`}>
          finalised
        </Badge>
      ) : (
        <Badge tone="info">{item.stage}</Badge>
      )}

      <ArrowRight className="h-3.5 w-3.5 shrink-0 text-ink-300 transition-[color,transform] duration-150 group-hover:translate-x-0.5 group-hover:text-ink-600" />
    </button>
  );
}

/**
 * How far this file got, as five segments.
 *
 * The same shape as the dock's pipeline, so a partner scanning the list and a
 * preparer inside a file are reading one gauge in two places. The segment
 * being worked breathes; a finalised file has nothing left to work on, so
 * nothing on it moves.
 */
function Track({ stage, finalised }: { stage: string; finalised: boolean }) {
  const at = reached(stage);
  return (
    <span
      className="hidden items-center gap-1 md:flex"
      title={`${STAGES[at] ?? stage} — ${at} of ${STAGES.length - 1} stages`}
      aria-hidden="true"
    >
      {STAGES.slice(1).map((name, index) => (
        <span
          key={name}
          className={`h-1 w-4 rounded-full transition-colors duration-500 ease-[var(--ease-out-quick)] ${
            index < at
              ? "bg-brand"
              : index === at && !finalised
                ? "breathe bg-brand/45"
                : "bg-ink-200"
          }`}
          style={{ transitionDelay: `${560 + index * 70}ms` }}
        />
      ))}
    </span>
  );
}

function ListSkeleton() {
  return (
    <Card className="overflow-hidden">
      <ul className="divide-y divide-ink-200">
        {[68, 52, 60].map((width, index) => (
          <li key={index} className="flex items-center gap-3 px-4 py-3.5">
            <div className="min-w-0 flex-1 space-y-2">
              <Skeleton className="h-3.5" style={{ width: `${width}%` }} />
              <Skeleton className="h-2.5" style={{ width: `${width - 22}%` }} />
            </div>
            <Skeleton className="h-4 w-14" />
            <Skeleton className="h-4 w-16" />
          </li>
        ))}
      </ul>
    </Card>
  );
}

function NewEngagement({
  onCreated,
  onCancel,
}: {
  onCreated: (engagement: Engagement) => void;
  onCancel: () => void;
}) {
  const [clientName, setClientName] = useState("");
  const [start, setStart] = useState("2024-07-01");
  const [end, setEnd] = useState("2025-06-30");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // A period that ends before it starts produces a pack nobody can interpret,
  // and the failure surfaces much later as an empty comparative column.
  const backwards = Boolean(start && end && end <= start);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy || backwards) return;
    setBusy(true);
    setError("");
    try {
      onCreated(
        await api.createEngagement({
          client_name: clientName.trim(),
          // "FY2025" for a year ending in 2025: the label a firm files under.
          period_label: `FY${end.slice(0, 4)}`,
          period_start: start,
          period_end: end,
        }),
      );
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.text : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="animate-rise mt-4" inset>
      <form onSubmit={submit} noValidate>
        <div className="grid gap-3 md:grid-cols-3">
          <div className="md:col-span-3">
            <Field label="Client">
              <Input
                value={clientName}
                onChange={(event) => setClientName(event.target.value)}
                placeholder="Alpha Corporation (Private) Limited"
                required
                autoFocus
              />
            </Field>
          </div>
          <Field label="Period from">
            <Input
              type="date"
              value={start}
              onChange={(event) => setStart(event.target.value)}
              className="tabular"
            />
          </Field>
          <Field
            label="Period to"
            error={backwards ? "The period must end after it starts." : undefined}
          >
            <Input
              type="date"
              value={end}
              onChange={(event) => setEnd(event.target.value)}
              invalid={backwards}
              className="tabular"
            />
          </Field>
        </div>

        {error && (
          <div className="mt-3">
            <Problem>{error}</Problem>
          </div>
        )}

        <div className="mt-4 flex items-center gap-2">
          <Button type="submit" primary loading={busy} disabled={!clientName.trim() || backwards}>
            {busy ? "Creating…" : "Create"}
          </Button>
          <Button onClick={onCancel}>Cancel</Button>
          <p className="ml-auto text-xs text-ink-500">
            You become the partner and can add colleagues.
          </p>
        </div>
      </form>
    </Card>
  );
}
