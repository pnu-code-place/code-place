from datetime import timedelta

from django.db import connection, models, transaction
from django.db.models import Max, Q
from django.utils import timezone
from utils.models import JSONField
from account.models import ProblemPermission, User
from contest.models import Contest
from utils.models import RichTextField
from utils.constants import AIHintMode, Choices, LANGUAGE_NAMES  # noqa


class ProblemAIHintLog(models.Model):
    user = models.ForeignKey("account.User", on_delete=models.CASCADE)
    problem = models.ForeignKey("Problem", on_delete=models.CASCADE)
    hint_content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    # stage: 5단계 힌트(힌트형 대회)
    # chat: 자유 질문(일반 문제, 대화형 대회)
    mode = models.TextField(default=AIHintMode.STAGE)
    student_question = models.TextField(null=True)
    student_code = models.TextField(null=True)
    student_language = models.TextField(null=True)

    # 답변 생성 중인 빈 기록으로 보는 시간, 이보다 오래된 빈 기록은 실패로 보고 세지 않음
    PENDING_SECONDS = 300

    @classmethod
    def answered(cls, user_id, problem_id):
        """답변을 실제로 받은 기록, 실패한 요청은 내용이 비어 있어 제외"""
        return cls.objects.filter(user_id=user_id, problem_id=problem_id).exclude(hint_content="")

    @classmethod
    def used_count(cls, user_id, problem_id, mode):
        """횟수 제한에 쓰는 사용 횟수, 받은 답변과 지금 생성 중인 요청의 합"""
        pending_since = timezone.now() - timedelta(seconds=cls.PENDING_SECONDS)
        return cls.objects.filter(user_id=user_id, problem_id=problem_id, mode=mode).filter(
            ~models.Q(hint_content="") | models.Q(created_at__gte=pending_since)
        ).count()

    class Meta:
        db_table = "problem_ai_hint_log"

        constraints = [
            models.CheckConstraint(
                condition=models.Q(mode__in=AIHintMode.choices()),
                name="problem_ai_hint_log_mode_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(student_language__isnull=True) | models.Q(student_language__in=LANGUAGE_NAMES),
                name="problem_ai_hint_log_language_valid",
            ),
        ]

        indexes = [
            models.Index(fields=['user', 'created_at']),
            models.Index(fields=['problem', 'created_at']),
            models.Index(fields=['user', 'problem', 'created_at']),
        ]


class ProblemTag(models.Model):
    name = models.TextField()

    class Meta:
        db_table = "problem_tag"


class ProblemRuleType(Choices):
    ACM = "ACM"
    OI = "OI"


class ProblemDifficulty(object):
    VERYLOW = "VeryLow"
    LOW = "Low"
    MID = "Mid"
    HIGH = "High"
    VERYHIGH = "VeryHigh"


class ProblemIOMode(Choices):
    standard = "Standard IO"
    file = "File IO"


def _default_io_mode():
    return {"io_mode": ProblemIOMode.standard, "input": "input.txt", "output": "output.txt"}


def get_default_week_info():
    return {'submission': 0, 'accepted': 0, 'success_rate': 0.0, 'solver': []}


LINEAGE_LOCK_NAMESPACE = 7301


