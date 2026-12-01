import json
import os
from collections import defaultdict

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def read_test_case_info(test_case_id):
    if not test_case_id:
        return None
    try:
        with open(os.path.join(settings.TEST_CASE_DIR, test_case_id, "info"), "rb") as f:
            return f.read()
    except OSError:
        return None


def link_copies(apps, schema_editor):
    Problem = apps.get_model("problem", "Problem")
    rows = list(
        Problem.objects.order_by("create_time", "id").values_list("id", "test_case_id", "title", "description", "samples")
    )
    order = {row[0]: index for index, row in enumerate(rows)}
    parent = {row[0]: row[0] for row in rows}

    def find(problem_id):
        while parent[problem_id] != problem_id:
            parent[problem_id] = parent[parent[problem_id]]
            problem_id = parent[problem_id]
        return problem_id

    def union(a, b):
        root_a, root_b = find(a), find(b)
        if root_a == root_b:
            return
        if order[root_b] < order[root_a]:
            root_a, root_b = root_b, root_a
        parent[root_b] = root_a

    by_test_case = defaultdict(list)
    by_content = defaultdict(list)
    test_case_ids = {}
    for problem_id, test_case_id, title, description, samples in rows:
        test_case_ids[problem_id] = test_case_id
        if test_case_id:
            by_test_case[test_case_id].append(problem_id)
        if title and title.strip() and description and description.strip():
            by_content[(title.strip(), description, json.dumps(samples, sort_keys=True))].append(problem_id)

    for members in by_test_case.values():
        for member in members[1:]:
            union(members[0], member)

    for members in by_content.values():
        first_info = read_test_case_info(test_case_ids[members[0]])
        for member in members[1:]:
            info = read_test_case_info(test_case_ids[member])
            if first_info is not None and info is not None and first_info != info:
                continue
            union(members[0], member)

    copies = defaultdict(list)
    for problem_id in parent:
        root = find(problem_id)
        if root != problem_id:
            copies[root].append(problem_id)
    for root, members in copies.items():
        Problem.objects.filter(id__in=members).update(origin_problem_id=root)


class Migration(migrations.Migration):

    dependencies = [
        ("problem", "0006_problem_legacy_id"),
    ]

    operations = [
        migrations.AddField(
            model_name="problem",
            name="origin_problem",
            field=models.ForeignKey(
                blank=True,
                db_constraint=False,
                null=True,
                on_delete=django.db.models.deletion.DO_NOTHING,
                related_name="+",
                to="problem.problem",
            ),
        ),
        migrations.RunPython(link_copies, migrations.RunPython.noop),
    ]
