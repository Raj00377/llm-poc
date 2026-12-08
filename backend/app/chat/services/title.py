# chat/services/title.py
"""
Get a conversation title from the chat reply itself (no extra LLM call).

On the first message we ask the model to start its reply with
    <title>Speeding up Django queries</title>
TitleSplitter takes that line off the start of the stream, so the user never sees it.
If the model doesn't write it, the reply passes through unchanged.
"""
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
    """Feed it the streamed reply piece by piece; it returns the text to show."""

    def __init__(self):
        self.buffer = ""
        self.done = False
        self.title = None
        self.skip_space = False  # drop the line break that follows the title

    def feed(self, piece: str) -> str:
        if self.done:
            if self.skip_space:
                piece = piece.lstrip()
                self.skip_space = not piece
            return piece
        self.buffer += piece
        start = self.buffer.lstrip()

        # Still too short to tell: wait for more.
        if len(start) < len(OPEN) and OPEN.startswith(start):
            return ""
        # The reply doesn't start with a title: show everything as it is.
        if not start.startswith(OPEN):
            return self._finish(self.buffer)

        end = start.find(CLOSE)
        if end == -1:
            if len(start) > MAX_WAIT:  # no closing tag: drop the tag, keep the text
                return self._finish(start[len(OPEN):])
            return ""
        self.title = clean_title(start[len(OPEN):end])
        rest = start[end + len(CLOSE):].lstrip()
        self.skip_space = not rest
        return self._finish(rest)

    def flush(self) -> str:
        """Call when the stream ends: returns anything still held back."""
        if self.done:
            return ""
        start = self.buffer.lstrip()
        return self._finish(start[len(OPEN):] if start.startswith(OPEN) else self.buffer)

    def _finish(self, text: str) -> str:
        self.done = True
        self.buffer = ""
        return text
