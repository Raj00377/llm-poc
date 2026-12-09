import json
from django.db import transaction
from django.http import StreamingHttpResponse, JsonResponse
from django.views import View
from django.contrib.auth.mixins import LoginRequiredMixin
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

from .models import Conversation, Message, UserPreference, Memory
from .services.llm import stream_llm
from .services.context import get_user_context, build_system_prompt
from .services.analyser import analyse_and_update
from .services.history import clean_messages, same_start
from .services.title import INSTRUCTION as TITLE_INSTRUCTION, NEW_TITLE, TitleSplitter

# How many recent messages to send to the LLM as short-term context.
HISTORY_LIMIT = 10

# ── Helpers ────────────────────────────────────────────────────────────────


def json_error(msg, status=400):
    return JsonResponse({"error": msg}, status=status)


def sse(data):
    """One server-sent event line, e.g. data: {"token": "Hi"}"""
    return f"data: {json.dumps(data)}\n\n"


DONE = "data: [DONE]\n\n"


# ── Conversations ──────────────────────────────────────────────────────────


@method_decorator(csrf_exempt, name="dispatch")
class ConversationListView(LoginRequiredMixin, View):
    """GET  /api/conversations/       → list all conversations
    POST /api/conversations/       → create a new conversation"""

    def get(self, request):
        convs = Conversation.objects.filter(user=request.user).values(
            "id", "title", "updated_at"
        )
        return JsonResponse({"conversations": list(convs)})

    def post(self, request):
        conv = Conversation.objects.create(user=request.user, title=NEW_TITLE)
        return JsonResponse({"id": str(conv.id), "title": conv.title}, status=201)


@method_decorator(csrf_exempt, name="dispatch")
class ConversationDetailView(LoginRequiredMixin, View):
    """GET    /api/conversations/<id>/  → messages in conversation
    PATCH  /api/conversations/<id>/  → rename
    DELETE /api/conversations/<id>/  → delete"""

    def _get_conv(self, request, conv_id):
        try:
            return Conversation.objects.get(id=conv_id, user=request.user)
        except Conversation.DoesNotExist:
            return None

    def get(self, request, conv_id):
        conv = self._get_conv(request, conv_id)
        if not conv:
            return json_error("Not found", 404)
        msgs = list(conv.messages.values("id", "role", "content", "created_at"))
        return JsonResponse({"id": str(conv.id), "title": conv.title, "messages": msgs})

    def patch(self, request, conv_id):
        conv = self._get_conv(request, conv_id)
        if not conv:
            return json_error("Not found", 404)
        body = json.loads(request.body)
        conv.title = body.get("title", conv.title)
        conv.save()
        return JsonResponse({"id": str(conv.id), "title": conv.title})

    def delete(self, request, conv_id):
        conv = self._get_conv(request, conv_id)
        if not conv:
            return json_error("Not found", 404)
        conv.delete()
        return JsonResponse({"status": "deleted"})


# ── Chat (streaming) ───────────────────────────────────────────────────────


@method_decorator(csrf_exempt, name="dispatch")
class ChatView(LoginRequiredMixin, View):
    """POST /api/chat/<conversation_id>/
    Body: { "message": "..." }
    Response: text/event-stream  →  data: {"token": "..."}  …  data: [DONE]
    """

    def post(self, request, conv_id):
        body = json.loads(request.body)
        user = request.user

        # New frontend: "messages" = the whole conversation as shown on screen.
        # Older clients: "message" = only the new text.
        shown = None
        if "messages" in body:
            shown = clean_messages(body["messages"])
            if shown is None:
                return json_error("messages is invalid")
            user_msg = shown[-1]["content"]
        else:
            user_msg = body.get("message", "").strip()

        if not user_msg:
            return json_error("message is required")

        # Get or create conversation
        conv, _ = Conversation.objects.get_or_create(
            id=conv_id, defaults={"user": user, "title": NEW_TITLE}
        )
        if conv.user != user:
            return json_error("Forbidden", 403)

        # ── /remember shortcut ───────────────────────────────────────────
        if user_msg.lower().startswith("/remember "):
            fact = user_msg[10:].strip()
            Memory.objects.create(user=user, fact=fact, importance=9, source_conv=conv)
            new_title = None
            if conv.title == NEW_TITLE:  # no LLM reply here, so title it from the message
                conv.title = new_title = user_msg[:60]
                conv.save()

            def ack():
                yield sse({"token": "Got it — I will remember that."})
                if new_title:
                    yield sse({"title": new_title})
                yield DONE

            return StreamingHttpResponse(ack(), content_type="text/event-stream")

        # ── Make the saved conversation match the screen ─────────────────
        saved = list(conv.messages.order_by("created_at"))
        saved_plain = [{"role": m.role, "content": m.content} for m in saved]
        if shown is None:
            shown = saved_plain + [{"role": "user", "content": user_msg}]  # just add at the end

        keep = same_start(saved_plain, shown)
        with transaction.atomic():
            # Delete what's no longer on screen (old reply, or an edited-away version)...
            Message.objects.filter(id__in=[m.id for m in saved[keep:]]).delete()
            # ...and save what's on screen but not saved yet (normally just the new message).
            for m in shown[keep:]:
                Message.objects.create(conversation=conv, role=m["role"], content=m["content"])

        # Regenerate re-sends a message that's already saved: nothing new to learn from.
        is_new_message = keep < len(shown)

        # First message: the reply itself starts with a title (no extra LLM call).
        want_title = conv.title == NEW_TITLE

        # ── Build context ────────────────────────────────────────────────
        # Take the NEWEST messages (descending), then flip back to chronological
        # order, which is what the LLM expects. The current user message is
        # already saved above, so it's always the last item.
        recent = conv.messages.order_by("-created_at").values("role", "content")[
            :HISTORY_LIMIT
        ]
        history = list(reversed(recent))
        ctx = get_user_context(user)
        system = build_system_prompt(ctx) + (TITLE_INSTRUCTION if want_title else "")

        # ── Stream ───────────────────────────────────────────────────────
        def stream():
            full_response = ""
            reply = stream_llm(system=system, messages=history)
            if want_title:
                reply = TitleSplitter(reply)  # takes the <title> line off the reply
            try:
                for token in reply:
                    full_response += token
                    yield sse({"token": token})

                if want_title:
                    title = reply.title or user_msg[:60]
                    # Save it, unless the user renamed the conversation meanwhile.
                    Conversation.objects.filter(pk=conv.pk, title=NEW_TITLE).update(title=title)
                    yield sse({"title": title})  # lets the sidebar show it right away
            except Exception as e:
                yield sse({"error": str(e)})
            finally:
                if full_response:
                    Message.objects.create(
                        conversation=conv,
                        role="assistant",
                        content=full_response,
                    )
                    conv.save(update_fields=["updated_at"])  # sort to top; never overwrite a rename
                    # Learn about the user from what THEY wrote (not the reply).
                    if is_new_message:
                        analyse_and_update(user.id, user_msg, conv.id)

                yield DONE

        response = StreamingHttpResponse(stream(), content_type="text/event-stream")
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"  # disable Nginx buffering
        return response


