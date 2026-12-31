import { API_ROUTES } from "@/constants/routes";

function getCookie(name) {
  return document.cookie
    .split("; ")
    .find((r) => r.startsWith(name + "="))
    ?.split("=")[1];
}

const ERROR_MESSAGE = "Couldn't get a reply. Please try again.";

// onDone(convId, title) is called when a reply has finished. `title` is set only
// when the backend gave the conversation a new title (its first reply).
export function createDjangoAdapter(convId, onDone) {
  return {
    async *run({ messages, abortSignal, unstable_assistantMessageId }) {
      // Send the user's message with its id. On Refresh the same message is sent
      // again, and the backend replaces the old reply.
      const last = messages.at(-1);
      const text = last.content
        .filter((c) => c.type === "text")
        .map((c) => c.text)
        .join("");

      const response = await fetch(API_ROUTES.CHAT_DETAIL(convId), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
        },
        credentials: "include",
        signal: abortSignal,
        body: JSON.stringify({
          message: { id: last.id, content: text },
          assistant_id: unstable_assistantMessageId, // the reply is saved under this id
        }),
      });

      if (!response.ok) throw new Error(ERROR_MESSAGE);

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let fullText = "";
      let buffer = "";
      let title;

      try {
        while (true) {
          const { done, value } = await reader.read();
          if (done) return;

          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop();

          for (const line of lines) {
            if (!line.startsWith("data: ")) continue;
            const data = line.slice(6).trim();
            if (data === "[DONE]") return;
            let parsed;
            try {
              parsed = JSON.parse(data);
            } catch {
              continue; // skip a broken line
            }
            // assistant-ui shows a thrown error under the reply.
            if (parsed.error) throw new Error(parsed.error);
            if (parsed.title) title = parsed.title;
            if (parsed.token) {
              fullText += parsed.token;
              yield { content: [{ type: "text", text: fullText }] };
            }
          }
        }
      } finally {
        onDone?.(convId, title);
      }
    },
  };
}
