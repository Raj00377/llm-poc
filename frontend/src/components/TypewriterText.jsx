import { useEffect, useRef, useState } from "react"

// Types `text` out letter by letter when it changes. The text it first
// appears with is shown as is, so old threads don't animate on page load.
export function TypewriterText({ text, speed = 40 }) {
  const [shown, setShown] = useState(text)
  const previous = useRef(text)

  useEffect(() => {
    if (previous.current === text) return
    previous.current = text

    const letters = Array.from(text) // keeps emoji in one piece
    let length = 0
    const timer = setInterval(() => {
      length += 1
      setShown(letters.slice(0, length).join(""))
      if (length >= letters.length) clearInterval(timer)
    }, speed)
    return () => clearInterval(timer)
  }, [text, speed])

  return shown
}
