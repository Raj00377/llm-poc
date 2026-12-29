"""
Store messages as a tree (parent + client_id), so every version made by
Regenerate or Edit is kept.

Existing conversations are a straight line: each message's parent is the one
saved before it, and its client_id is its database id.
"""
from django.db import migrations, models
import django.db.models.deletion


def link_existing_messages(apps, schema_editor):
    Message = apps.get_model("chat", "Message")
    last = {}  # conversation id → its latest message so far
    for msg in Message.objects.order_by("created_at"):
        msg.client_id = str(msg.id)
        msg.parent = last.get(msg.conversation_id)
        msg.save(update_fields=["client_id", "parent"])
        last[msg.conversation_id] = msg


class Migration(migrations.Migration):

    dependencies = [
        ("chat", "0002_remove_userpreference_profession"),
    ]

    operations = [
        migrations.AddField(
            model_name="message",
            name="client_id",
            field=models.CharField(max_length=64, null=True),
        ),
        migrations.AddField(
            model_name="message",
            name="parent",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="children",
                to="chat.message",
            ),
        ),
        migrations.RunPython(link_existing_messages, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="message",
            name="client_id",
            field=models.CharField(max_length=64),
        ),
        migrations.AddConstraint(
            model_name="message",
            constraint=models.UniqueConstraint(
                fields=("conversation", "client_id"), name="unique_client_id_per_conversation"
            ),
        ),
    ]
