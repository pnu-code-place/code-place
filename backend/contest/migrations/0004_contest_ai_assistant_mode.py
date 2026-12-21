from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contest", "0003_contest_ai_assistant_enabled"),
    ]

    operations = [
        migrations.AddField(
            model_name="contest",
            name="ai_assistant_mode",
            field=models.TextField(default="stage"),
        ),
        migrations.AddField(
            model_name="contest",
            name="ai_assistant_chat_limit",
            field=models.PositiveIntegerField(default=3),
        ),
    ]
