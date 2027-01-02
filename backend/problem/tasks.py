import logging
from django.db import transaction
from django.db.models import F
import celery

from .models import Problem, get_default_week_info
from utils.constants import Difficulty
from utils.shortcuts import CELERY_TASK_ARGS

logger = logging.getLogger(__name__)

DIFFICULTY_GROUPS = [
    [Difficulty.VERYLOW, Difficulty.LOW],
    [Difficulty.MID],
    [Difficulty.HIGH, Difficulty.VERYHIGH],
]


@celery.shared_task(**CELERY_TASK_ARGS())
def update_weekly_stats():
    """Update the weekly statistics of problems.

    This method updates the last week's statistics to the current week,
    resets the current week's statistics, and identifies the most difficult problem
    based on the success rate from the last week.
    It marks the most difficult problem as such and resets the flag for all others.
    """
    with transaction.atomic():
        Problem.objects.update(
            last_week_info=F('curr_week_info'),
            curr_week_info=get_default_week_info(),
            is_most_difficult=False,
        )

        most_difficult_problem = Problem.objects.filter(
            visible=True,
            contest__isnull=True,
            last_week_info__submission__gt=0,
        ).annotate(
            min_success_rate=F('last_week_info__success_rate'),
            submission_count=F('last_week_info__submission'),
        ).order_by('min_success_rate', '-submission_count').first()

        if most_difficult_problem:
            most_difficult_problem.is_most_difficult = True
            most_difficult_problem.save(update_fields=['is_most_difficult'])


def _pick_bonus_problem(difficulty_group, excluded_fields):
    """Randomly pick a public, non-bonus practice problem, avoiding the given fields if possible."""
    candidates = Problem.objects.filter(
        difficulty__in=difficulty_group,
        visible=True,
        contest__isnull=True,
    ).exclude(is_bonus=True).order_by("?")
    return candidates.exclude(field__in=excluded_fields).first() or candidates.first()


def fill_bonus_problem(difficulty):
    """Select a new bonus problem if the group of `difficulty` has no visible one."""
    group = next((group for group in DIFFICULTY_GROUPS if difficulty in group), None)
    if group is None:
        return
    bonus_problems = Problem.objects.filter(is_bonus=True, visible=True, contest__isnull=True)
    if bonus_problems.filter(difficulty__in=group).exists():
        return
    problem = _pick_bonus_problem(group, list(bonus_problems.values_list("field", flat=True)))
    if problem:
        Problem.objects.filter(id=problem.id).update(is_bonus=True)


def replace_hidden_bonus_problems():
    """Replace bonus problems that are no longer shown, keeping the other ones."""
    with transaction.atomic():
        hidden = Problem.objects.select_for_update().filter(is_bonus=True).exclude(
            visible=True, contest__isnull=True)
        lost = list(hidden.values_list("id", "difficulty"))
        Problem.objects.filter(id__in=[problem_id for problem_id, _ in lost]).update(is_bonus=False)
        for _, difficulty in lost:
            fill_bonus_problem(difficulty)


@celery.shared_task(**CELERY_TASK_ARGS())
def update_bonus_problem():
    """Update bonus problems by selecting one problem from each difficulty group.

    This method selects one problem from each difficulty group, ensuring that no two problems
    belong to the same field. If no problems are found in a difficulty group, it allows field overlap.
    It updates the selected problems to be marked as bonus problems and resets the bonus status
    for all other problems.
    """
    selected_problem_ids = list()
    selected_fields = set()

    with transaction.atomic():
        for difficulty in DIFFICULTY_GROUPS:
            selected_problem = _pick_bonus_problem(difficulty, selected_fields)

            if selected_problem:
                selected_problem_ids.append(selected_problem.id)
                selected_fields.add(selected_problem.field)

        Problem.objects.filter(is_bonus=True).update(is_bonus=False)
        Problem.objects.filter(id__in=selected_problem_ids).update(is_bonus=True)