class Problem(models.Model):
    # display ID
    _id = models.IntegerField(unique=True)
    legacy_id = models.TextField(null=True)
    origin_problem = models.ForeignKey(
        "self", null=True, blank=True, db_constraint=False, on_delete=models.DO_NOTHING, related_name="+"
    )
    contest = models.ForeignKey(Contest, null=True, on_delete=models.CASCADE)
    contest_order = models.IntegerField(null=True)
    title = models.TextField()
    # HTML
    description = RichTextField()
    input_description = RichTextField()
    output_description = RichTextField()
    # [{input: "test", output: "123"}, {input: "test123", output: "456"}]
    samples = JSONField()
    test_case_id = models.TextField()
    # [{"input_name": "1.in", "output_name": "1.out", "score": 0}]
    test_case_score = JSONField()
    hint = RichTextField(null=True)
    languages = JSONField()
    template = JSONField()
    create_time = models.DateTimeField(auto_now_add=True)
    # we can not use auto_now here
    last_update_time = models.DateTimeField(null=True)
    created_by = models.ForeignKey(User, on_delete=models.CASCADE)
    solved_by = models.ManyToManyField(User, related_name='problem_solved_by', blank=True)
    # ms
    time_limit = models.IntegerField()
    # MB
    memory_limit = models.IntegerField()
    # io mode
    io_mode = JSONField(default=_default_io_mode)
    # special judge related
    spj = models.BooleanField(default=False)
    spj_language = models.TextField(null=True)
    spj_code = models.TextField(null=True)
    spj_version = models.TextField(null=True)
    spj_compile_ok = models.BooleanField(default=False)
    rule_type = models.TextField()
    visible = models.BooleanField(default=True)
    source = models.TextField(null=True)

    # for distribute Problem
    field = models.IntegerField(default=0)
    difficulty = models.TextField()
    tags = models.ManyToManyField(ProblemTag)

    # for OI mode
    total_score = models.IntegerField(default=0)
    submission_number = models.BigIntegerField(default=0)
    accepted_number = models.BigIntegerField(default=0)

    # {JudgeStatus.ACCEPTED: 3, JudgeStaus.WRONG_ANSWER: 11}, the number means count
    statistic_info = JSONField(default=dict)
    share_submission = models.BooleanField(default=False)

    # 지난 주 정보
    last_week_info = models.JSONField(default=get_default_week_info)

    # 이번 주 정보
    curr_week_info = models.JSONField(default=get_default_week_info)

    is_most_difficult = models.BooleanField(default=False)
    is_bonus = models.BooleanField(default=False)

    class Meta:
        db_table = "problem"
        ordering = ("create_time",)

    @staticmethod
    def peek_next_display_id():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT CASE WHEN is_called THEN last_value + 1 ELSE last_value END FROM problem_display_id_seq"
            )
            next_id = cursor.fetchone()[0]
        return next_id

    def save(self, *args, **kwargs):
        if self.pk is not None:
            super().save(*args, **kwargs)
        else:
            self._save_new(*args, **kwargs)

    def _save_new(self, *args, **kwargs):
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT nextval('problem_display_id_seq')")
                self._id = cursor.fetchone()[0]
            if self.contest_id and self.contest_order is None:
                Contest.objects.select_for_update(no_key=True).get(pk=self.contest_id)
                orders = Problem.objects.filter(contest_id=self.contest_id)
                self.contest_order = (orders.aggregate(last=Max("contest_order"))["last"] or 0) + 1
            super().save(*args, **kwargs)

    @classmethod
    def in_contest_order(cls, contest):
        return cls.objects.filter(contest=contest).order_by("contest_order", "_id")

    @property
    def lineage_id(self):
        return self.origin_problem_id or self.id

    @classmethod
    def lineage(cls, lineage_id):
        return cls.objects.filter(Q(id=lineage_id) | Q(origin_problem_id=lineage_id))

    @staticmethod
    def lock_lineage(lineage_id):
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [LINEAGE_LOCK_NAMESPACE, lineage_id])

    def copy_to(self, contest, visible, **overrides):
        tags = list(self.tags.all())
        problem = Problem.objects.get(pk=self.pk)
        problem.pk = None
        problem.legacy_id = None
        problem.origin_problem_id = self.lineage_id
        problem.contest = contest
        problem.contest_order = None
        problem.visible = visible
        problem.is_bonus = False
        problem.submission_number = problem.accepted_number = 0
        problem.statistic_info = {}
        for field, value in overrides.items():
            setattr(problem, field, value)
        problem.save()
        problem.tags.set(tags)
        return problem

    @classmethod
    def practice_problems_for(cls, user):
        problems = cls.objects.filter(contest_id__isnull=True)
        if user.is_authenticated and user.is_admin_role():
            if user.is_super_admin() or user.can_mgmt_all_problem():
                return problems
            if user.problem_permission == ProblemPermission.OWN:
                return problems.filter(models.Q(visible=True) | models.Q(created_by=user))
        return problems.filter(visible=True)

    def add_submission_number(self):
        self.submission_number = models.F("submission_number") + 1
        self.save(update_fields=["submission_number"])

    def add_ac_number(self):
        self.accepted_number = models.F("accepted_number") + 1
        self.save(update_fields=["accepted_number"])

    def calculate_success_rate(self):
        if self.curr_week_info['submission'] != 0:
            self.curr_week_info['success_rate'] = (self.curr_week_info['accepted'] / self.curr_week_info['submission']) \
                                                  * 100
            self.save(update_fields=["curr_week_info"])


class ProblemSet(models.Model):
    """문제집"""
    title = models.TextField()
    description = models.TextField(blank=True, default="")
    visible = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, on_delete=models.CASCADE)
    create_time = models.DateTimeField(auto_now_add=True)
    last_update_time = models.DateTimeField(auto_now=True)
    problems = models.ManyToManyField(Problem, through="ProblemSetItem", related_name="problem_sets")

    class Meta:
        db_table = "problem_set"
        ordering = ("create_time", "id")


class ProblemSetItem(models.Model):
    problem_set = models.ForeignKey(ProblemSet, on_delete=models.CASCADE, related_name="items")
    problem = models.ForeignKey(Problem, on_delete=models.CASCADE)
    item_order = models.PositiveIntegerField()
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "problem_set_item"
        ordering = ("item_order",)
        constraints = [
            models.UniqueConstraint(fields=["problem_set", "problem"], name="problem_set_item_unique"),
        ]
