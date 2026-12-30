import { forwardRef } from "react"
import { Tooltip, TooltipContent, TooltipTrigger, TooltipProvider } from "./ui/tooltip"
import { cn } from "../lib/utils"

// A plain <button> (not ui/Button), so the ref reaches the element and the
// tooltip knows where to appear.
const BASE =
  "inline-flex items-center justify-center size-7 rounded-full text-sm font-medium text-muted-foreground transition-colors cursor-pointer hover:text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-50"

const VARIANTS = {
  ghost: "hover:bg-accent",
  outline: "border border-input bg-background shadow-sm hover:bg-accent",
  default: "bg-primary text-primary-foreground shadow hover:bg-primary/90 hover:text-primary-foreground",
}

export const TooltipIconButton = forwardRef(function TooltipIconButton(
  { tooltip, children, className, side = "bottom", variant = "ghost", size, ...props },
  ref
) {
  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            ref={ref}
            type="button"
            className={cn(BASE, VARIANTS[variant], className)}
            aria-label={tooltip} // icon-only button: give screen readers its name
            {...props}
          >
            {children}
          </button>
        </TooltipTrigger>
        <TooltipContent side={side} className="bg-gray-800 text-white font-medium px-2.5 py-1 shadow-md">
          {tooltip}
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  )
})