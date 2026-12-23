import ipaddress
import logging

from django.db.models import Q, Count
from django.utils.dateparse import parse_datetime

from account.decorators import login_required, check_contest_permission
from utils.testcase_cache import TestCaseCacheManager
from contest.models import Contest, ContestStatus, ContestRuleType
from judge.tasks import judge_task
from judge.sample_runner import SampleRunError, SampleRunner
from options.options import OptionDefaultValue, SysOptions
from problem.models import Problem, ProblemRuleType
from problem.utils import to_display_id
from utils.api import APIView, validate_serializer
from utils.cache import cache
from utils.captcha import Captcha
from utils.observability_metrics import SUBMISSION_CREATE_OUTCOME_TOTAL
from utils.throttling import TokenBucket
from ..models import JudgeStatus, Submission
from ..serializers import (CreateSubmissionSerializer, SampleRunSerializer, SubmissionModelSerializer, ShareSubmissionSerializer)
from ..serializers import SubmissionSafeModelSerializer, SubmissionListSerializer

logger = logging.getLogger(__name__)


class SubmissionAccessMixin:
    throttle_namespace = ""
    throttle_option = "user"
    throttle_message = "Please wait %d seconds"

    def throttle_config(self):
        config = SysOptions.throttling.get(self.throttle_option)
        return config or OptionDefaultValue.throttling[self.throttle_option]

    def throttling(self, request):
        # 使用 open_api 的请求暂不做限制
        auth_method = getattr(request, "auth_method", "")
        if auth_method == "api_key":
            return

        user_bucket = TokenBucket(key=f"{self.throttle_namespace}{request.user.id}", redis_conn=cache,
                                  **self.throttle_config())
        can_consume, wait = user_bucket.consume()
        if not can_consume:
            return self.throttle_message % (int(wait))

        # ip_bucket = TokenBucket(key=request.session["ip"],
        #                         redis_conn=cache, **SysOptions.throttling["ip"])
        # can_consume, wait = ip_bucket.consume()
        # if not can_consume:
        #     return "Captcha is required"

    @check_contest_permission(check_type="problems")
    def check_contest_permission(self, request):
        contest = self.contest
        if contest.status == ContestStatus.CONTEST_ENDED:
            return self.error("대회가 종료되었습니다.")
        if not request.user.is_contest_admin(contest):
            user_ip = ipaddress.ip_address(request.session.get("ip"))
            if contest.allowed_ip_ranges:
                if not any(user_ip in ipaddress.ip_network(cidr, strict=False) for cidr in contest.allowed_ip_ranges):
                    return self.error("Your IP is not allowed in this contest")


