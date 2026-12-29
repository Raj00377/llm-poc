"""
Refresh now replaces the last reply instead of keeping both versions,
so messages are a simple list again and don't need a parent.
"""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("chat", "0003_message_tree"),
    ]

    operations = [
        migrations.RemoveField(model_name="message", name="parent"),
    ]
