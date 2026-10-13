import { useRef } from "react";

import { usePointerLean } from "../lib/lean";
import ledgerPlate from "../assets/ledger-plate.webp";
import { Logomark, Wordmark } from "./Brand";

/**
 * The panel beside the sign-in form.
 *
 * It exists to answer "what is this" for someone sitting down at the machine
 * for the first time, and it answers it by showing the actual mechanism rather
 * than a stock illustration: a scanned page, the figure the solver disputes,
 * and the parity line closing.
 *
 * The sheets are laid out in real CSS 3D -- `perspective` on the stage,
 * `preserve-3d` on the stack, each sheet pushed back along Z. That buys depth
 * a drop shadow cannot fake, and it costs no library and no canvas.
 *
 * Nothing here moves on its own. The stack leans toward the pointer and
 * settles back when it leaves, which is motion the reader is causing rather
 * than motion happening at them -- the distinction that separates a responsive
 * object from a distraction in the corner of a sign-in screen. Because the
 * sheets sit at different depths inside one perspective, that lean produces
 * true parallax between them: the front card travels further than the edges
 * behind it, which a flat tilt cannot fake.
 *
 * The whole panel carries `.plate`, so `ink-900` here is the lightest tone and
 * `ink-100` the darkest -- the dark ramp, in both themes. Written against the
 * light ramp instead, `bg-ink-900` resolves to its warmest darkest step, which
 * is a brown rather than an ink.
 *
 * Hidden below `lg`. On a narrow window the form is the whole job.
 */
export function AuthAside() {
  const stage = useRef<HTMLElement>(null);
  const stack = useRef<HTMLDivElement>(null);
  usePointerLean(stage, stack);

  return (
    <aside
      ref={stage}
      className="plate relative hidden overflow-hidden bg-ink-100 lg:flex lg:flex-col"
    >
      {/* The backdrop: a ruled page, drawn rather than photographed, held at
          low key behind everything. It reads the same pointer the stack does
          but travels against it and by less, so the two planes separate into
          real depth instead of sliding as one sheet. */}
      <img
        src={ledgerPlate}
        alt=""
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 h-full w-full scale-110 object-cover opacity-[0.40] transition-transform duration-700 ease-[var(--ease-out-quick)]"
        style={{
          transform:
            "translate3d(calc(var(--lean-shift, 0px) * -1.6), calc(var(--lean-rise, 0px) * -1.2), 0) scale(1.1)",
          maskImage: "radial-gradient(115% 85% at 46% 28%, black 8%, transparent 72%)",
          WebkitMaskImage: "radial-gradient(115% 85% at 46% 28%, black 8%, transparent 72%)",
        }}
      />

      <Engraving />

      <div className="relative flex min-h-0 flex-1 flex-col justify-between p-10 xl:p-14">
        <div className="enter flex items-center gap-2.5" style={{ "--enter-delay": "80ms" } as React.CSSProperties}>
          {/* The mark's own plate is opaque, so it is stripped back to the
              strokes and set on a tile that belongs to this panel. */}
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-ink-900/[0.07] ring-1 ring-ink-900/10">
            <Logomark className="h-5 w-5 [&_path]:stroke-ink-900 [&_rect]:fill-transparent" />
          </span>
          <Wordmark className="text-base text-ink-900 [&_span]:text-ink-500" />
        </div>

        <div
          className="enter my-10 flex min-h-0 flex-1 items-center justify-center"
          style={{ "--enter-delay": "220ms" } as React.CSSProperties}
        >
          <Sheets stack={stack} />
        </div>

        <div className="max-w-md">
          <p className="text-xl leading-snug font-medium text-balance text-ink-900">
            <Rising text="The model reads the page. It is never allowed to do the arithmetic." from={420} />
          </p>
          <p
            className="enter mt-3 text-ink-500"
            style={{ "--enter-delay": "980ms" } as React.CSSProperties}
          >
            Deterministic solvers enforce the accounting laws, and when a check
            fails they work out which figure could be responsible — and say so
            when more than one could.
          </p>

          <div
            className="enter mt-7 flex items-center gap-2 text-xs text-ink-500"
            style={{ "--enter-delay": "1100ms" } as React.CSSProperties}
          >
            <span className="inline-block h-1.5 w-1.5 rounded-full bg-validated" />
            No ledger leaves this machine
          </div>
        </div>
      </div>
    </aside>
  );
}