class SubmissionAPI(SubmissionAccessMixin, APIView):

    @staticmethod
    def _record_create_outcome(status, scope):
        SUBMISSION_CREATE_OUTCOME_TOTAL.labels(status=status, scope=scope).inc()

    @validate_serializer(CreateSubmissionSerializer)
    @login_required
    def post(self, request):
        data = request.data
        hide_id = False
        scope = "contest" if data.get("contest_id") else "practice"
        if data.get("contest_id"):
            error = self.check_contest_permission(request)
            if error:
                self._record_create_outcome("contest_permission_denied", scope)
                return error
            contest = self.contest
            if not contest.problem_details_permission(request.user):
                hide_id = True

        if data.get("captcha"):
            if not Captcha(request).check(data["captcha"]):
                self._record_create_outcome("invalid_captcha", scope)
                return self.error("Invalid captcha")
        error = self.throttling(request)
        if error:
            self._record_create_outcome("throttled", scope)
            return self.error(error)

        try:
            if data.get("contest_id"):
                problem = Problem.objects.get(id=data["problem_id"], contest_id=data["contest_id"], visible=True)
            else:
                problem = Problem.objects.get(id=data["problem_id"], contest_id__isnull=True, visible=True)
        except Problem.DoesNotExist:
            self._record_create_outcome("problem_not_found", scope)
            return self.error("Problem not exist")
        if data["language"] not in problem.languages:
            self._record_create_outcome("language_not_allowed", scope)
            return self.error(f"{data['language']} is now allowed in the problem")
        try:
            submission = Submission.objects.create(
                user_id=request.user.id,
                username=request.user.username,
                language=data["language"],
                code=data["code"],
                problem_id=problem.id,
                ip=request.session["ip"],
                contest_id=data.get("contest_id"))
        except Exception:
            self._record_create_outcome("db_error", scope)
            logger.exception("Failed to create submission for problem %s", data["problem_id"])
            raise
        # use this for debug
        # JudgeDispatcher(submission.id, problem.id).judge()

        try:
            judge_task.apply_async(
                args=(submission.id, problem.id),
                headers={"x-request-id": request.request_id},
            )
        except Exception:
            self._record_create_outcome("enqueue_error", scope)
            logger.exception("Failed to enqueue judge task for submission %s", submission.id)
            raise

        self._record_create_outcome("success", scope)
        if hide_id:
            return self.success()
        else:
            return self.success({"submission_id": submission.id})

    @login_required
    def get(self, request):
        submission_id = request.GET.get("id")
        if not submission_id:
            return self.error("Parameter id doesn't exist")
        try:
            submission = Submission.objects.select_related("problem").get(id=submission_id)
        except Submission.DoesNotExist:
            return self.error("Submission doesn't exist")
        if not submission.check_user_permission(request.user):
            return self.error("No permission for this submission")
        if submission.problem.rule_type == ProblemRuleType.OI or request.user.is_admin_role():
            submission_data = SubmissionModelSerializer(submission).data
        else:
            submission_data = SubmissionSafeModelSerializer(submission).data
        if not request.user.is_admin_role():
            submission_data.pop("ip", None)
        # 是否有权限取消共享
        submission_data["can_unshare"] = submission.check_user_permission(request.user, check_share=False)

        if not submission.contest:
            # 연습 문제 제출인 경우 최초로 실패한 테스트 케이스의 Input/Output을 가져옵니다.
            testcase_dir = submission.problem.test_case_id
            testcase_idx = submission.first_failed_tc_idx
            if testcase_idx is not None:
                submission_data["first_failed_tc_io"] = TestCaseCacheManager.get_testcase(testcase_dir, testcase_idx)
            else:
                submission_data["first_failed_tc_io"] = None

        return self.success(submission_data)

    @validate_serializer(ShareSubmissionSerializer)
    @login_required
    def put(self, request):
        """
        share submission
        """
        try:
            submission = Submission.objects.select_related("problem").get(id=request.data["id"])
        except Submission.DoesNotExist:
            return self.error("Submission doesn't exist")
        if not submission.check_user_permission(request.user, check_share=False):
            return self.error("No permission to share the submission")
        if submission.contest and submission.contest.status == ContestStatus.CONTEST_UNDERWAY:
            return self.error("Can not share submission now")
        submission.shared = request.data["shared"]
        submission.save(update_fields=["shared"])
        return self.success()


class SampleRunAPI(SubmissionAccessMixin, APIView):
    throttle_namespace = "sample-run:"
    throttle_option = "sample_run"
    throttle_message = "%d초 후에 다시 실행해주세요."
    LOCK_TIMEOUT = 90

    @login_required
    @validate_serializer(SampleRunSerializer)
    def post(self, request):
        data = request.data
        if data.get("contest_id"):
            error = self.check_contest_permission(request)
            if error:
                return error
            if not self.contest.sample_run_enabled:
                return self.error("이 대회에서는 예제 실행을 사용할 수 없습니다.")
        try:
            problem = Problem.objects.get(
                id=data["problem_id"], contest_id=data.get("contest_id"), visible=True,
            )
        except Problem.DoesNotExist:
            return self.error("Problem not exist")
        if data["language"] not in problem.languages:
            return self.error("이 문제에서 사용할 수 없는 실행 언어입니다.")
        lock_key = f"sample-run-active:{request.user.id}"
        if not cache.add(lock_key, True, timeout=self.LOCK_TIMEOUT):
            return self.error("이미 예제를 실행하고 있습니다. 완료 후 다시 시도해주세요.", status=429)
        try:
            error = self.throttling(request)
            if error:
                return self.error(error, status=429)
            result = SampleRunner(problem, data["language"], data["code"]).run()
        except SampleRunError as error:
            return self.error(str(error), status=503)
        finally:
            cache.delete(lock_key)
        return self.success(result)


