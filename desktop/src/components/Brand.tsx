/**
 * The mark.
 *
 * A ledger rule, drawn as its corner: the ruled head and the left edge that
 * every bookkeeper has drawn by hand since Pacioli, reversed out of a filled
 * tile. The prototype settles it as a single stroke rather than a full
 * T-account with posted and open columns -- at 22px the four inner rules of
 * that older mark silted up into a texture, and a mark that only resolves at
 * 48px is not a mark.
 *
 * Drawn on a 24-unit grid with a 2-unit stroke so it stays on whole pixels at
 * 12, 24 and 48. An icon that lands on a half pixel looks soft, and soft is
 * the first thing that reads as unconsidered.
 */
export function Logomark({ className = "h-6 w-6" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true" fill="none">
      <rect x="0" y="0" width="24" height="24" rx="6.5" className="fill-brand" />
      {/* The ruled head, and the edge it turns down into. One path, so the
          corner is a join rather than two caps meeting and not quite closing. */}
      <path
        d="M7 17.5V7h10.5"
        className="stroke-brand-ink"
        strokeWidth="2.1"
        strokeLinecap="square"
      />
    </svg>
  );
}

export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span className={`font-semibold tracking-[-0.014em] whitespace-nowrap ${className}`}>
      LedgerIQ
    </span>
  );
}

export function Brand({
  className = "",
  size = "md",
}: {
  className?: string;
  size?: "sm" | "md" | "lg";
}) {
  const mark = { sm: "h-5 w-5", md: "h-[22px] w-[22px]", lg: "h-8 w-8" }[size];
  const text = { sm: "text-sm", md: "text-lg", lg: "text-xl" }[size];
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <Logomark className={mark} />
      <Wordmark className={`${text} text-ink-900`} />
    </span>
  );
}