/**
 * The ground the panel sits on: a ruled ledger grid, fading out, with a single
 * soft light above the sheets. Two gradients and a repeating one, no image.
 */
function Engraving() {
  return (
    <>
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0"
        style={{
          backgroundImage:
            "linear-gradient(to right, var(--ink-300) 1px, transparent 1px)," +
            "linear-gradient(to bottom, var(--ink-300) 1px, transparent 1px)",
          backgroundSize: "56px 28px",
          opacity: 0.5,
          maskImage: "radial-gradient(120% 90% at 50% 26%, black 4%, transparent 74%)",
          WebkitMaskImage: "radial-gradient(120% 90% at 50% 26%, black 4%, transparent 74%)",
        }}
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(70% 44% at 50% 32%, var(--verified-wash), transparent 72%)",
        }}
      />
    </>
  );
}

/**
 * Three pages of a scan, receding -- and the front one has two sides.
 *
 * The face is the input: a scanned trial balance that does not close, with the
 * two cells that could each account for the difference. The reverse is the
 * output: the note the system compiles once that dispute is settled. Turning
 * the sheet over is the product's whole claim performed in one gesture, which
 * is worth more on a sign-in screen than any sentence describing it.
 *
 * The axis is the sheet's own diagonal. A page turned over by hand pivots on a
 * corner, and the diagonal is the only axis that sweeps both the long and the
 * short edge through the perspective -- a vertical flip is a door, a
 * horizontal one is a calendar, and neither reads as paper.
 */
function Sheets({ stack }: { stack: React.RefObject<HTMLDivElement> }) {
  return (
    <div
      aria-hidden="true"
      className="w-full max-w-[400px]"
      style={{ perspective: "1500px", perspectiveOrigin: "50% 34%" }}
    >
      {/* The resting angles live in `.stage-stack` rather than here, so the
          lean can compose into them and so the stack still sits correctly
          with no script running. */}
      <div ref={stack} className="stage-stack relative">
        {/* Back sheets. Only their edges show, which is all that is needed to
            say "there are more pages behind this one". */}
        <Sheet depth={-70} offset={-34} />
        <Sheet depth={-35} offset={-17} />

        <div className="stage-card flip">
          <ScanFace />
          <NoteFace />
        </div>
      </div>
    </div>
  );
}

/** The input: a page that does not close, and the two cells that could explain it. */
function ScanFace() {
  return (
    <div className="flip-face rounded-lg border border-ink-300 bg-surface p-4 shadow-[0_30px_64px_-20px_rgba(0,0,0,0.8)]">
      <div className="flex items-center justify-between border-b border-ink-200 pb-2">
        <span className="text-2xs font-medium tracking-wide text-ink-500 uppercase">
          Trial balance · p.3
        </span>
        <span className="text-2xs text-ink-500">scanned</span>
      </div>

      <table className="tabular mt-2.5 w-full text-2xs">
        <tbody className="text-ink-700">
          <Line code="4100" name="Revenue" figure="18,402,115" />
          <Line code="5100" name="Cost of sales" figure="11,208,430" />
          <Line code="6200" name="Salaries" figure="3,940,000" suspect />
          <Line code="6400" name="Depreciation" figure="1,102,884" suspect />
        </tbody>
        <tfoot>
          <tr className="border-t border-ink-300">
            <td colSpan={2} className="pt-1.5 text-ink-500">
              Debits − Credits
            </td>
            {/* Not zero. The sheet is shown before the dispute is settled, so a
                balanced parity line here would contradict the note below it. */}
            <td className="pt-1.5 text-right font-medium text-flagged-ink">(61,500)</td>
          </tr>
        </tfoot>
      </table>

      {/* The claim the product actually makes, in one line. Lifted off the
          sheet so it parallaxes against it rather than riding along. */}
      <div
        className="mt-3 flex items-start gap-2 rounded-md border border-caution/25 bg-caution-wash px-2 py-1.5"
        style={{ transform: "translateZ(26px)" }}
      >
        <span className="mt-1 inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-caution" />
        <span className="text-2xs leading-snug text-ink-800">
          2 figures explain the imbalance equally well. Both are shown.
        </span>
      </div>
    </div>
  );
}

