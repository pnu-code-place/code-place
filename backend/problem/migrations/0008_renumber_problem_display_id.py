from django.db import migrations

STATUS_FIELDS = ("acm_problems_status", "oi_problems_status")
STATUS_GROUPS = ("problems", "contest_problems")
BATCH_SIZE = 500


def apply_display_ids(apps, new_ids):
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
                    if new_id is not None and isinstance(value, dict) and value.get("_id") != new_id:
                        value["_id"] = new_id
                        changed = True
        if changed:
            changed_profiles.append(profile)
    UserProfile.objects.bulk_update(changed_profiles, list(STATUS_FIELDS), batch_size=BATCH_SIZE)

    changed_posts = []
    for post in Post.objects.filter(problem_id__isnull=False).only("id", "title", "problem_id").iterator():
        old_prefix = f"[{old_ids.get(post.problem_id)}]"
        if post.problem_id in new_ids and post.title.startswith(old_prefix):
            post.title = f"[{new_ids[post.problem_id]}]" + post.title[len(old_prefix):]
            changed_posts.append(post)
    Post.objects.bulk_update(changed_posts, ["title"], batch_size=BATCH_SIZE)


def renumber(apps, schema_editor):
    Problem = apps.get_model("problem", "Problem")
    ordered_ids = Problem.objects.order_by("create_time", "id").values_list("id", flat=True)
    apply_display_ids(apps, {problem_id: str(number) for number, problem_id in enumerate(ordered_ids, 1)})


def restore_legacy(apps, schema_editor):
    Problem = apps.get_model("problem", "Problem")
    apply_display_ids(
        apps,
        {problem_id: legacy_id for problem_id, legacy_id in Problem.objects.values_list("id", "legacy_id") if legacy_id},
    )


class Migration(migrations.Migration):

    dependencies = [
        ("problem", "0007_problem_origin_problem"),
        ("account", "0003_usersolved_algorithm_solved"),
        ("community", "0004_post_visibility"),
    ]

    operations = [
        migrations.RunPython(renumber, restore_legacy),
    ]
