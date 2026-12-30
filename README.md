# ChatGPT Clone (POC)

A ChatGPT-style chat app with streaming responses and a memory of each user: it learns their style, interests and facts about them, and uses that in later chats.

| Layer    | Tech                                                                      |
|----------|---------------------------------------------------------------------------|
| Frontend | React + Vite, `@assistant-ui/react` (v0.15.x), Tailwind CSS               |
| Backend  | Django (plain views, session auth)                                        |
| Database | PostgreSQL on Supabase (remote, SSL required)                             |
| LLM      | Ollama (currently `gemma4:12b`) or any OpenAI-style API (OpenAI, Groq, …) |
| Dev      | Docker Compose (backend + frontend only, no local Postgres)               |

---

## Quick start

```bash
# 1. Create .env at the project root (see the table below)
# 2. Start the app
docker compose up --build
docker compose exec backend python manage.py migrate
```

- App: http://localhost:5173
- API: http://localhost:8000/api/
- Admin: http://localhost:8000/admin/

Vite proxies `/api/*` to `http://backend:8000`, so the browser never makes cross-origin calls in dev.

**Optional: run the LLM locally.** `docker-compose-llm.yml` starts Ollama on port 11434:

```bash
docker compose -f docker-compose-llm.yml up -d
docker exec local-ollama ollama pull gemma4:12b
```

Then set `LLM_API_URL=http://host.docker.internal:11434/api/chat` and `LLM_MODEL=gemma4:12b`. If Ollama runs on another machine, forward port 11434 with an SSH tunnel instead.

**Run the tests:**

```bash
docker compose exec backend python manage.py test chat
```

### Environment variables (`.env` at project root)

| Variable | Purpose |
|---|---|
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Supabase Postgres connection |
| `LLM_API_URL` | Ollama: `http://<host>:11434/api/chat`. OpenAI-style: the `/chat/completions` URL |
| `LLM_API_KEY` | Provider API key (leave empty for Ollama) |
| `LLM_MODEL` | Exact model name, e.g. `gemma4:12b` or `gpt-4.1-mini` |
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` | Django config |
| `LLM_LOG_THINKING` | `True` also logs the model's thinking in the raw response (default off) |
| `LOG_PROFILING` | `True` logs what the background learning reads and saves (default off) |
| `REMEMBER_COMMAND_ENABLED` | `True` turns on the `/remember` chat command (default off) |

To switch models or providers, change only the three `LLM_*` values. No code changes needed. See [Which models work](#which-models-work).

---

## Project structure

```
backend/
├── manage.py
├── llm_poc/                  settings.py, urls.py, wsgi.py
└── app/chat/
    ├── models.py             UserPreference, Conversation, Message, Memory
    ├── views.py              all API views
    ├── urls.py               all routes (mounted under /api/)
    ├── tests.py              unit tests (no database needed)
    └── services/
        ├── llm.py            talks to the LLM: stream_llm() for chat, ask_json() for background tasks
        ├── context.py        builds the system prompt from the user's profile and memories
        ├── analyser.py       after each reply, one LLM call: tone / language / topics + memory changes
        ├── consolidation.py  applies the memory changes (add / update / delete)
        └── parsing.py        checks the LLM's JSON before anything is saved

frontend/src/
├── App.jsx                   root; holds the active conversation id
├── lib/djangoRuntime.js      createDjangoAdapter (SSE -> assistant-ui), loadConversation
├── hooks/useAuth.js          login / register / logout / me
├── pages/AuthPage.jsx
└── components/
    ├── Sidebar.jsx           conversation list (REST-backed, custom)
    └── assistant-ui/         thread.jsx, markdown-text.jsx, tooltip-icon-button.jsx
