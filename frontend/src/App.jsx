import { useState, useMemo, useEffect, useCallback } from "react";
import { AssistantRuntimeProvider, useLocalRuntime } from "@assistant-ui/react";
import { Thread } from "./components/Thread";
import { Sidebar } from "./components/Sidebar";
import { AuthPage } from "./pages/AuthPage";
import { useAuth } from "./hooks/useAuth";
import { createDjangoAdapter } from "./lib/djangoRuntime";
import { useChat } from "./hooks/useChat";
import { LoadingSpinner } from "#components/assistant-ui/elements/Loader";
import { API_ROUTES } from "./constants/routes";

/* ── Per-conversation chat panel ─────────────────────────────────── */
function ChatApp({ convId, onReplyDone }) {
  const adapter = useMemo(
    () => createDjangoAdapter(convId, onReplyDone),
    [convId, onReplyDone],
  );

  const { messages, loadMessages, loading } = useChat();

  useEffect(() => {
    if (convId) loadMessages(convId);
  }, [convId]);

  if (loading || !messages)
    return (
      <div className="flex flex-1 justify-center items-center">
        <LoadingSpinner className={"size-7"} />
      </div>
    );

  return <ChatRuntime key={convId} adapter={adapter} messages={messages} />;
}

function ChatRuntime({ adapter, messages }) {
  const runtime = useLocalRuntime(adapter, { initialMessages: messages });

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <Thread />
    </AssistantRuntimeProvider>
  );
}

/* ── Root app ────────────────────────────────────────────────────── */
export default function App() {
  const { user, loading, login, logout } = useAuth();
  const [convId, setConvId] = useState(null);
  const [conversations, setConversations] = useState([]);
  // Threads opened so far. Their chat panels stay mounted (hidden), so a reply
  // keeps streaming while you look at another thread.
  const [openIds, setOpenIds] = useState([]);

  const selectConv = useCallback((id) => {
    setConvId(id);
    setOpenIds((ids) => (ids.includes(id) ? ids : [...ids, id]));
  }, []);

  // Removing a panel also stops its reply.
  const closeConv = (id) => {
    setOpenIds((ids) => ids.filter((i) => i !== id));
    if (id === convId) setConvId(null);
  };

  const signOut = () => {
    setOpenIds([]);
    setConvId(null);
    logout();
  };

  const loadConversations = useCallback(async () => {
    const res = await fetch(API_ROUTES.CONVERSATIONS, { credentials: "include" });
    const data = await res.json();
    setConversations(data.conversations || []);
  }, []);

  // Load the thread list after login and when switching threads.
  useEffect(() => {
    if (user) loadConversations();
  }, [user, convId, loadConversations]);

  // A reply finished: move its thread to the top, with the new title if it got one.
  const handleReplyDone = useCallback((id, title) => {
    setConversations((list) => {
      const conv = list.find((c) => c.id === id);
      if (!conv) return list;
      return [
        { ...conv, title: title ?? conv.title },
        ...list.filter((c) => c !== conv),
      ];
    });
  }, []);

  if (loading)
    return (
      <div className="flex h-screen items-center justify-center bg-[#212121] text-[#555] text-sm">
        Loading…
      </div>
    );

  if (!user) return <AuthPage onLogin={login} />;

  return (
    <div className="flex h-screen overflow-hidden chat-bg">
      {/* Sidebar — our custom REST-backed thread list */}
      <Sidebar
        conversations={conversations}
        activeConvId={convId}
        onSelect={selectConv}
        onNew={selectConv}
        onDelete={closeConv}
        onReload={loadConversations}
        onLogout={signOut}
      />

      {/* Main chat area */}
      <main className="flex flex-1 flex-col overflow-hidden">
        {openIds.map((id) => (
          <div
            key={id}
            className={id === convId ? "flex min-h-0 flex-1 flex-col" : "hidden"}
          >
            <ChatApp convId={id} onReplyDone={handleReplyDone} />
          </div>
        ))}
        {!convId && (
          <div className="flex flex-1 flex-col items-center justify-center gap-4 text-[#555]">
            <span className="text-5xl">✦</span>
            <p className="text-base font-medium text-color">
              How can I help you today?
            </p>
            <p className="text-sm text-[#555]">
              Select a thread or create a new one
            </p>
          </div>
        )}
      </main>
    </div>
  );
}
