import re
from collections import defaultdict

from django.db import migrations, models


def legacy_order_key(problem):
    if problem.legacy_id is None:
        return 1, [], problem._id
    parts = re.split(r"(\d+)", problem.legacy_id)
    return 0, [int(part) if index % 2 else part.lower() for index, part in enumerate(parts)], problem._id


def fill_contest_order(apps, schema_editor):
    Problem = apps.get_model("problem", "Problem")
    by_contest = defaultdict(list)
    for problem in Problem.objects.filter(contest__isnull=False).only("id", "_id", "legacy_id", "contest_id"):
        by_contest[problem.contest_id].append(problem)

    problems = []
    for members in by_contest.values():
        for order, problem in enumerate(sorted(members, key=legacy_order_key), 1):
            problem.contest_order = order
            problems.append(problem)
    Problem.objects.bulk_update(problems, ["contest_order"], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ("problem", "0006_problem_display_id_integer"),
    ]

    operations = [
        migrations.AddField(
            model_name="problem",
            name="contest_order",
            field=models.IntegerField(null=True),
        ),
        migrations.RunPython(fill_contest_order, migrations.RunPython.noop),
    ]
