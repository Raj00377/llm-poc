# chat/services/consolidation.py
"""
Apply the memory changes the analyser's LLM call decided on:
    ADD    - a new fact                       -> insert a row
    UPDATE - it changes a saved memory        -> rewrite that row
    DELETE - a saved memory is no longer true -> remove that row
The changes are already checked by parsing.clean_memory_ops.
"""
import logging

from django.db import transaction

from chat.models import Conversation, Memory

logger = logging.getLogger(__name__)


def apply_memory_ops(user_id: int, existing: list[Memory], ops: list[dict], conversation_id) -> None:
    """Apply all changes together or not at all. `existing` is the list the LLM saw (id 1 = existing[0])."""
    if not ops:
        return
    conversation = Conversation.objects.filter(id=conversation_id).first()

    with transaction.atomic():
        for op in ops:
            if op["op"] == "ADD":
                if not Memory.objects.filter(user_id=user_id, fact__iexact=op["fact"]).exists():
                    Memory.objects.create(user_id=user_id, fact=op["fact"],
                                          importance=op["importance"], source_conv=conversation)
                    logger.info("memory ADD    %r [%s]", op["fact"], op["importance"])
                continue

            old = existing[op["id"] - 1]  # short id -> real row
            row = Memory.objects.filter(pk=old.pk, user_id=user_id)
            if op["op"] == "UPDATE":
                row.update(fact=op["fact"], importance=op["importance"])
                logger.info("memory UPDATE %r -> %r [%s]", old.fact, op["fact"], op["importance"])
            else:
                row.delete()
                logger.info("memory DELETE %r", old.fact)