class SubmissionListAPI(APIView):

    def get(self, request):
        if not request.GET.get("limit"):
            return self.error("Limit is needed")

        contest_id = request.GET.get("contest_id")
        problem_id = request.GET.get("problem_id")
        myself = request.GET.get("myself")
        result = request.GET.get("result")
        username = request.GET.get("username")

        # contest_id가 있는 경우의 처리
        if contest_id:
            # 일반 사용자는 자신의 제출만 볼 수 있음
            if myself != "1" and not request.user.is_admin_role():
                return self.error("No permission to view all submissions in this contest")

            try:
                contest = Contest.objects.get(id=contest_id, visible=True)
            except Contest.DoesNotExist:
                return self.error("Contest doesn't exist")

            submissions = Submission.objects.filter(contest_id=contest_id).select_related("problem__created_by")

            # 대회 문제 필터링
            if problem_id:
                try:
                    problem = Problem.objects.get(_id=to_display_id(problem_id), contest_id=contest_id, visible=True)
                except Problem.DoesNotExist:
                    return self.error("Problem doesn't exist")
                submissions = submissions.filter(problem=problem)
        else:
            # 기존 로직: 일반 문제 제출
            submissions = Submission.objects.filter(contest_id__isnull=True).select_related("problem__created_by")
            submissions = submissions.filter(
                Q(problem__in=Problem.practice_problems_for(request.user)) | Q(user_id=request.user.id))

            if problem_id:
                try:
                    problem = Problem.practice_problems_for(request.user).get(_id=to_display_id(problem_id))
                except Problem.DoesNotExist:
                    return self.error("Problem doesn't exist")
                submissions = submissions.filter(problem=problem)

        # 사용자 필터링
        if (myself and myself == "1") or not SysOptions.submission_list_show_all:
            submissions = submissions.filter(user_id=request.user.id)
        elif username and not contest_id:    # 대회에서는 username 검색 제한
            submissions = submissions.filter(username__icontains=username)

        if result:
            submissions = submissions.filter(result=result)

        since = request.GET.get("since")
        if since:
            since_dt = parse_datetime(since)
            if since_dt:
                submissions = submissions.filter(create_time__gte=since_dt)

        data = self.paginate_data(request, submissions)
        data["results"] = SubmissionListSerializer(data["results"], many=True, user=request.user).data
        return self.success(data)


class ContestSubmissionListAPI(APIView):

    @check_contest_permission(check_type="submissions")
    def get(self, request):
        if not request.GET.get("limit"):
            return self.error("Limit is needed")

        contest = self.contest
        submissions = Submission.objects.filter(contest_id=contest.id).select_related("problem__created_by")
        problem_id = request.GET.get("problem_id")
        myself = request.GET.get("myself")
        result = request.GET.get("result")
        username = request.GET.get("username")
        if problem_id:
            try:
                problem = Problem.objects.get(_id=to_display_id(problem_id), contest_id=contest.id, visible=True)
            except Problem.DoesNotExist:
                return self.error("Problem doesn't exist")
            submissions = submissions.filter(problem=problem)

        if myself and myself == "1":
            submissions = submissions.filter(user_id=request.user.id)
        elif username:
            submissions = submissions.filter(username__icontains=username)
        if result:
            submissions = submissions.filter(result=result)

        # filter the test submissions submitted before contest start
        if contest.status != ContestStatus.CONTEST_NOT_START:
            submissions = submissions.filter(create_time__gte=contest.start_time)

        # 封榜的时候只能看到自己的提交
        if contest.rule_type == ContestRuleType.ACM:
            if not contest.real_time_rank and not request.user.is_contest_admin(contest):
                submissions = submissions.filter(user_id=request.user.id)

        data = self.paginate_data(request, submissions)
        data["results"] = SubmissionListSerializer(data["results"], many=True, user=request.user).data
        return self.success(data)


