/**
 * Sidebar — custom thread list using our Django REST API
 *
 * This replaces the assistant-ui ThreadListSidebar because our Django backend
 * exposes a simple REST API for conversations, not the assistant-ui thread
 * list protocol. The ThreadListPrimitive requires the runtime to implement
 * thread switching natively (via useExternalStoreRuntime with thread support),
 * which needs significant backend changes.
 *
 * This component gives us the same UX using our existing API.
 */
import { useState } from "react"
import { PlusIcon, MessageSquareIcon, Trash2Icon, LogOutIcon } from "lucide-react"
import { cn } from "../lib/utils"
import { TypewriterText } from "./TypewriterText"
import { TooltipIconButton } from "./TooltipIconButton"
import { API_ROUTES } from "../constants/routes";

function getCookie(name) {
  return document.cookie.split("; ").find(r => r.startsWith(name + "="))?.split("=")[1]
}

// Sidebar width limits, in pixels. Drag the right edge to resize; double-click it to reset.
const MIN_WIDTH = 200
const MAX_WIDTH = 480
const DEFAULT_WIDTH = 256

// The thread list itself lives in App (it is also updated when a reply finishes).
export function Sidebar({ conversations, activeConvId, onSelect, onNew, onDelete, onReload, onLogout }) {
  const [hoveredId, setHoveredId] = useState(null)
  const [width, setWidth] = useState(DEFAULT_WIDTH)

  // Pointer capture: the handle keeps getting mouse events even when the mouse leaves it.
  const startResize = (e) => e.currentTarget.setPointerCapture(e.pointerId)

  const resize = (e) => {
    if (!e.currentTarget.hasPointerCapture(e.pointerId)) return   // not dragging
    setWidth(Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, e.clientX)))
  }

  const newChat = async () => {
    const res  = await fetch(API_ROUTES.CONVERSATIONS, {
      method: "POST", credentials: "include",
      headers: { "X-CSRFToken": getCookie("csrftoken") },
    })
    const data = await res.json()
    onNew(data.id)
  }

  const deleteConv = async (e, id) => {
    e.stopPropagation()
    await fetch(API_ROUTES.CONVERSATION_DETAIL(id), {
      method: "DELETE", credentials: "include",
      headers: { "X-CSRFToken": getCookie("csrftoken") },
    })
    onDelete(id)
    onReload()
  }

  return (
    <aside
      style={{ width }}
      className="relative flex h-full shrink-0 flex-col border-r border-black/8 bg-white"
    >
      {/* Resize handle on the right edge */}
      <div
        role="separator"
        aria-orientation="vertical"
        title="Drag to resize, double-click to reset"
        onPointerDown={startResize}
        onPointerMove={resize}
        onDoubleClick={() => setWidth(DEFAULT_WIDTH)}
        className="absolute -right-1 top-0 z-10 h-full w-2 cursor-col-resize touch-none select-none transition-colors hover:bg-primary-accent"
      />

      {/* Header */}
      <div className="flex items-center px-4 py-3.5 border-b border-black/8">
        <span className="text-sm font-semibold text-color tracking-tight">
          ✦ AI Module
        </span>
      </div>

      {/* New thread button */}
      <div className="p-2 pb-0">
        <button
          onClick={newChat}
          className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-primary hover:bg-primary-accent/6 hover:text-primary/6 transition-colors cursor-pointer border-none bg-transparent text-left"
        >
          <PlusIcon size={15} className="shrink-0" />
          New Thread
        </button>
      </div>

      {/* Thread list */}
      <div className="flex flex-1 flex-col gap-0.5 overflow-y-auto p-2">
        {conversations.length === 0 && (
          <p className="mt-4 text-center text-xs text-color">No threads yet</p>
        )}

        {conversations.map((c) => {
          const isActive  = c.id === activeConvId
          const isHovered = hoveredId === c.id
          return (
            <div
              key={c.id}
              onClick={() => onSelect(c.id)}
              onMouseEnter={() => setHoveredId(c.id)}
              onMouseLeave={() => setHoveredId(null)}
              title={c.title || "New Thread"}
              className={cn(
                "group flex items-center gap-1 rounded-lg transition-colors cursor-pointer",
                isActive
                  ? "bg-primary-accent"
                  : "hover:bg-purple-50"
              )}
              
            >
              <button className="flex flex-1 items-center gap-2 truncate px-3 py-2 text-sm border-none text-left cursor-pointer">
                <MessageSquareIcon
                  size={13}
                  className={cn("shrink-0", isActive ? "text-primary" : "text-color")}
                />
                <span className={cn("truncate", isActive ? "text-primary bg-primary-accent" : "text-color")}>
                  <TypewriterText text={c.title || "New Thread"} />
                </span>
              </button>

              {(isActive || isHovered) && (
                <TooltipIconButton
                  tooltip="Delete thread"
                  side="right"
                  title="" // no second, browser tooltip from the row's title
                  onClick={(e) => deleteConv(e, c.id)}
                  className="mr-1.5 size-6 shrink-0 rounded-md text-primary hover:bg-primary-accent hover:text-red-400"
                >
                  <Trash2Icon size={13} />
                </TooltipIconButton>
              )}
            </div>
          )
        })}
      </div>

      {/* Footer */}
      <div className="border-t border-white/8 p-2">
        <button
          onClick={onLogout}
          className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-primary hover:bg-white/6 hover:text-[#ececec] transition-colors cursor-pointer border-none bg-transparent text-left"
        >
          <LogOutIcon size={14} className="shrink-0" />
          Sign out
        </button>
      </div>

    </aside>
  )
}