/**
 * The output: the note that page compiles into once the dispute is resolved.
 *
 * The arithmetic is real -- 3,880,400 + 214,000 − 412,300 closes at 3,682,100.
 * On a product whose entire argument is that the figures are proved rather
 * than predicted, a decorative column that does not add up is the one detail
 * an accountant in the room would notice.
 */
function NoteFace() {
  return (
    <div
      data-side="back"
      className="flip-face rounded-lg border border-ink-300 bg-surface p-4 shadow-[0_30px_64px_-20px_rgba(0,0,0,0.8)]"
    >
      <div className="flex items-center justify-between border-b border-ink-200 pb-2">
        <span className="text-2xs font-medium tracking-wide text-ink-500 uppercase">
          Note 14 · Fixed assets
        </span>
        <span className="text-2xs text-validated-ink">compiled</span>
      </div>

      <table className="tabular mt-2.5 w-full text-2xs">
        <tbody className="text-ink-700">
          <Line code="14.1" name="Cost" figure="3,880,400" />
          <Line code="14.2" name="Additions" figure="214,000" />
          <Line code="14.3" name="Depreciation" figure="(412,300)" />
        </tbody>
        <tfoot>
          <tr className="border-t border-ink-300">
            <td colSpan={2} className="pt-1.5 text-ink-500">
              Net book value
            </td>
            <td className="pt-1.5 text-right font-medium text-validated-ink">3,682,100</td>
          </tr>
        </tfoot>
      </table>

      <div
        className="mt-3 flex items-start gap-2 rounded-md border border-validated/25 bg-validated-wash px-2 py-1.5"
        style={{ transform: "translateZ(26px)" }}
      >
        <span className="mt-1 inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-validated" />
        <span className="text-2xs leading-snug text-ink-800">
          Balanced, and carried to the face of the balance sheet.
        </span>
      </div>
    </div>
  );
}

function Sheet({ depth, offset }: { depth: number; offset: number }) {
  return (
    <div
      className="absolute inset-0 rounded-lg border border-ink-200 bg-ink-50"
      style={{ transform: `translateZ(${depth}px) translate(${offset}px, ${-offset * 0.6}px)` }}
    />
  );
}

function Line({
  code,
  name,
  figure,
  suspect,
}: {
  code: string;
  name: string;
  figure: string;
  suspect?: boolean;
}) {
  return (
    <tr className={suspect ? "text-flagged-ink" : ""}>
      <td className="py-[3px] pr-2 text-ink-500">{code}</td>
      <td className="py-[3px] pr-2">{name}</td>
      <td className="py-[3px] text-right">
        {suspect ? (
          <span
            className="inline-block rounded-sm bg-flagged-wash px-1 ring-1 ring-flagged/30"
            style={{ transform: "translateZ(14px)" }}
          >
            {figure}
          </span>
        ) : (
          figure
        )}
      </td>
    </tr>
  );
}

/**
 * A line of type that arrives one word at a time, each from behind its own
 * edge.
 *
 * The words are split here rather than in CSS because there is no CSS that can
 * do it: a mask has to be an element, and each word needs its own. The space
 * between them is kept outside the mask so the line still wraps and still
 * copies as one sentence.
 *
 * `aria-hidden` on the pieces with the whole string on the parent means a
 * screen reader is read one sentence, not eleven fragments.
 */
function Rising({ text, from = 0, step = 34 }: { text: string; from?: number; step?: number }) {
  const words = text.split(" ");
  return (
    <>
      <span className="sr-only">{text}</span>
      <span aria-hidden="true">
        {words.map((word, index) => (
          <span key={index}>
            <span
              className="rising"
              style={{ "--enter-delay": `${from + index * step}ms` } as React.CSSProperties}
            >
              <span>{word}</span>
            </span>
            {index < words.length - 1 ? " " : ""}
          </span>
        ))}
      </span>
    </>
  );
}
