from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("problem", "0008_renumber_problem_display_id"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="problem",
            name="is_public",
        ),
    ]
