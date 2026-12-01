from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("problem", "0009_remove_problem_is_public"),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name="problem",
            unique_together=set(),
        ),
        migrations.AlterField(
            model_name="problem",
            name="_id",
            field=models.IntegerField(unique=True),
        ),
        migrations.RunSQL(
            sql=[
                "CREATE SEQUENCE problem_display_id_seq OWNED BY problem._id",
                "SELECT setval('problem_display_id_seq', COALESCE((SELECT MAX(_id) FROM problem), 0) + 1, false)",
            ],
            reverse_sql=["DROP SEQUENCE IF EXISTS problem_display_id_seq"],
        ),
    ]
