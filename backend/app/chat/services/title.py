# chat/services/title.py
"""
Get a conversation title from the chat reply itself (no extra LLM call).

On the first message we ask the model to start its reply with
    <title>Speeding up Django queries</title>
TitleSplitter takes that line off the start of the stream, so the user never sees it.
If the model doesn't write it, the reply passes through unchanged.
"""
from itertools import chain

from chat.services.parsing import clean_title

NEW_TITLE = "New Chat"  # title of a conversation that hasn't got a real one yet

INSTRUCTION = """

This is the first message of a new conversation. The VERY FIRST line of your reply must be
a title wrapped in <title> tags, exactly like this example:
<title>Speeding up Django queries</title>
The tags are required, they are removed before the user sees the reply.
Use 2 to 6 words in the user's language. Then answer normally on the next line."""

OPEN, CLOSE = "<title>", "</title>"
MAX_WAIT = 200  # characters to wait for </title> before giving up


class TitleSplitter:
    """Wraps the streamed reply and takes the title off its start.

        reply = TitleSplitter(stream_llm(...))
        for text in reply:   # the reply without the title
            ...
        reply.title          # the title, or None if the model didn't write one
    """

    def __init__(self, tokens):
        self.tokens = tokens
        self.title = None

    def __iter__(self):
        tokens = iter(self.tokens)

        # 1. Hold back the start of the reply until we know if it begins with a title.
        head = ""
        for piece in tokens:
            head += piece
            if _can_decide(head):
                break
        text, skip_space = self._take_title(head)

        # 2. Pass the rest through, dropping the line break that follows a title.
        for piece in chain([text], tokens):
            if skip_space:
                piece = piece.lstrip()
                skip_space = not piece
            if piece:
                yield piece

    def _take_title(self, head):
        """Return (reply text without the title, whether a title was removed)."""
        start = head.lstrip()
        if not start.startswith(OPEN):
            return head, False
        inside, found, rest = start[len(OPEN):].partition(CLOSE)
        if not found:  # no closing tag: drop the tag, keep the text
            return inside, False
        self.title = clean_title(inside)
        return rest, True


def _can_decide(head):
    """True once the start of the reply shows whether there is a title."""
    start = head.lstrip()
    if OPEN.startswith(start):  # still too short to tell (e.g. "<ti")
        return False
    if not start.startswith(OPEN):  # no title
        return True
    return CLOSE in start or len(start) > MAX_WAIT
