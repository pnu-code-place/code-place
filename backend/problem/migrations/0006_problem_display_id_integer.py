import hashlib
import json
import os
from collections import defaultdict

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import F

STATUS_FIELDS = ("acm_problems_status", "oi_problems_status")
STATUS_GROUPS = ("problems", "contest_problems")
BATCH_SIZE = 500
RUN_DEFERRED_CHECKS = "SET CONSTRAINTS ALL IMMEDIATE"


def copy_display_id(apps, schema_editor):
    Problem = apps.get_model("problem", "Problem")
    Problem.objects.filter(legacy_id__isnull=True).update(legacy_id=F("_id"))


def test_case_fingerprint(test_case_id):
    if not test_case_id:
        return None
    try:
        files = []
        with os.scandir(os.path.join(settings.TEST_CASE_DIR, test_case_id)) as entries:
            for entry in entries:
                if entry.name == "info" or entry.name.lower().endswith(".zip") or not entry.is_file():
                    continue
                digest = hashlib.sha256()
                with open(entry.path, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        digest.update(chunk)
                files.append((entry.name, digest.hexdigest()))
    except OSError:
        return None
    return tuple(sorted(files)) or None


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
        if len(members) < 2:
            continue
        by_files = defaultdict(list)
        for member in members:
            fingerprint = test_case_fingerprint(test_case_ids[member])
            if fingerprint is not None:
                by_files[fingerprint].append(member)
        for same in by_files.values():
            for member in same[1:]:
                union(same[0], member)

    copies = defaultdict(list)
    for problem_id in parent:
        root = find(problem_id)
        if root != problem_id:
            copies[root].append(problem_id)
    for root, members in copies.items():
        Problem.objects.filter(id__in=members).update(origin_problem_id=root)


def rewrite_title_prefix(title, old_id, new_id, max_length):
    old_prefix = f"[{old_id}]"
    if not title.startswith(old_prefix):
        return None
    new_title = f"[{new_id}]" + title[len(old_prefix):]
    if len(new_title) > max_length:
        return None
    return new_title


def apply_display_ids(apps, new_ids, to_status_value):
    Problem = apps.get_model("problem", "Problem")
    UserProfile = apps.get_model("account", "UserProfile")
    Post = apps.get_model("community", "Post")

    problems = list(Problem.objects.only("id", "_id"))
    old_ids = {problem.id: problem._id for problem in problems}
    for problem in problems:
        problem._id = f"tmp-{problem.id}"
    Problem.objects.bulk_update(problems, ["_id"], batch_size=BATCH_SIZE)
    for problem in problems:
        problem._id = new_ids.get(problem.id, old_ids[problem.id])
    Problem.objects.bulk_update(problems, ["_id"], batch_size=BATCH_SIZE)

    changed_profiles = []
    for profile in UserProfile.objects.only("id", *STATUS_FIELDS).iterator():
        changed = False
        for field in STATUS_FIELDS:
            status = getattr(profile, field) or {}
            for group in STATUS_GROUPS:
                for key, value in (status.get(group) or {}).items():
                    try:
                        new_id = new_ids.get(int(key))
                    except (TypeError, ValueError):
                        continue
                    if new_id is not None and isinstance(value, dict):
                        value["_id"] = to_status_value(new_id)
                        changed = True
        if changed:
            changed_profiles.append(profile)
    UserProfile.objects.bulk_update(changed_profiles, list(STATUS_FIELDS), batch_size=BATCH_SIZE)

    title_max_length = Post._meta.get_field("title").max_length
    changed_posts = []
    for post in Post.objects.filter(problem_id__isnull=False).only("id", "title", "problem_id").iterator():
        if post.problem_id not in new_ids:
            continue
        new_title = rewrite_title_prefix(
            post.title, old_ids.get(post.problem_id), new_ids[post.problem_id], title_max_length
        )
        if new_title is not None:
            post.title = new_title
            changed_posts.append(post)
    Post.objects.bulk_update(changed_posts, ["title"], batch_size=BATCH_SIZE)


def renumber(apps, schema_editor):
    Problem = apps.get_model("problem", "Problem")
    ordered_ids = Problem.objects.order_by("create_time", "id").values_list("id", flat=True)
    new_ids = {problem_id: str(number) for number, problem_id in enumerate(ordered_ids, 1)}
    apply_display_ids(apps, new_ids, int)


def restore_legacy(apps, schema_editor):
    Problem = apps.get_model("problem", "Problem")
    legacy_ids = {
        problem_id: legacy_id for problem_id, legacy_id in Problem.objects.values_list("id", "legacy_id") if legacy_id
    }
    apply_display_ids(apps, legacy_ids, str)


def run_deferred_checks():
    return migrations.RunSQL(RUN_DEFERRED_CHECKS, RUN_DEFERRED_CHECKS)


class Migration(migrations.Migration):

    dependencies = [
        ("problem", "0005_problemaihintlog_mode_student_fields"),
        ("account", "0003_usersolved_algorithm_solved"),
        ("community", "0004_post_visibility"),
    ]

    operations = [
        migrations.AddField(
            model_name="problem",
            name="legacy_id",
            field=models.TextField(null=True),
        ),
        migrations.RunPython(copy_display_id, migrations.RunPython.noop),
        run_deferred_checks(),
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
        run_deferred_checks(),
        migrations.RunPython(renumber, restore_legacy),
        run_deferred_checks(),
        migrations.RemoveField(
            model_name="problem",
            name="is_public",
        ),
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
