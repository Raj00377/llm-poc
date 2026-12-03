# chat/services/history.py
"""
Keep the saved conversation the same as what the user sees on screen.

The chat screen can show different versions of a conversation (Regenerate,
Edit, and the < 1/2 > arrows). So with every message the frontend sends the
whole conversation as shown, and the backend makes the database match it:

    saved:    Hi | Hello! | Tell me a joke | <old joke>
    on screen Hi | Hello! | Tell me a joke                 (user pressed Regenerate)
              └──── same ────────────────┘   -> delete <old joke>, save nothing new

No Django imports here, so these functions are easy to unit-test.
"""

ROLES = {"user", "assistant"}


def clean_messages(raw) -> list[dict] | None:
    """
    Check the conversation sent by the frontend.
    Returns [{"role", "content"}, ...] or None if it isn't valid.
    The last message must be the user's new message.
    """
    if not isinstance(raw, list) or not raw:
        return None
    out = []
    for m in raw:
        if not isinstance(m, dict) or m.get("role") not in ROLES:
            return None
        content = m.get("content")
        if not isinstance(content, str) or not content.strip():
            return None
        out.append({"role": m["role"], "content": content.strip()})
    if out[-1]["role"] != "user":
        return None
    return out


def same_start(saved: list[dict], shown: list[dict]) -> int:
    """How many messages at the start are the same in both lists."""
    n = 0
    while (
        n < len(saved)
        and n < len(shown)
        and saved[n]["role"] == shown[n]["role"]
        and saved[n]["content"].strip() == shown[n]["content"].strip()
    ):
        n += 1
    return n