```

---

## Data model

```
User ──1:1──► UserPreference   tone, language, extra (JSON: topic counts)
User ──1:N──► Conversation ──1:N──► Message   (role: user | assistant)
User ──1:N──► Memory           fact, importance (1-10), source_conv
```

**Preferences vs memories:**

| | `user_preferences` | `memories` |
|---|---|---|
| What | *How* to talk to the user | *What* we know about the user |
| Shape | 1 row per user, fixed fields | Many rows per user, free text |
| Example | `tone = "casual"`, `topics = {"web development": 5}` | "Is allergic to peanuts" [10] |
| Changes the reply's | Style (length, formality, language) | Content |

`UserPreference.extra` is JSON, so new inferred fields need no migration.

---

## API

| Method | Path | Description |
|---|---|---|
| POST | `/api/auth/register/` | Create account and log in |
| POST | `/api/auth/login/` | Session-cookie login |
| POST | `/api/auth/logout/` | Log out |
| GET | `/api/auth/me/` | Current user |
| GET / POST | `/api/conversations/` | List (newest first) / create |
| GET / PATCH / DELETE | `/api/conversations/<uuid>/` | Messages + title / rename / delete |
| POST | `/api/chat/<uuid>/` | Send a message (`message`, `assistant_id`), streams SSE response |
| GET / PUT | `/api/preferences/` | Read / write tone, language, extra |
| GET | `/api/memories/` | List memories |
| DELETE | `/api/memories/<uuid>/` | Delete a memory |

---

## How streaming works

1. `ChatView` returns a `StreamingHttpResponse` with `content_type="text/event-stream"`, plus `Cache-Control: no-cache` and `X-Accel-Buffering: no`.
2. `stream_llm()` yields the answer piece by piece. The view wraps each as `data: {"token": "..."}\n\n` and ends with `data: [DONE]\n\n`. If the LLM fails, the view sends `data: {"error": "..."}`.
3. A `finally` block saves the assistant message even if the client cancels mid-stream, then starts the background analysis (only for new messages, not for Refresh).
4. On the frontend, `createDjangoAdapter` is an **async generator** (`async *run`). It buffers partial SSE lines, accumulates the full text, and on every token yields `{ content: [{ type: "text", text: fullText }] }`. assistant-ui expects the *accumulated* text on each yield, not just the delta.

---

## How the conversation is saved

A conversation is a simple list of messages, oldest first. There are no versions: **Refresh replaces the last reply**, and only the last reply has a Refresh button.

Each message has a `client_id`: the id the chat screen (assistant-ui) gave it. With every message the frontend sends the user's message with its id, and the id for the reply:

```json
{"message": {"id": "...", "content": "Hi"}, "assistant_id": "..."}
```

The backend (`ChatView` in `views.py`) checks whether that message id is already saved:

| Action | Saved |
|---|---|
| New message | the new user message, then its reply |
| Refresh | the user message is already saved; when the new reply is finished, the old reply is deleted and the new one saved (no memory analysis: the message isn't new) |

If the new reply fails, the old one is kept.

---

## How conversation history loads

`ChatApp` loads `GET /api/conversations/<id>/`, which returns the messages in order, and passes them to the runtime as `initialMessages`. Each thread you open gets its own `ChatApp`, which stays mounted (hidden) when you switch away, so its reply keeps streaming. Reloading or closing the page still cuts a reply off.

The LLM receives the newest 10 messages up to the user's message (`HISTORY_LIMIT` in `views.py`), oldest first.

---

## How memory works

### 1. Using what we know (every message)

`context.py` builds the system prompt from:
- the user's **tone**, **language** and **top topics** (`user_preferences`)
- their **top 15 memories**, by importance then newest (`memories`)

### 2. Learning from the user (after every reply)

`analyser.py` runs in a background thread, so the user never waits for it:

```
User's message (only the user's words, never the assistant's reply)
+ their saved memories (top 50, shown with short ids 1, 2, 3…)
   │
   ▼
ONE LLM call  → tone, language, topics
              + memory changes (ADD / UPDATE / DELETE, each fact with an importance)
   │
   ├─► save tone, language, topic counts   → user_preferences
   └─► apply the memory changes            → memories
