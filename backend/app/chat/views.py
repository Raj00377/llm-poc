import json
import logging

import requests
from django.conf import settings
from django.http import StreamingHttpResponse, JsonResponse
from django.views import View
from django.contrib.auth.mixins import LoginRequiredMixin
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

from .models import Conversation, UserPreference, Memory
from .services.llm import LLMError, stream_llm
from .services.context import get_user_context, build_system_prompt
from .services.analyser import analyse_and_update
from .services.title import INSTRUCTION as TITLE_INSTRUCTION, NEW_TITLE, TitleSplitter

logger = logging.getLogger(__name__)

REPLY_FAILED = "Couldn't get a reply. Please try again."

# How many recent messages to send to the LLM as short-term context.
HISTORY_LIMIT = 10

# ── Helpers ────────────────────────────────────────────────────────────────


def json_error(msg, status=400):
    return JsonResponse({"error": msg}, status=status)


def sse(data):
    """One server-sent event line, e.g. data: {"token": "Hi"}"""
    return f"data: {json.dumps(data)}\n\n"


DONE = "data: [DONE]\n\n"


def is_id(value):
    """A message id from the chat screen."""
    return isinstance(value, str) and 0 < len(value) <= 64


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
        msgs = [
            {"id": m["client_id"], "role": m["role"], "content": m["content"]}
            for m in conv.messages.values("client_id", "role", "content")
        ]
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
    Body: {
      "message": {"id", "content"},  # the user's message to reply to
      "assistant_id": "..."          # the id the screen gave the reply
    }
    Response: text/event-stream  →  data: {"token": "..."}  …  data: [DONE]

    Refresh (only on the last reply) sends the user's message again; the new
    reply replaces the old one.
    """

    def post(self, request, conv_id):
        body = json.loads(request.body)
        user = request.user

        message = body.get("message") or {}
        msg_id, assistant_id = message.get("id"), body.get("assistant_id")
        user_msg = str(message.get("content") or "").strip()
        if not (is_id(msg_id) and is_id(assistant_id)):
            return json_error("message ids are invalid")
        if not user_msg:
            return json_error("message is empty")

        # Get or create conversation
        conv, _ = Conversation.objects.get_or_create(
            id=conv_id, defaults={"user": user, "title": NEW_TITLE}
        )
        if conv.user != user:
            return json_error("Forbidden", 403)

        # ── /remember shortcut ───────────────────────────────────────────
        # Off by default; then it's treated as a normal message.
        if settings.REMEMBER_COMMAND_ENABLED and user_msg.lower().startswith("/remember "):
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

        # ── Save the user's message ──────────────────────────────────────
        # Refresh sends a message that's already saved, so it isn't "new".
        user_row, is_new_message = conv.messages.get_or_create(
            client_id=msg_id, defaults={"role": "user", "content": user_msg}
        )

        # First message: the reply itself starts with a title (no extra LLM call).
        want_title = conv.title == NEW_TITLE

        # ── Build context ────────────────────────────────────────────────
        # The newest messages up to the user's message (not the reply being refreshed), oldest first.
        recent = conv.messages.filter(created_at__lte=user_row.created_at).order_by("-created_at")
        history = [{"role": m.role, "content": m.content} for m in reversed(recent[:HISTORY_LIMIT])]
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
            # The "error" text is shown in the chat, so it never includes technical details.
            except (requests.ConnectionError, requests.Timeout) as e:
                logger.error("Can't reach the model: %s", e)
                yield sse({"error": "The model can't be reached right now. Please try again in a moment."})
            except (requests.RequestException, LLMError) as e:
                logger.error("The model failed to reply: %s", e)
                yield sse({"error": REPLY_FAILED})
            except Exception:
                logger.exception("chat reply failed")  # unexpected: keep the full traceback
                yield sse({"error": REPLY_FAILED})
            finally:
                if full_response:
                    if not is_new_message:  # Refresh: remove the old reply
                        conv.messages.filter(created_at__gt=user_row.created_at).delete()
                    conv.messages.create(client_id=assistant_id, role="assistant", content=full_response)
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
