# chat/services/llm.py
"""
Talk to the LLM. Works with Ollama (/api/chat) and OpenAI-style APIs
(OpenAI, Groq, OpenRouter, ...). Switch provider in .env, no code changes.

    stream_llm(system, messages)  -> chat replies, streamed token by token
    ask_json(system, prompt)      -> background tasks, returns parsed JSON
"""
import json
import logging
import os

import requests

from chat.services.parsing import parse_llm_json

logger = logging.getLogger(__name__)

LLM_API_URL = os.environ.get("LLM_API_URL", "https://api.groq.com/openai/v1/chat/completions")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "llama-3.3-70b-versatile")

IS_OLLAMA = LLM_API_URL.rstrip("/").endswith("/api/chat")
# The model's working notes before it answers are left out of the log unless this is on.
LOG_THINKING = os.environ.get("LLM_LOG_THINKING", "False") == "True"


class LLMError(RuntimeError):
    """The LLM answered, but with an error or with nothing."""


def stream_llm(system: str, messages: list[dict], for_json: bool = False):
    """
    Yield the answer one piece at a time.

    for_json=True is for background JSON tasks: the model gives the same
    answer every time (temperature 0) and answers directly without hidden
    reasoning first (think off, Ollama only). Faster and more reliable.
    """
    payload = {
        "model": LLM_MODEL,
        "stream": True,
        "messages": [{"role": "system", "content": system}, *messages],
    }
    if for_json:
        if IS_OLLAMA:
            payload["options"] = {"temperature": 0}
            payload["think"] = False
        else:
            payload["temperature"] = 0

    print(f"\nLLM request payload: {json.dumps(payload, indent=2)}")  # Debugging

    headers = {"Content-Type": "application/json"}
    if LLM_API_KEY:
        headers["Authorization"] = f"Bearer {LLM_API_KEY}"

    def send():
        return requests.post(LLM_API_URL, json=payload, headers=headers, stream=True, timeout=(5, 180))

    resp = send()

    # Some models (e.g. OpenAI's reasoning models) refuse "temperature": retry without it.
    if resp.status_code == 400 and "temperature" in payload and "temperature" in resp.text:
        resp.close()
        del payload["temperature"]
        resp = send()

    with resp:
        # Only replies to the user are logged, not the background JSON tasks.
        log_raw = not for_json
        if log_raw and not resp.ok:
            logger.info("LLM raw response (HTTP %s):\n%s", resp.status_code, resp.text)
        resp.raise_for_status()
        raw: list[str] = []  # every line exactly as the server sent it
        got_answer = False
        chunk: dict = {}

        try:
            for line in resp.iter_lines():
                line = line.decode("utf-8").strip()
                if not line:
                    continue
                data = line.removeprefix("data:").strip()  # OpenAI-style lines look like "data: {...}"
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:  # e.g. "data: [DONE]"
                    raw.append(line)
                    continue
                if LOG_THINKING or not _is_thinking(chunk):
                    raw.append(line)

                # Some providers report errors inside a normal-looking response.
                if chunk.get("error"):
                    raise LLMError(f"LLM error: {chunk['error']}")

                text = _text_from(chunk)

                if text:
                    got_answer = True
                    yield text

            if not got_answer:
                raise LLMError(f"LLM returned an empty answer (done_reason={chunk.get('done_reason')!r})")
        finally:
            # One entry per reply, also when it was cut off partway.
            if log_raw:
                logger.info("LLM raw response:\n%s", "\n".join(raw))


def _text_from(chunk: dict) -> str:
    """Pull the answer text out of one streamed chunk (OpenAI-style or Ollama)."""
    if chunk.get("choices"):  # OpenAI-style
        return (chunk["choices"][0].get("delta") or {}).get("content") or ""
    return (chunk.get("message") or {}).get("content") or ""  # Ollama


def _is_thinking(chunk: dict) -> bool:
    """True for a chunk that holds only the model's thinking, no answer text."""
    choices = chunk.get("choices")
    part = (choices[0].get("delta") if choices else chunk.get("message")) or {}
    thinking = part.get("thinking") or part.get("reasoning") or part.get("reasoning_content")
    return bool(thinking) and not _text_from(chunk)


def ask_json(system: str, prompt: str):
    """Ask the LLM a question that must be answered in JSON. Tries twice."""
    for attempt in (1, 2):
        try:
            answer = "".join(stream_llm(system, [{"role": "user", "content": prompt}], for_json=True))
            return parse_llm_json(answer)
        except (LLMError, ValueError, requests.RequestException) as exc:
            logger.warning("LLM JSON call failed (attempt %d/2): %s", attempt, exc)
            if attempt == 2:
                raise