```

**Conversation titles** (`services/title.py`). A new conversation is called "New Chat". On its first message, the chat reply itself is asked to start with `<title>2–6 words</title>` (no extra LLM call). The backend takes that line off the stream (`TitleSplitter`), saves the title, and sends it at the end of the response (`data: {"title": "..."}` before `[DONE]`). The sidebar updates that thread in place, with no extra request. After every reply the sidebar also moves the thread to the top. If the model doesn't write the tag, the reply is shown unchanged and the title falls back to the first 60 characters of the message. A title the user renamed in the meantime is never overwritten. With `/remember` turned on, using it as a first message titles the chat from the message.

### 3. Importance score (1–10)

The LLM gives each fact a score using this scale (in the analyser prompt):

| Score | Meaning | Example |
|---|---|---|
| 9–10 | Identity, safety, hard constraints | "is allergic to peanuts" |
| 6–8 | Ongoing projects, goals, strong preferences, main skills | "is building a SaaS app" |
| 3–5 | Passing interests | "is curious about Rust" |
| 1–2 | Trivia | "likes the colour blue" |

The LLM writes a one-line `why` before each score, which makes the scores more consistent. The `why` is not saved.

### 4. No duplicates

Because the LLM sees the saved memories in the same call, it decides for each fact in the message:

| Decision | When | Example |
|---|---|---|
| *(left out)* | Already known, even in other words | "uses PostgreSQL" vs saved "uses Postgres" |
| **UPDATE** | Changes a saved memory (keeping details that are still true) | "moved to Bangalore" rewrites "Django developer based in Chennai" |
| **DELETE** | Says an existing memory is no longer true | "gave up on Rust" removes "Is learning Rust" |
| **ADD** | Nothing related exists | "is building a chatbot" |

Safety checks in `parsing.py` (`clean_memory_ops`) before anything is changed:
- Only ids from the list shown to the LLM are accepted. The LLM sees short ids (1, 2, 3…), never database ids.
- Each memory can be changed only once per run.
- At most 3 UPDATE/DELETE per message (`MAX_CHANGES`), so a wrong answer can never wipe the whole list.

### 5. When the LLM fails

- `ask_json()` tries twice.
- If it still fails, nothing is saved from that message, and the error is logged. ADD skips exact duplicates.
- Errors are logged. The console otherwise shows only the model's raw reply to the user (`chat.services.llm`). To also see the message analysed, the profile and `memory ADD / UPDATE / DELETE`, set `LOG_PROFILING=True` in `.env`. Watch the logs with `docker compose logs -f backend`.

### 6. Explicit memories

`/remember <fact>` in the chat stores a memory at importance 9 without calling the LLM. It's a developer feature, **off by default**: set `REMEMBER_COMMAND_ENABLED=True` in `.env` to turn it on. When off, it's treated as a normal message.

---

## How the app talks to the LLM

All LLM calls go through `services/llm.py`:

| Function | Used for | Settings |
|---|---|---|
| `stream_llm(system, messages)` | Chat replies | Model's defaults |
| `ask_json(system, prompt)` | Analyser | Same answer every time (temperature 0), no hidden reasoning first (Ollama `think: false`), 2 tries |

Why the special settings for background tasks:
- **Same answer every time:** the same message should always get the same importance score and the same decision.
- **No hidden reasoning:** some models (like `gemma4`) reason privately before answering. For simple JSON tasks this was slower (14s vs 4s) and sometimes ended with an empty answer.

`parsing.py` (`parse_llm_json`) reads the JSON even if the model adds ```json fences, extra sentences, or `<think>…</think>` text.

### Which models work

| Provider / model | Works? | Notes |
|---|---|---|
| Ollama models (gemma3, gemma4, Llama, Mistral, Qwen…) | ✅ | Tested with all gemma models. Small models (1b, 270m) give poor memories; use ~12b |
| OpenAI-style APIs (Groq, OpenRouter, Together, vLLM, LM Studio) | ✅ | `think` is never sent to these |
| OpenAI regular models (GPT-4o, GPT-4.1) | ✅ | Not tested live (no key in this setup) |
| OpenAI reasoning models (o-series, GPT-5) | ✅ | They reject `temperature`; the code retries without it. Scores may vary slightly |
| Claude, Gemini | Via their OpenAI-compatible URL | Their own native APIs are not supported |

---

## Design decisions worth knowing

