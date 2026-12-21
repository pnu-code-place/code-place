"""관리자 실시간 현황.

Super Admin 이 수업이나 대회 중에 띄워 두고 보는 화면용이다. 화면은 15초마다 다시 묻는다.

- 학생 활동을 보려는 화면이라 관리자 계정의 제출과 AI 질문은 뺀다(AI 조교 현황과 같은 기준).
- AI 질문의 일반, 대회 구분은 `mode` 가 아니라 문제가 대회 문제인지로 나눈다(AI 조교 현황 참고).
- 결과는 10초 캐시한다. 관리자가 여럿 띄워 둬도 10초에 한 번만 계산한다.
- 최근 60분 제출과 AI 질문을 한 번씩만 읽고, 요약, 5분 단위 추이, 막힌 문제를 거기서 함께 계산한다.
- 지금 접속 중인 학생은 `utils/online.py`가 남긴 분 단위 기록으로 센다. 최근 5분 안에 활동한 로그인 학생이다.
"""
from collections import defaultdict
from statistics import median
from datetime import timedelta

from django.db.models.functions import Trim
from django.utils import timezone

from account.decorators import super_admin_required
from account.models import AdminType, User
from contest.models import Contest
from problem.models import Problem, ProblemAIHintLog
from submission.models import JudgeStatus, Submission
from utils.api import APIView
from utils import online
from utils.cache import cache
from utils.constants import CacheKey

from . import infra
from .models import JudgeServer

CACHE_KEY = "admin:realtime_status"
CACHE_SECONDS = 10
RECENT_MINUTES = 10
STUCK_MINUTES = 30
TIMELINE_MINUTES = 60
BUCKET_MINUTES = 5
STUCK_TOP = 5

# 채점이 끝나지 않은 제출은 맞았는지 틀렸는지 아직 모른다
UNFINISHED = {JudgeStatus.PENDING, JudgeStatus.JUDGING}
# shortcut: 기준값은 임의로 정했다. 운영의 채점 소요 시간 분포를 본 뒤 조정한다
SLOW_JUDGE_SECONDS = 10
BUCKETS = TIMELINE_MINUTES // BUCKET_MINUTES