# ── Preferences ────────────────────────────────────────────────────────────


@method_decorator(csrf_exempt, name="dispatch")
class PreferencesView(LoginRequiredMixin, View):
    """GET /api/preferences/   → current preferences
    PUT /api/preferences/   → save preferences"""

    def get(self, request):
        try:
            p = request.user.preferences
            data = {
                "tone": p.tone,
                "language": p.language,
                "extra": p.extra,
            }
        except UserPreference.DoesNotExist:
            data = {
                "tone": "balanced",
                "language": "English",
                "extra": {},
            }
        return JsonResponse(data)

    def put(self, request):
        body = json.loads(request.body)
        UserPreference.objects.update_or_create(
            user=request.user,
            defaults={
                "tone": body.get("tone", "balanced"),
                "language": body.get("language", "English"),
                "extra": body.get("extra", {}),
            },
        )
        return JsonResponse({"status": "saved"})


# ── Memories ───────────────────────────────────────────────────────────────


@method_decorator(csrf_exempt, name="dispatch")
class MemoriesView(LoginRequiredMixin, View):
    """GET    /api/memories/           → list memories
    DELETE /api/memories/<id>/      → delete one memory"""

    def get(self, request):
        memories = Memory.objects.filter(user=request.user)[:50]
        data = [
            {"id": str(m.id), "fact": m.fact, "importance": m.importance}
            for m in memories
        ]
        return JsonResponse({"memories": data})

    def delete(self, request, memory_id=None):
        if not memory_id:
            return json_error("memory_id required", 400)
        Memory.objects.filter(id=memory_id, user=request.user).delete()
        return JsonResponse({"status": "deleted"})


# ── Auth (simple session-based) ────────────────────────────────────────────


@method_decorator(csrf_exempt, name="dispatch")
class LoginView(View):
    """POST /api/auth/login/   { "username": "...", "password": "..." }"""

    def post(self, request):
        from django.contrib.auth import authenticate, login

        body = json.loads(request.body)
        username = body.get("username", "")
        password = body.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            return JsonResponse({"status": "ok", "username": user.username})
        return json_error("Invalid credentials", 401)


@method_decorator(csrf_exempt, name="dispatch")
class LogoutView(LoginRequiredMixin, View):
    """POST /api/auth/logout/"""

    def post(self, request):
        from django.contrib.auth import logout

        logout(request)
        return JsonResponse({"status": "logged out"})


@method_decorator(csrf_exempt, name="dispatch")
class RegisterView(View):
    """POST /api/auth/register/  { "username": "...", "password": "..." }"""

    def post(self, request):
        from django.contrib.auth import authenticate, login
        from django.contrib.auth.models import User

        body = json.loads(request.body)
        username = body.get("username", "").strip()
        password = body.get("password", "").strip()

        if not username or not password:
            return json_error("username and password required")
        if User.objects.filter(username=username).exists():
            return json_error("Username already taken")

        user = User.objects.create_user(username=username, password=password)
        login(request, user)
        return JsonResponse(
            {"status": "created", "username": user.username}, status=201
        )


@method_decorator(csrf_exempt, name="dispatch")
class MeView(LoginRequiredMixin, View):
    """GET /api/auth/me/  → current user info"""

    def get(self, request):
        return JsonResponse({"username": request.user.username, "id": request.user.id})


@method_decorator(csrf_exempt, name="dispatch")
class FeedbackView(LoginRequiredMixin, View):
    """POST /api/feedback/
    { "message_id": "...", "signal": "regenerate"|"negative"|"positive" }
    """

    def post(self, request):
        body = json.loads(request.body)
        signal = body.get("signal")
        user = request.user

        if signal in ("negative", "regenerate"):
            # Find the message to understand what was disliked
            try:
                msg = Message.objects.get(
                    id=body["message_id"], conversation__user=user
                )
                Memory.objects.create(
                    user=user,
                    fact=f"User was unsatisfied with a '{msg.role}' response — avoid similar style",
                    importance=7,
                    source_conv=msg.conversation,
                )
            except Message.DoesNotExist:
                pass

        elif signal == "positive":
            # Positive signals boost tone confidence — nothing to store yet
            pass

        return JsonResponse({"status": "ok"})
