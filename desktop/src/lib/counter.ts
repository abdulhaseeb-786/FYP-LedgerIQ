import { useEffect, useRef, useState } from "react";

/**
 * A figure that rolls into place instead of appearing.
 *
 * Written by hand rather than pulled from an animation library, for three
 * reasons that matter in this particular product.
 *
 * It has to understand accounting formatting. The strings this animates are
 * "(1,810,000.00)" and "Δ 90,000.00" and "—" — a generic tween over a number
 * would drop the brackets that carry the sign, the separators a reviewer scans
 * by, and the dash that means nil.
 *
 * It must never invent a figure. The roll is cosmetic: it interpolates only
 * for display, always lands exactly on the string it was given, and if
 * anything at all is unparseable it shows that string immediately and does not
 * animate. A number that arrives at 1,809,997 and stops would be worse than no
 * motion at all.
 *
 * And it respects `prefers-reduced-motion` by not running.
 */
const REDUCED =
  typeof window !== "undefined" &&
  typeof window.matchMedia === "function" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Pull the numeric core out of a formatted figure, keeping what wraps it. */
function parse(text: string): { prefix: string; value: number; suffix: string; decimals: number } | null {
  const match = /^(.*?)(\(?)(-?[\d,]+(?:\.\d+)?)(\)?)(.*)$/.exec(text);
  if (!match) return null;

  const [, lead, openBracket, digits, closeBracket, tail] = match;
  const numeric = Number(digits.replace(/,/g, ""));
  if (!Number.isFinite(numeric)) return null;

  const dot = digits.indexOf(".");
  return {
    prefix: lead + openBracket,
    // Brackets are how an accounting figure carries its sign, so a bracketed
    // number counts up through negative space and lands bracketed.
    value: openBracket ? -numeric : numeric,
    suffix: closeBracket + tail,
    decimals: dot === -1 ? 0 : digits.length - dot - 1,
  };
}

function render(
  shape: NonNullable<ReturnType<typeof parse>>,
  at: number,
): string {
  const magnitude = Math.abs(at);
  const body = magnitude.toLocaleString("en-PK", {
    minimumFractionDigits: shape.decimals,
    maximumFractionDigits: shape.decimals,
  });
  return shape.prefix + body + shape.suffix;
}

export function useCounter(target: string, duration = 850): string {
  const [shown, setShown] = useState(target);
  const frame = useRef(0);
  const previous = useRef(target);

  useEffect(() => {
    const shape = parse(target);
    const from = parse(previous.current);
    previous.current = target;

    // Unparseable, unchanged, or motion is unwelcome: show the real thing now.
    if (REDUCED || !shape || !from || from.value === shape.value) {
      setShown(target);
      return undefined;
    }

    const start = performance.now();
    const delta = shape.value - from.value;

    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      // Decelerating: a figure that slows as it lands reads as settling.
      const eased = 1 - Math.pow(1 - t, 3);

      if (t >= 1) {
        // Always finish on the exact string, never on the interpolation.
        setShown(target);
        return;
      }
      setShown(render(shape, from.value + delta * eased));
      frame.current = requestAnimationFrame(tick);
    };

    frame.current = requestAnimationFrame(tick);

    // The deadline, and the reason this is not just an rAF loop.
    //
    // A window that is minimised, occluded, or on a background workspace has
    // its frame callbacks suspended -- so a counter started under those
    // conditions would sit on its first interpolated frame, which is *zero*,
    // and a person restoring the window would be shown "0 accounts" for a file
    // that has four hundred. Timers keep running (clamped, but running), so
    // one is armed to put the real figure up regardless of whether a single
    // frame was ever drawn.
    const deadline = window.setTimeout(() => {
      cancelAnimationFrame(frame.current);
      setShown(target);
    }, duration + 300);

    return () => {
      cancelAnimationFrame(frame.current);
      window.clearTimeout(deadline);
    };
  }, [target, duration]);

  return shown;
}