- **Learn only from the user's own words.** Earlier versions also read the assistant's reply, and saved the assistant's own statements as "facts" about the user.
- **One background LLM call per message.** It reads the message and the top 50 saved memories, and returns the profile and the memory changes together. Tested on `gemma4:12b`: 3–6s per message, same result on repeated runs. (Earlier versions used a second call to merge facts.)
- **Check everything the LLM returns** (`parsing.py`) before saving. A bad answer is dropped, never stored.
- **Background threads close their own DB connection** (`connection.close()`), otherwise every message leaks a Supabase connection.
- **Custom sidebar instead of assistant-ui's `ThreadListPrimitive`.** The primitive reads threads from the runtime's own thread-list protocol, which `useLocalRuntime` + a REST backend doesn't provide. Using it would render an empty list. Adopting it means implementing that protocol (for example via `useExternalStoreRuntime` with a thread-list adapter).
- **`@assistant-ui/react` is on `^0.15.x`.** Upgrading can change primitive APIs; check the docs before bumping.

---

## Open items / known issues

**Memory quality**
- [ ] Existing memories contain junk from older versions (e.g. "AI Assistant", Hubble facts, near-duplicates). Needs a one-time cleanup command.
- [ ] `tone` and `language` are overwritten from a single message. Require repeated evidence, or analyse every N messages.
- [ ] Pick memories by relevance (pgvector), for the system prompt and for the analyser, instead of top-N by importance. Memories beyond the top 50 can't be updated or deleted today.
- [ ] Importance never changes after saving: no decay over time, no boost when a fact comes up again.
- [ ] A message that both changes a memory and asks a question (e.g. "I moved to Bangalore. Any good co-working spaces?") can produce an UPDATE plus a duplicate ADD ("Lives in Bangalore").
- [ ] The LLM sometimes "updates" a memory to the same text. Harmless, but it uses one of the 3 allowed changes.
- [ ] `/remember` memories can be updated or deleted by the analyser. Add an `is_pinned` flag if they should be locked.

**Performance**
- [ ] Each message costs 1 extra LLM call (~3–6s on `gemma4:12b`) that shares the GPU with chat. Analyse every few messages instead.
- [ ] Chat replies still use `gemma4`'s hidden reasoning, so the first word takes 10–20s. Consider turning it off for chat too.

**Product / privacy**
- [ ] No UI to view or delete memories (the `/api/memories/` endpoint exists).
- [ ] Exclude sensitive attributes (health, religion, etc.) from inference, and let explicit settings override inferred ones.
- [ ] The raw LLM reply is logged, including what the model says to users; consider turning it off when deployed.

**Done**
- [x] Deleted unused `components/ChatWindow.jsx` and `lib/djangoAdapter.js`.
- [x] Regenerate saved a duplicate user message and kept the old reply in history. Refresh now replaces the last reply, and only the last reply has it.
- [ ] There is no Edit button for user messages.
- [x] Chat history sent the *oldest* 40 messages instead of the newest.
- [x] JSON from the LLM failed to parse when wrapped in fences; errors were silently ignored.
- [x] Facts were extracted from assistant text, not only the user's.
- [x] Background threads leaked DB connections.
- [x] Duplicate memories: replaced exact-text check with LLM decisions (ADD / UPDATE / DELETE), now in the same call as the profile.
- [x] Empty LLM answers (hidden reasoning, in-stream errors) now raise a clear error and are retried.
- [x] Removed `profession` and `expertise_level` from the profile.

---

## Prompt snippet for AI assistants

Paste this at the start of a new chat, then add your question:

> I'm working on the project described in README.md (React + Vite + assistant-ui 0.15.x frontend, Django backend, Supabase Postgres, Ollama or OpenAI-style streaming LLM, Docker Compose dev). Streaming is SSE (`data: {"token": "..."}` ... `data: [DONE]`), history loads as a plain message list (Refresh replaces the last reply, no versions). After each reply a background thread learns tone/language/topics/facts from the user's message, in one LLM call that also decides memory changes (ADD/UPDATE/DELETE), applied by `consolidation.py`. All LLM calls go through `services/llm.py` (`stream_llm` for chat, `ask_json` for background JSON tasks). Please respect the design decisions and open items listed in the README. My question: ...
