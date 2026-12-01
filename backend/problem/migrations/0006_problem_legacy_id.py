from django.db import migrations, models
from django.db.models import F


def copy_display_id(apps, schema_editor):
    Problem = apps.get_model("problem", "Problem")
    Problem.objects.filter(legacy_id__isnull=True).update(legacy_id=F("_id"))


class Migration(migrations.Migration):

    dependencies = [
        ("problem", "0005_problemaihintlog_mode_student_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="problem",
            name="legacy_id",
            field=models.TextField(null=True),
        ),
        migrations.RunPython(copy_display_id, migrations.RunPython.noop),
    ]
