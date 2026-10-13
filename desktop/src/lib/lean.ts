import { useEffect } from "react";
import type { RefObject } from "react";

/**
 * Lean a 3D stage toward the pointer.
 *
 * Three rules the effect lives or dies by.
 *
 * The layout read happens on mount, on resize, and when the pointer arrives --
 * never inside the move handler. `getBoundingClientRect` forces the browser to
 * flush pending layout, so calling it per sample turns a pointer move into a
 * synchronous reflow and the whole thing judders under exactly the condition
 * it is meant to feel good in.
 *
 * Samples are coalesced into one animation frame. A pointer can deliver events
 * faster than the display refreshes, and writing a transform three times
 * between two frames is two writes thrown away.
 *
 * The values are written as custom properties rather than as a transform. The
 * stylesheet owns the resting angles and composes the lean into them, so this
 * module never needs to know what the rest position is -- and with the script
 * absent the element keeps that resting position instead of collapsing flat.
 */
export function usePointerLean<S extends HTMLElement, T extends HTMLElement>(
  stage: RefObject<S>,
  stack: RefObject<T>,
  { tilt = 7, shift = 5 }: { tilt?: number; shift?: number } = {},
): void {
  useEffect(() => {
    const host = stage.current;
    const target = stack.current;
    if (!host || !target) return;

    // A finger has no hover position to track, and on a touch screen the
    // listener would only fire once the user is already dragging the page.
    if (typeof window.matchMedia === "function" && window.matchMedia("(pointer: coarse)").matches) {
      return;
    }

    let box: DOMRect | null = null;
    let frame = 0;
    let pending: { x: number; y: number } | null = null;

    const remeasure = () => {
      box = host.getBoundingClientRect();
    };

    const apply = () => {
      frame = 0;
      if (!pending || !box || box.width === 0 || box.height === 0) return;

      // -1 at one edge, +1 at the other.
      const nx = Math.max(-1, Math.min(1, ((pending.x - box.left) / box.width) * 2 - 1));
      const ny = Math.max(-1, Math.min(1, ((pending.y - box.top) / box.height) * 2 - 1));

      // Vertical pointer travel tilts around X, horizontal around Y. The Y sign
      // is inverted so the stack turns to face the cursor rather than away.
      target.style.setProperty("--lean-y", `${(-ny * tilt).toFixed(2)}deg`);
      target.style.setProperty("--lean-x", `${(nx * tilt).toFixed(2)}deg`);
      target.style.setProperty("--lean-shift", `${(nx * shift).toFixed(2)}px`);

      // Published on the observed element too, so anything else inside the
      // stage -- the backdrop, for one -- can read the same pointer and move
      // against the stack rather than with it. Two planes reading one source
      // is what makes the depth hold together.
      const scene = host;
      scene.style.setProperty("--lean-shift", `${(nx * shift).toFixed(2)}px`);
      scene.style.setProperty("--lean-rise", `${(ny * shift * 0.5).toFixed(2)}px`);
    };

    const onMove = (event: PointerEvent) => {
      pending = { x: event.clientX, y: event.clientY };
      if (!frame) frame = requestAnimationFrame(apply);
    };

    const onEnter = () => {
      remeasure();
      target.dataset.tracking = "true";
    };

    const onLeave = () => {
      target.dataset.tracking = "false";
      pending = null;
      if (frame) {
        cancelAnimationFrame(frame);
        frame = 0;
      }
      // Back to the stylesheet's resting angles, with the long transition.
      target.style.setProperty("--lean-y", "0deg");
      target.style.setProperty("--lean-x", "0deg");
      target.style.setProperty("--lean-shift", "0px");
    };

    remeasure();
    host.addEventListener("pointerenter", onEnter);
    host.addEventListener("pointermove", onMove, { passive: true });
    host.addEventListener("pointerleave", onLeave);
    window.addEventListener("resize", remeasure);

    return () => {
      host.removeEventListener("pointerenter", onEnter);
      host.removeEventListener("pointermove", onMove);
      host.removeEventListener("pointerleave", onLeave);
      window.removeEventListener("resize", remeasure);
      if (frame) cancelAnimationFrame(frame);
    };
  }, [stage, stack, tilt, shift]);
}
