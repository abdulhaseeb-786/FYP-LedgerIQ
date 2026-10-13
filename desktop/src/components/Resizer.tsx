import { useCallback, useRef } from "react";

/**
 * The handle between two panes.
 *
 * A reviewer reading a scan wants the document wide; one checking a mapping
 * wants the grid wide. Fixed columns make that a choice somebody else already
 * made, so this lets them make it themselves.
 *
 * Three things it has to get right.
 *
 * The container is measured once, when the drag begins, and never again while
 * the pointer is moving. `getBoundingClientRect` flushes pending layout, and
 * calling it per sample turns a drag -- the one interaction where smoothness is
 * the whole point -- into a synchronous reflow on every frame.
 *
 * The pointer is captured, so a fast drag that outruns the handle keeps
 * feeding it instead of dropping the gesture on whatever it passed over. That
 * is also what makes releasing outside the window end the drag cleanly.
 *
 * It is a real control, not a decoration: `separator` with a value a screen
 * reader can read, in the tab order, and movable with the arrow keys. A
 * splitter that can only be dragged is a splitter half the users cannot touch.
 */
export function Resizer({
  label,
  value,
  min,
  max,
  onChange,
  onCommit,
}: {
  label: string;
  /** Current width of the pane this handle governs, as a percentage. */
  value: number;
  min: number;
  max: number;
  /** Called with a new percentage, already clamped. */
  onChange: (next: number) => void;
  /** Called when the gesture ends, for anything worth persisting. */
  onCommit?: () => void;
}) {
  const drag = useRef<{ width: number; startX: number; startValue: number } | null>(null);

  const clamp = useCallback(
    (next: number) => Math.max(min, Math.min(max, next)),
    [min, max],
  );

  const onPointerDown = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      // Secondary buttons open menus; they should not start a drag.
      if (event.button !== 0) return;
      const container = event.currentTarget.parentElement;
      if (!container) return;

      // The one layout read of the whole gesture.
      drag.current = {
        width: container.getBoundingClientRect().width,
        startX: event.clientX,
        startValue: value,
      };
      event.currentTarget.setPointerCapture(event.pointerId);
      event.preventDefault();
    },
    [value],
  );

  const onPointerMove = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      const state = drag.current;
      if (!state || state.width === 0) return;
      const moved = ((event.clientX - state.startX) / state.width) * 100;
      onChange(clamp(state.startValue + moved));
    },
    [clamp, onChange],
  );

  const end = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      if (!drag.current) return;
      drag.current = null;
      if (event.currentTarget.hasPointerCapture(event.pointerId)) {
        event.currentTarget.releasePointerCapture(event.pointerId);
      }
      onCommit?.();
    },
    [onCommit],
  );

  const onKeyDown = useCallback(
    (event: React.KeyboardEvent<HTMLDivElement>) => {
      // A coarser step with Shift, the same bargain every nudgeable control makes.
      const step = event.shiftKey ? 5 : 1.5;
      if (event.key === "ArrowLeft") onChange(clamp(value - step));
      else if (event.key === "ArrowRight") onChange(clamp(value + step));
      else if (event.key === "Home") onChange(min);
      else if (event.key === "End") onChange(max);
      else return;
      event.preventDefault();
      onCommit?.();
    },
    [clamp, max, min, onChange, onCommit, value],
  );

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuenow={Math.round(value)}
      aria-valuemin={Math.round(min)}
      aria-valuemax={Math.round(max)}
      tabIndex={0}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={end}
      onPointerCancel={end}
      onKeyDown={onKeyDown}
      // Two pixels of border, eight of target. A one-pixel rule is honest about
      // where the edge is and impossible to actually grab, so the hit area is
      // widened without moving the line the eye follows.
      className="group relative z-10 w-2 shrink-0 cursor-col-resize touch-none bg-ink-200 outline-none after:absolute after:inset-y-0 after:-left-1 after:w-4 after:content-[''] hover:bg-verified/40 focus-visible:bg-verified active:bg-verified"
    />
  );
}
