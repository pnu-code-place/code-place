"""ACM 대회 순위의 AI 조교 벌점 계산"""
from datetime import timedelta

from django.db import transaction

from problem.models import ProblemAIHintLog
from utils.constants import AI_HINT_PENALTY_SEC, ContestRuleType

from .models import ACMContestRank
from .rank_cache import mark_public_rank_cache_stale


def count_ai_hints(user_id, problem_id, until):
    """until 시각까지 보낸 요청 중 답변을 받은 횟수, 실패한 요청은 세지 않음"""
    return ProblemAIHintLog.answered(user_id, problem_id).filter(created_at__lte=until).count()


def sync_ai_hint_penalty(contest, user_id, problem_id):
    """답변이 끝난 뒤 호출, 이미 정답 처리된 문제면 벌점을 다시 계산

    정답 처리 순간에 답변이 아직 나오는 중이던 요청은 그때 세지 못하므로 여기서 채운다.
    횟수를 다시 세어 차이만 더하므로 여러 번 호출해도 결과가 같다.
    """
    if contest.rule_type != ContestRuleType.ACM:
        return False

    with transaction.atomic():
        rank = ACMContestRank.objects.select_for_update().filter(user_id=user_id, contest=contest).first()
        if not rank:
            return False
        info = rank.submission_info.get(str(problem_id))
        if not info or not info.get("is_ac"):
            # 아직 못 푼 문제는 정답 처리될 때 센다
            return False

        accepted_at = contest.start_time + timedelta(seconds=info["ac_time"])
        counted = info.get("ai_hint_number", 0)
        actual = count_ai_hints(user_id, problem_id, accepted_at)
        if actual <= counted:
            return False

        rank.total_time += (actual - counted) * AI_HINT_PENALTY_SEC
        info["ai_hint_number"] = actual
        rank.save(update_fields=["total_time", "submission_info"])
        if contest.real_time_rank:
            contest_id = contest.id
            transaction.on_commit(lambda: mark_public_rank_cache_stale(contest_id))
    return True
