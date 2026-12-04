import { useState, useMemo, useEffect } from "react";
import { AssistantRuntimeProvider, useLocalRuntime } from "@assistant-ui/react";
import { Thread } from "./components/Thread";
import { Sidebar } from "./components/Sidebar";
import { AuthPage } from "./pages/AuthPage";
import { useAuth } from "./hooks/useAuth";
import { createDjangoAdapter } from "./lib/djangoRuntime";
import { useChat } from "./hooks/useChat";
import { LoadingSpinner } from "#components/assistant-ui/elements/Loader";

/* ── Per-conversation chat panel ─────────────────────────────────── */
function ChatApp({ convId }) {
  const adapter = useMemo(() => createDjangoAdapter(convId), [convId]);

  const { messages, send, streaming, error, loadMessages, loading } =
    useChat(convId);

  useEffect(() => {
    if (convId) loadMessages(convId);
  }, [convId]);

  if (loading)
    return (
      <div className="flex flex-1 justify-center items-center">
        <LoadingSpinner className={"size-7"} />
      </div>
    );

  return <ChatRuntime key={convId} adapter={adapter} messages={messages} />;
}

function ChatRuntime({ adapter, messages }) {
  const runtime = useLocalRuntime(adapter, {
    initialMessages: messages,
  });

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <Thread />
    </AssistantRuntimeProvider>
  );
}

/* ── Root app ────────────────────────────────────────────────────── */
export default function App() {
  const { user, loading, login, register, logout } = useAuth();
  const [convId, setConvId] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);

  // Re-fetch sidebar after every new message (title updates)
  const handleConvSelect = (id) => {
    setConvId(id);
    setRefreshKey((k) => k + 1);
  };

  if (loading)
    return (
      <div className="flex h-screen items-center justify-center bg-[#212121] text-[#555] text-sm">
        Loading…
      </div>
    );

  if (!user) return <AuthPage onLogin={login} onRegister={register} />;

  return (
    <div className="flex h-screen overflow-hidden chat-bg">
      {/* Sidebar — our custom REST-backed thread list */}
      <Sidebar
        activeConvId={convId}
        onSelect={handleConvSelect}
        onNew={handleConvSelect}
        onLogout={logout}
        refreshKey={refreshKey}
      />

      {/* Main chat area */}
      <main className="flex flex-1 flex-col overflow-hidden">
        {convId ? (
          <ChatApp key={convId} convId={convId} />
        ) : (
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
