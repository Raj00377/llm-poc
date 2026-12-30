import { API_ROUTES } from "@/constants/routes";

function getCookie(name) {
  return document.cookie
    .split("; ")
    .find((r) => r.startsWith(name + "="))
    ?.split("=")[1];
}

// onDone(convId, title) is called when a reply has finished. `title` is set only
// when the backend gave the conversation a new title (its first reply).
export function createDjangoAdapter(convId, onDone) {
  return {
    async *run({ messages, abortSignal }) {
      // Send the whole conversation as shown on screen. After Regenerate or
      // Edit this differs from what's saved, and the backend fixes its copy.
      const shown = messages.map((m) => ({
        role: m.role,
        content:
          m.content
            ?.filter((c) => c.type === "text")
            ?.map((c) => c.text)
            ?.join("") ?? "",
      }));

      const response = await fetch(API_ROUTES.CHAT_DETAIL(convId), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
        },
        credentials: "include",
        signal: abortSignal,
        body: JSON.stringify({ messages: shown }),
      });

      if (!response.ok) throw new Error(`HTTP ${response.status}`);

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let fullText = "";
      let buffer = "";
      let title;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop();

        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          const data = line.slice(6).trim();
          if (data === "[DONE]") {
            onDone?.(convId, title);
            return;
          }
          try {
            const parsed = JSON.parse(data);
            if (parsed.title) title = parsed.title;
            if (parsed.token) {
              fullText += parsed.token;
              yield { content: [{ type: "text", text: fullText }] };
            }
          } catch {
            /* skip */
          }
        }
      }
    },
  };
}
