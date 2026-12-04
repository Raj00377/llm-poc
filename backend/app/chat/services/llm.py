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
        resp.raise_for_status()
        got_answer = False
        chunk: dict = {}

        for line in resp.iter_lines():
            line = line.decode("utf-8").strip()
            if line.startswith("data:"):  # OpenAI-style lines look like "data: {...}"
                line = line[len("data:"):].strip()
            if not line or line == "[DONE]":
                continue
            try:
                chunk = json.loads(line)
            except json.JSONDecodeError:
                continue

            # Some providers report errors inside a normal-looking response.
            if chunk.get("error"):
                raise LLMError(f"LLM error: {chunk['error']}")

            text = _text_from(chunk)
            if text:
                got_answer = True
                yield text

        if not got_answer:
            raise LLMError(f"LLM returned an empty answer (done_reason={chunk.get('done_reason')!r})")


def _text_from(chunk: dict) -> str:
    """Pull the answer text out of one streamed chunk (OpenAI-style or Ollama)."""
    if chunk.get("choices"):  # OpenAI-style
        return (chunk["choices"][0].get("delta") or {}).get("content") or ""
    return (chunk.get("message") or {}).get("content") or ""  # Ollama


def ask_json(system: str, prompt: str):
    """Ask the LLM a question that must be answered in JSON. Tries twice."""
    for attempt in (1, 2):
        try:
            answer = "".join(stream_llm(system, [{"role": "user", "content": prompt}], for_json=True))
            logger.info(f"\nLLM answer: {answer}")  # Debugging
            return parse_llm_json(answer)
        except (LLMError, ValueError, requests.RequestException) as exc:
            logger.warning("LLM JSON call failed (attempt %d/2): %s", attempt, exc)
            if attempt == 2:
                raise
