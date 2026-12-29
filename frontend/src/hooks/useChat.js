import { useState, useCallback } from "react"

// Loads a saved conversation as a list of messages, oldest first.
export function useChat() {
  const [messages, setMessages] = useState(null)
  const [loading, setLoading] = useState(false)

  const loadMessages = useCallback(async (id) => {
    setLoading(true)
    const res = await fetch(`/api/conversations/${id}/`, { credentials: "include" })
    const data = await res.json()
    setMessages(
      data.messages.map((m) => ({ id: m.id, role: m.role, content: [{ type: "text", text: m.content }] })),
    )
    setLoading(false)
  }, [])

  return { messages, loadMessages, loading }
}