class SubmissionExistsAPI(APIView):

    def get(self, request):
        if not request.GET.get("problem_id"):
            return self.error("Parameter error, problem_id is required")
        return self.success(
            request.user.is_authenticated
            and Submission.objects.filter(problem_id=request.GET["problem_id"], user_id=request.user.id).exists())


class SubmissionRankAPI(APIView):

    @login_required
    def get(self, request):
        """제출물의 순위 정보를 반환합니다.

        순위 정보는 다음과 같습니다:
            - solved_rank: 제출자가 문제를 푼 순위 (해당 제출 이전에 문제를 푼 사용자 수 + 1)
            - time_cost_percent: 제출자의 시간 비용이 전체 제출 중 몇 퍼센트인지
            - memory_cost_percent: 제출자의 메모리 비용이 전체 제출 중 몇 퍼센트인지

        이 API는 제출물의 ID를 통해 해당 제출물의 통계 정보를 기반으로 순위를 계산합니다.
        """

        # submission_id 파라미터가 없으면 에러 반환
        submission_id = request.GET.get("submission_id")
        if not submission_id:
            return self.error("Parameter submission_id is required")

        try:
            submission = Submission.objects.get(id=submission_id)
        except Submission.DoesNotExist:
            return self.error("Submission does not exist")

        if submission.contest is not None:
            return self.error("This API is not available for contest submissions")

        if request.user.id != submission.user_id and not request.user.is_admin_role():
            return self.error("No permission for this submission")

        # Submission의 statistic_info가 없으면 에러 반환
        try:
            curr_time_cost = int(submission.statistic_info['time_cost'])
            curr_memory_cost = int(submission.statistic_info['memory_cost'])
        except (KeyError, TypeError, ValueError):
            return self.error("Invalid submission statistic_info")

        base_filter = Q(
            problem_id=submission.problem,
            language=submission.language,
            result=JudgeStatus.ACCEPTED,
        )

        rank_data = Submission.objects.filter(base_filter).aggregate(
            earlier_solved_users=Count(
                'user_id',
                filter=Q(create_time__lt=submission.create_time) & ~Q(user_id=submission.user_id),
                distinct=True,
            ),
            faster_submissions=Count(
                'id',
                filter=Q(statistic_info__time_cost__lt=curr_time_cost, statistic_info__time_cost__isnull=False),
            ),
            total_time_submissions=Count(
                'id',
                filter=Q(statistic_info__time_cost__isnull=False),
            ),
            less_memory_submissions=Count(
                'id',
                filter=Q(statistic_info__memory_cost__lt=curr_memory_cost, statistic_info__memory_cost__isnull=False),
            ),
            total_memory_submissions=Count(
                'id',
                filter=Q(statistic_info__memory_cost__isnull=False),
            ),
        )

        # 순위 계산
        solved_rank = rank_data['earlier_solved_users'] + 1

        # 시간 비용 백분율 계산
        time_total = rank_data['total_time_submissions']
        time_cost_percent = round(rank_data['faster_submissions'] / time_total * 100, 2) if time_total > 0 else 0.0

        # 메모리 비용 백분율 계산
        memory_total = rank_data['total_memory_submissions']
        memory_cost_percent = round(rank_data['less_memory_submissions'] / memory_total *
                                    100, 2) if memory_total > 0 else 0.0

        return self.success({
            'solved_rank': solved_rank,
            'time_cost_percent': time_cost_percent,
            'memory_cost_percent': memory_cost_percent,
        })