def _bucket_of(t, now):
    """최근 60분을 5분 칸으로 나눈 칸 번호. 왼쪽이 오래된 칸이고, 범위 밖이면 -1"""
    age = max(0.0, (now - t).total_seconds())
    return BUCKETS - 1 - int(age // (BUCKET_MINUTES * 60))


def _bucket_counts(times, now):
    counts = [0] * BUCKETS
    for t in times:
        idx = _bucket_of(t, now)
        if idx >= 0:
            counts[idx] += 1
    return counts


def _turnaround(subs):
    """제출부터 결과가 나올 때까지 걸린 초. 학생이 실제로 기다린 시간이다"""
    return [(s[0], (s[6] - s[0]).total_seconds()) for s in subs if s[6]]


def _bucket_medians(pairs, now):
    buckets = [[] for _ in range(BUCKETS)]
    for t, seconds in pairs:
        idx = _bucket_of(t, now)
        if idx >= 0:
            buckets[idx].append(seconds)
    return [round(median(b), 1) if b else None for b in buckets]


def _submissions(now):
    admin_ids = list(User.objects.exclude(admin_type=AdminType.REGULAR_USER).values_list("id", flat=True))
    return list(
        Submission.objects.filter(create_time__gte=now - timedelta(minutes=TIMELINE_MINUTES))
        .exclude(user_id__in=admin_ids)
        .values_list("create_time", "result", "user_id", "problem_id", "contest_id", "language", "judge_end_time"))


def _ai_logs(now):
    return list(
        ProblemAIHintLog.objects.filter(created_at__gte=now - timedelta(minutes=TIMELINE_MINUTES),
                                        user__admin_type=AdminType.REGULAR_USER)
        .annotate(content=Trim("hint_content")).exclude(content="")
        .values_list("created_at", "user_id", "problem_id", "problem__contest_id"))


def _stuck_problems(subs, logs, now):
    since = now - timedelta(minutes=STUCK_MINUTES)
    stat = defaultdict(lambda: {"submissions": 0, "wrong": 0, "accepted": 0, "users": set()})
    for created, result, user_id, problem_id, *_ in subs:
        if created < since:
            continue
        s = stat[problem_id]
        s["submissions"] += 1
        s["users"].add(user_id)
        if result == JudgeStatus.ACCEPTED:
            s["accepted"] += 1
        elif result not in UNFINISHED:
            s["wrong"] += 1
    top = sorted((pid for pid, s in stat.items() if s["wrong"]),
                 key=lambda pid: (stat[pid]["wrong"], stat[pid]["submissions"]), reverse=True)[:STUCK_TOP]
    asked = defaultdict(int)
    for created, _, problem_id, _ in logs:
        if created >= since:
            asked[problem_id] += 1
    info = {p["id"]: p for p in Problem.objects.filter(id__in=top).values("id", "_id", "title", "contest_id")}
    return [{
        "display_id": info[pid]["_id"],
        "title": info[pid]["title"],
        "contest_id": info[pid]["contest_id"],
        "submissions": stat[pid]["submissions"],
        "wrong": stat[pid]["wrong"],
        "accepted": stat[pid]["accepted"],
        "users": len(stat[pid]["users"]),
        "ai_questions": asked[pid],
    } for pid in top if pid in info]


def collect(now=None):
    now = now or timezone.now()
    recent = now - timedelta(minutes=RECENT_MINUTES)
    subs = _submissions(now)
    logs = _ai_logs(now)

    recent_subs = [s for s in subs if s[0] >= recent]
    by_result = defaultdict(int)
    by_language = defaultdict(int)
    for _, result, _, _, _, language, _ in recent_subs:
        by_result[result] += 1
        by_language[language] += 1
    recent_logs = [log for log in logs if log[0] >= recent]
    turnaround = _turnaround(subs)
    recent_turnaround = [seconds for t, seconds in turnaround if t >= recent]
    judge_median = round(median(recent_turnaround), 1) if recent_turnaround else None

    contest_subs = defaultdict(lambda: {"submissions": 0, "users": set()})
    for _, _, user_id, _, contest_id, *_ in recent_subs:
        if contest_id:
            contest_subs[contest_id]["submissions"] += 1
            contest_subs[contest_id]["users"].add(user_id)
    running = Contest.objects.filter(visible=True, start_time__lte=now, end_time__gt=now).order_by("end_time")

    # 접속 학생은 분 단위로 기록돼 있다. 5분 칸 경계가 제출 추이와 1분 안쪽으로 어긋날 수 있다
    end = online.minute_of(now.timestamp())
    online_users = online.count_users(
        [(end - (BUCKETS - i) * BUCKET_MINUTES + 1, end - (BUCKETS - 1 - i) * BUCKET_MINUTES) for i in range(BUCKETS)])

    today = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    students = User.objects.filter(admin_type=AdminType.REGULAR_USER)

    return {
        "generated_at": timezone.localtime(now).isoformat(),
        "minutes": {"recent": RECENT_MINUTES, "stuck": STUCK_MINUTES, "timeline": TIMELINE_MINUTES,
                    "bucket": BUCKET_MINUTES},
        "submissions": {
            "count": len(recent_subs),
            "users": len({s[2] for s in recent_subs}),
            "accepted": by_result.get(JudgeStatus.ACCEPTED, 0),
            "unfinished": sum(by_result.get(r, 0) for r in UNFINISHED),
            "by_result": [{"result": r, "count": c} for r, c in sorted(by_result.items(), key=lambda x: -x[1])],
            "by_language": [{"language": k, "count": c} for k, c in sorted(by_language.items(), key=lambda x: -x[1])],
        },
        "ai": {
            "questions": len(recent_logs),
            "users": len({log[1] for log in recent_logs}),
            "practice": sum(1 for log in recent_logs if log[3] is None),
            "contest": sum(1 for log in recent_logs if log[3] is not None),
        },
        "online": {"now": online_users[-1], "minutes": BUCKET_MINUTES},
        "timeline": {
            "submissions": _bucket_counts([s[0] for s in subs], now),
            "ai_questions": _bucket_counts([log[0] for log in logs], now),
            "online_users": online_users,
            "judge_seconds": _bucket_medians(turnaround, now),
        },
        "stuck_problems": _stuck_problems(subs, logs, now),
        "judge": {
            "waiting": cache.llen(CacheKey.waiting_queue) or 0,
            "turnaround": {
                "median": judge_median,
                "max": round(max(recent_turnaround), 1) if recent_turnaround else None,
                "slow": judge_median is not None and judge_median >= SLOW_JUDGE_SECONDS,
            },
            "servers": [{
                "hostname": s.hostname,
                "status": s.status,
                "cpu_usage": s.cpu_usage,
                "memory_usage": s.memory_usage,
                "task_number": s.task_number,
            } for s in JudgeServer.objects.filter(is_disabled=False).order_by("hostname")],
        },
        "contests": [{
            "id": c.id,
            "title": c.title,
            "end_time": timezone.localtime(c.end_time).isoformat(),
            "submissions": contest_subs[c.id]["submissions"],
            "users": len(contest_subs[c.id]["users"]),
        } for c in running],
        "infra": infra.collect_cached(),
        "accounts": {
            "signups_today": students.filter(create_time__gte=today).count(),
            "logins_today": students.filter(last_login__gte=today).count(),
        },
    }


class RealtimeStatusAPI(APIView):

    @super_admin_required
    def get(self, request):
        data = cache.get(CACHE_KEY)
        if data is None:
            data = collect()
            cache.set(CACHE_KEY, data, CACHE_SECONDS)
        return self.success(data)
