"use client";;
import { cn } from "@/lib/utils";
import { mono, ShimmerLabel } from "./surfaces";

export function ThinkingIndicator({
  label,
  elapsed,
  className,
  ...props
}) {
  return (
    <div
      data-slot="thinking-indicator"
      className={cn(
        "text-foreground/75 flex items-center gap-2.5 text-sm font-medium",
        className,
      )}

      {...props}
    >
      <span
        aria-hidden
        className="size-2 shrink-0 animate-pulse rounded-full bg-primary motion-reduce:animate-none "
      />
      <ShimmerLabel
        key={label}
        // py-[0.2em]: the shimmer paints the text with its background, so a box only
        // one font-height tall cuts off the "g" in "Thinking". Equal padding above and
        // below keeps the text centred next to the dot.
        className="fade-in slide-in-from-bottom-1 animate-in relative inline-block py-[0.2em] leading-none duration-300"
      >
        {label}
      </ShimmerLabel>
      {elapsed !== undefined && (
        <span className={cn(mono, "text-foreground/30 tabular-nums")}>
          {elapsed}
        </span>
      )}
    </div>
  );
}
