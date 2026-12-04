# chat/services/parsing.py
"""
Turn the LLM's raw text into clean, checked data before it touches the database.
No Django imports here, so these functions are easy to unit-test.
"""
import json
import re

TONES = {"balanced", "concise", "detailed", "casual", "formal"}


def parse_llm_json(answer: str) -> dict:
    """
    Read the JSON object out of an LLM answer. Handles the usual extras:
    ```json fences, a sentence before/after, or <think>...</think> reasoning.
    """
    answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL)
    start, end = answer.find("{"), answer.rfind("}")
    if start == -1 or end < start:
        raise ValueError(f"No JSON object in LLM answer: {answer[:200]!r}")
    try:
        return json.loads(answer[start : end + 1])
    except json.JSONDecodeError:
        raise ValueError(f"Invalid JSON in LLM answer: {answer[:200]!r}")


def _text(value) -> str | None:
    """A non-empty string, or None (also for placeholders like "null")."""
    if isinstance(value, str) and value.strip().lower() not in {"", "null", "none", "unknown"}:
        return value.strip()
    return None


def _number(value) -> int | None:
    """3 or "3" -> 3. Anything else (including True/False) -> None."""
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _importance(value) -> int:
    """Importance between 1 and 10; 5 if missing or invalid."""
    n = _number(value)
    return 5 if n is None else max(1, min(10, n))


def clean_profile(data) -> dict:
    """Keep only valid tone / language / topics / facts. Drop everything else."""
    if not isinstance(data, dict):
        return {}
    out = {}

    tone = (_text(data.get("tone")) or "").lower()
    if tone in TONES:
        out["tone"] = tone

    language = _text(data.get("language"))
    if language and len(language) <= 50:
        out["language"] = language

    topics = data.get("topics")
    if isinstance(topics, list):
        topics = sorted({t.lower() for t in map(_text, topics) if t})
        if topics:
            out["topics"] = topics

    facts = [
        {"fact": _text(f.get("fact")), "importance": _importance(f.get("importance"))}
        for f in data.get("facts") or []
        if isinstance(f, dict) and _text(f.get("fact"))
    ]
    if facts:
        out["facts"] = facts

    return out


def clean_memory_ops(data, n_existing: int, n_new: int) -> list[dict]:
    """
    Check the LLM's memory decisions before we change the database.

    Keeps:  {"op": "ADD", "fact", "importance"}
            {"op": "UPDATE", "id", "fact", "importance"}
            {"op": "DELETE", "id"}
    Drops NOOPs and anything invalid. Safety rules:
      - ids must be in the list we showed the LLM (1..n_existing)
      - each existing memory can be changed only once
      - at most one change per new fact, so a confused LLM can't wipe everything
    """
    ops = data.get("operations") if isinstance(data, dict) else None
    if not isinstance(ops, list):
        return []

    out = []
    changed_ids = set()

    for op in ops:
        if not isinstance(op, dict):
            continue
        kind = (_text(op.get("op")) or "").upper()
        fact = _text(op.get("fact"))

        if kind == "ADD" and fact:
            out.append({"op": "ADD", "fact": fact, "importance": _importance(op.get("importance"))})
            continue

        if kind not in ("UPDATE", "DELETE") or len(changed_ids) >= n_new:
            continue
        mem_id = _number(op.get("id"))
        if mem_id is None or not 1 <= mem_id <= n_existing or mem_id in changed_ids:
            continue

        if kind == "UPDATE" and fact:
            out.append({"op": "UPDATE", "id": mem_id, "fact": fact,
                        "importance": _importance(op.get("importance"))})
            changed_ids.add(mem_id)
        elif kind == "DELETE":
            out.append({"op": "DELETE", "id": mem_id})
            changed_ids.add(mem_id)

    return out
