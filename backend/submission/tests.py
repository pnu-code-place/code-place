import copy
from datetime import timedelta
from unittest import mock

from django.utils import timezone

from utils.api.tests import APITestCase
from contest.models import Contest
from contest.tests import DEFAULT_CONTEST_DATA
from problem.tests import DEFAULT_PROBLEM_DATA, ProblemCreateTestBase
from utils.captcha import Captcha
from utils.throttling import TokenBucket

from .models import Submission, JudgeStatus

DEFAULT_SUBMISSION_DATA = {"problem_id": 1, "language": "C++", "code": "#include <iostream>\nint main() { return 0; }"}


class SubmissionCreateTestBase(APITestCase):

    @staticmethod
    def create_submission(user, problem, **kwargs):
        data = {
            "user_id": user.id,
            "username": user.username,
            "language": kwargs.get("language", "C++"),
            "code": kwargs.get("code", "test code"),
            "problem_id": problem.id,
            "ip": kwargs.get("ip", "127.0.0.1"),
            "contest_id": kwargs.get("contest_id", None),
            "result": kwargs.get("result", JudgeStatus.PENDING),
            "statistic_info": kwargs.get("statistic_info", {
                "time_cost": "100",
                "memory_cost": "1024"
            }),
            "shared": kwargs.get("shared", False),
            "first_failed_tc_idx": kwargs.get("first_failed_tc_idx", None)
        }
        return Submission.objects.create(**data)


class SubmissionAPITest(SubmissionCreateTestBase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.url = self.reverse("submission_api")
        self.admin = self.create_super_admin()
        self.user = self.create_user(email="test@test.com", username="test", password="test1234!")
        self.problem = ProblemCreateTestBase.add_problem(DEFAULT_PROBLEM_DATA, self.admin)

    def test_create_submission_success(self):
        data = copy.deepcopy(DEFAULT_SUBMISSION_DATA)
        data["problem_id"] = self.problem.id

        with mock.patch('judge.tasks.judge_task.apply_async'):
            resp = self.client.post(self.url, data=data)
            self.assertSuccess(resp)
            self.assertIn("submission_id", resp.data["data"])

    def test_create_submission_propagates_request_id_to_judge_task(self):
        data = copy.deepcopy(DEFAULT_SUBMISSION_DATA)
        data["problem_id"] = self.problem.id

        with mock.patch('judge.tasks.judge_task.apply_async') as apply_async:
            resp = self.client.post(self.url, data=data, HTTP_X_REQUEST_ID="submission-request-1")

        self.assertSuccess(resp)
        submission = Submission.objects.get(id=resp.data["data"]["submission_id"])
        apply_async.assert_called_once_with(
            args=(submission.id, self.problem.id),
            headers={"x-request-id": "submission-request-1"},
        )

    @mock.patch("submission.views.oj.SUBMISSION_CREATE_OUTCOME_TOTAL")
    def test_create_submission_records_success_outcome(self, outcome_total):
        data = copy.deepcopy(DEFAULT_SUBMISSION_DATA)
        data["problem_id"] = self.problem.id
        labels = mock.Mock()
        outcome_total.labels.return_value = labels

        with mock.patch('judge.tasks.judge_task.apply_async'):
            resp = self.client.post(self.url, data=data)

        self.assertSuccess(resp)
        outcome_total.labels.assert_called_once_with(status="success", scope="practice")
        labels.inc.assert_called_once()

    def test_hidden_problem_preview_cannot_create_submissions(self):
        self.problem.visible = False
        self.problem.save(update_fields=["visible"])
        data = copy.deepcopy(DEFAULT_SUBMISSION_DATA)
        data["problem_id"] = self.problem.id

        with mock.patch("judge.tasks.judge_task.apply_async") as judge_task:
            for user in (self.user, self.admin):
                self.client.force_login(user)
                self.assertFailed(self.client.post(self.url, data=data), "Problem not exist")
            judge_task.assert_not_called()
        self.assertFalse(Submission.objects.filter(problem=self.problem).exists())

    def test_create_submission_nonexistent_problem(self):
        data = copy.deepcopy(DEFAULT_SUBMISSION_DATA)
        data["problem_id"] = 99999

        resp = self.client.post(self.url, data=data)
        self.assertFailed(resp, "Problem not exist")

    @mock.patch("submission.views.oj.SUBMISSION_CREATE_OUTCOME_TOTAL")
    def test_create_submission_records_problem_not_found_outcome(self, outcome_total):
        data = copy.deepcopy(DEFAULT_SUBMISSION_DATA)
        data["problem_id"] = 99999
        labels = mock.Mock()
        outcome_total.labels.return_value = labels

        resp = self.client.post(self.url, data=data)

        self.assertFailed(resp, "Problem not exist")
        outcome_total.labels.assert_called_once_with(status="problem_not_found", scope="practice")
        labels.inc.assert_called_once()

    def test_create_submission_invalid_language(self):
        data = copy.deepcopy(DEFAULT_SUBMISSION_DATA)
        data["problem_id"] = self.problem.id
        data["language"] = "Python"

        resp = self.client.post(self.url, data=data)
        self.assertFailed(resp, "language: Python is not a valid language")

    def test_create_submission_invalid_captcha(self):
        data = copy.deepcopy(DEFAULT_SUBMISSION_DATA)
        data["problem_id"] = self.problem.id
        data["captcha"] = "invalid"

        with mock.patch.object(Captcha, 'check', return_value=False):
            resp = self.client.post(self.url, data=data)
            self.assertFailed(resp, "Invalid captcha")

    def test_create_submission_throttling(self):
        data = copy.deepcopy(DEFAULT_SUBMISSION_DATA)
        data["problem_id"] = self.problem.id

        with mock.patch.object(TokenBucket, 'consume', return_value=(False, 30)):
            resp = self.client.post(self.url, data=data)
            self.assertFailed(resp, "Please wait 30 seconds")

    def test_get_submission_success(self):
        submission = self.create_submission(self.user, self.problem)

        resp = self.client.get(f"{self.url}?id={submission.id}")
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["id"], submission.id)

    def test_get_oi_submission_hides_ip(self):
        self.problem.rule_type = "OI"
        self.problem.save()
        submission = self.create_submission(self.user, self.problem)

        resp = self.client.get(f"{self.url}?id={submission.id}")
        self.assertSuccess(resp)
        self.assertNotIn("ip", resp.data["data"])

    def test_get_submission_nonexistent(self):
        resp = self.client.get(f"{self.url}?id=99999")
        self.assertFailed(resp, "Submission doesn't exist")

    def test_get_submission_no_permission(self):
        other_user = self.create_user(email="other@test.com", username="other", password="test1234!", login=False)
        submission = self.create_submission(other_user, self.problem)

        resp = self.client.get(f"{self.url}?id={submission.id}")
        self.assertFailed(resp, "No permission for this submission")

    def test_get_submission_with_testcase_info(self):
        submission = self.create_submission(self.user, self.problem, first_failed_tc_idx=1)

        with mock.patch('utils.testcase_cache.TestCaseCacheManager.get_testcase', return_value={"input": "1 2"}):
            resp = self.client.get(f"{self.url}?id={submission.id}")
            self.assertSuccess(resp)
            self.assertIn("first_failed_tc_io", resp.data["data"])

    def test_share_submission_success(self):
        submission = self.create_submission(self.user, self.problem)

        data = {"id": submission.id, "shared": True}
        resp = self.client.put(self.url, data=data)
        self.assertSuccess(resp)

    def test_share_submission_no_permission(self):
        other_user = self.create_user(email="other@test.com", username="other", password="test1234!", login=False)
        submission = self.create_submission(other_user, self.problem)

        data = {"id": submission.id, "shared": True}
        resp = self.client.put(self.url, data=data)
        self.assertFailed(resp, "No permission to share the submission")


class ContestSubmissionAPITest(SubmissionCreateTestBase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.user = self.create_user(email="test@test.com", username="test", password="test1234!")
        self.create_super_admin()

        contest_data = copy.deepcopy(DEFAULT_CONTEST_DATA)
        contest_data["start_time"] = timezone.now() - timedelta(hours=1)
        contest_data["end_time"] = timezone.now() + timedelta(hours=1)
        contest_resp = self.client.post(self.reverse("contest_admin_api"), data=contest_data)
        self.assertSuccess(contest_resp)
        self.contest = contest_resp.data["data"]

        self.contest_problem = ProblemCreateTestBase.add_problem(DEFAULT_PROBLEM_DATA, self.user)
        self.contest_problem.contest_id = self.contest["id"]
        self.contest_problem.save()

        self.url = self.reverse("submission_api")

    def test_create_contest_submission_ended(self):
        contest = Contest.objects.get(id=self.contest["id"])
        contest.end_time = timezone.now() - timedelta(hours=1)
        contest.save()

        data = copy.deepcopy(DEFAULT_SUBMISSION_DATA)
        data["problem_id"] = self.contest_problem.id
        data["contest_id"] = self.contest["id"]

        resp = self.client.post(self.reverse("submission_api"), data=data)
        self.assertFailed(resp, "대회가 종료되었습니다.")

    def test_get_contest_submission_list(self):
        submission = self.create_submission(self.user, self.contest_problem, contest_id=self.contest["id"])

        resp = self.client.get(f"{self.reverse('submission_list_api')}?limit=10")
        self.assertSuccess(resp)


class SubmissionListAPITest(SubmissionCreateTestBase):

    def setUp(self):
        super().setUp()
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.admin = self.create_admin()
        self.problem = ProblemCreateTestBase.add_problem(DEFAULT_PROBLEM_DATA, self.admin)
        self.url = self.reverse("submission_list_api")

        # 테스트용 Contest 및 Contest Problem 생성
        contest_data = DEFAULT_CONTEST_DATA.copy()
        contest_data["visible"] = True
        contest_resp = self.client.post(self.reverse("contest_admin_api"), data=contest_data)
        self.assertSuccess(contest_resp)
        self.contest = contest_resp.data["data"]

        # Contest Problem 연결
        self.contest_problem = ProblemCreateTestBase.add_problem(DEFAULT_PROBLEM_DATA, self.admin)
        self.contest_problem.contest_id = self.contest["id"]
        self.contest_problem.visible = True
        self.contest_problem.save()

        self.user = self.create_user(email="user@test.com", username="user", password="test1234!")

    def test_no_limit_param(self):
        resp = self.client.get(self.url)
        self.assertFailed(resp, "Limit is needed")

    def test_hide_others_submissions_of_hidden_problems(self):
        hidden = ProblemCreateTestBase.create_problem_with_custom_field(self.admin, _id="hidden", visible=False)
        admin_submission = self.create_submission(self.admin, hidden)
        own_submission = self.create_submission(self.user, hidden)
        visible_submission = self.create_submission(self.admin, self.problem)

        resp = self.client.get(f"{self.url}?limit=10")
        self.assertSuccess(resp)
        ids = {item["id"] for item in resp.data["data"]["results"]}
        self.assertEqual(ids, {own_submission.id, visible_submission.id})

        self.client.force_login(self.admin)
        resp = self.client.get(f"{self.url}?limit=10")
        ids = {item["id"] for item in resp.data["data"]["results"]}
        self.assertIn(admin_submission.id, ids)

    def test_list_hides_compile_error_of_others(self):
        error = {"err_info": "secret code line", "time_cost": 0, "memory_cost": 0}
        others = self.create_submission(self.admin, self.problem, statistic_info=error)
        own = self.create_submission(self.user, self.problem, statistic_info=error)

        resp = self.client.get(f"{self.url}?limit=10")
        items = {item["id"]: item for item in resp.data["data"]["results"]}
        self.assertNotIn("err_info", items[others.id]["statistic_info"])
        self.assertEqual(items[own.id]["statistic_info"]["err_info"], "secret code line")

    def test_get_submissions_general(self):
        # 유저 제출 생성 (일반 문제)
        submission = self.create_submission(self.user, self.problem)

        resp = self.client.get(f"{self.url}?limit=10")
        self.assertSuccess(resp)
        self.assertTrue("results" in resp.data["data"])
        result = next(
            sub for sub in resp.data["data"]["results"] if sub["id"] == submission.id
        )
        self.assertEqual(result["problem_id"], self.problem._id)

    def test_get_submissions_filtered_by_problem(self):
        # 문제 필터링 테스트 (일반 문제만)
        submission = self.create_submission(self.user, self.problem)

        resp = self.client.get(f"{self.url}?limit=10&problem_id={self.problem._id}")
        self.assertSuccess(resp)
        self.assertTrue(any(sub["id"] == submission.id for sub in resp.data["data"]["results"]))

    def test_get_submissions_filtered_by_result(self):
        submission_accepted = self.create_submission(self.user, self.problem, result=JudgeStatus.ACCEPTED)
        submission_wrong = self.create_submission(self.user, self.problem, result=JudgeStatus.WRONG_ANSWER)

        resp = self.client.get(f"{self.url}?limit=10&result={JudgeStatus.ACCEPTED}")
        self.assertSuccess(resp)
        self.assertTrue(any(sub["id"] == submission_accepted.id for sub in resp.data["data"]["results"]))
        self.assertFalse(any(sub["id"] == submission_wrong.id for sub in resp.data["data"]["results"]))

    def test_get_submissions_filtered_by_username(self):
        # 일반 제출에서 username 필터 테스트
        other_user = self.create_user(email="other@test.com", username="otheruser", password="test1234!", login=False)
        sub1 = self.create_submission(self.user, self.problem)
        sub2 = self.create_submission(other_user, self.problem)

        resp = self.client.get(f"{self.url}?limit=10&username={self.user.username}")
        self.assertSuccess(resp)
        # 결과에 현재 로그인한 user만 포함되어야 함 (SysOptions.submission_list_show_all 설정에 따라 다름)
        # 기본 가정: show_all False이면 자신 제출만 조회됨
        results = resp.data["data"]["results"]
        for sub in results:
            self.assertIn(self.user.username, sub["username"])

    def test_get_submissions_contest_regular_user_no_permission(self):
        # contest_id 지정, myself=0, admin이 아닌 경우 에러 발생
        resp = self.client.get(f"{self.url}?limit=10&contest_id={self.contest['id']}&myself=0")
        self.assertFailed(resp, "No permission to view all submissions in this contest")

    def test_get_submissions_contest_admin_access(self):
        # admin 권한으로 contest submissions 전체조회 가능
        admin = self.admin
        self.client.force_login(admin)

        # Contest Id 포함 리스트 조회
        resp = self.client.get(f"{self.url}?limit=10&contest_id={self.contest['id']}")
        self.assertSuccess(resp)
        self.client.logout()

    def test_get_submissions_contest_myself(self):
        # contest_id 지정, myself=1일때는 조회 성공
        sub = self.create_submission(
            self.user,
            self.contest_problem,
            contest_id=self.contest["id"],
            result=JudgeStatus.ACCEPTED,
        )
        resp = self.client.get(f"{self.url}?limit=10&contest_id={self.contest['id']}&myself=1")
        self.assertSuccess(resp)
        result = next(
            s for s in resp.data["data"]["results"] if s["id"] == sub.id
        )
        self.assertEqual(result["problem_id"], self.contest_problem._id)

    def test_get_submissions_with_problem_not_exist(self):
        # problem_id 지정했으나 존재하지 않는 경우 에러 발생
        resp = self.client.get(f"{self.url}?limit=10&problem_id=9999999")
        self.assertFailed(resp, "Problem doesn't exist")

    # 더 추가할 수 있는 경우
    # - username 필터가 contest_id 있을때 비활성 여부 테스트


class SubmissionExistsAPITest(SubmissionCreateTestBase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.admin = self.create_admin(login=False)
        self.user = self.create_user(email="test@test.com", username="test", password="test1234!")
        self.problem = ProblemCreateTestBase.add_problem(DEFAULT_PROBLEM_DATA, self.admin)
        self.url = self.reverse("submission_exists")

    def test_submission_exists_true(self):
        submission = self.create_submission(self.user, self.problem)

        resp = self.client.get(f"{self.url}?problem_id={self.problem.id}")
        self.assertSuccess(resp)
        self.assertTrue(resp.data["data"])

    def test_submission_exists_no_problem_id(self):
        resp = self.client.get(self.url)
        self.assertFailed(resp, "Parameter error, problem_id is required")


class SubmissionRankAPITest(SubmissionCreateTestBase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")

        # 관리자 생성 및 테스트 컨테스트 생성
        self.admin = self.create_admin()
        contest_data = copy.deepcopy(DEFAULT_CONTEST_DATA)
        contest_data["start_time"] = timezone.now() - timedelta(hours=1)
        contest_data["end_time"] = timezone.now() + timedelta(hours=1)
        contest_resp = self.client.post(self.reverse("contest_admin_api"), data=contest_data)
        self.assertSuccess(contest_resp)
        self.contest = contest_resp.data["data"]

        self.contest_problem = ProblemCreateTestBase.add_problem(DEFAULT_PROBLEM_DATA, self.admin)
        self.contest_problem.contest_id = self.contest["id"]
        self.contest_problem.save()

        self.user = self.create_user(email="test@test.com", username="test", password="test1234!")
        self.problem = ProblemCreateTestBase.add_problem(DEFAULT_PROBLEM_DATA, self.admin)
        self.url = self.reverse("submission_rank_api")

    def test_get_submission_rank_success(self):
        submission = self.create_submission(
            self.user,
            self.problem,
            result=JudgeStatus.ACCEPTED,
            statistic_info={
                "time_cost": 100,
                "memory_cost": 1024
            })

        resp = self.client.get(f"{self.url}?submission_id={submission.id}")
        self.assertSuccess(resp)
        self.assertIn("solved_rank", resp.data["data"])

    def test_statistic_info_invalid(self):
        submission = self.create_submission(
            self.user,
            self.problem,
            result=JudgeStatus.ACCEPTED,
            statistic_info={
                "time_cost": "invalid",
                "memory_cost": "invalid"
            })

        resp = self.client.get(f"{self.url}?submission_id={submission.id}")
        self.assertFailed(resp, "Invalid submission statistic_info")

        # statistic_info가 비어있는 경우
        submission.statistic_info = {}
        submission.save()

        resp = self.client.get(f"{self.url}?submission_id={submission.id}")
        self.assertFailed(resp, "Invalid submission statistic_info")

    def test_reject_contest_problem(self):
        submission = self.create_submission(
            self.user,
            self.contest_problem,
            contest_id=self.contest["id"],
            result=JudgeStatus.ACCEPTED,
            statistic_info={
                "time_cost": 100,
                "memory_cost": 1024
            })

        resp = self.client.get(f"{self.url}?submission_id={submission.id}")
        self.assertFailed(resp, "This API is not available for contest submissions")

    def test_reject_unauthorized_user(self):
        submission = self.create_submission(
            user=self.user,
            problem=self.problem,
            result=JudgeStatus.ACCEPTED,
            statistic_info={
                "time_cost": 100,
                "memory_cost": 1024
            })

        # 다른 유저로 요청
        other_user = self.create_user(
            email="other",
            username="other",
            password="test1234!",
        )

        resp = self.client.get(f"{self.url}?submission_id={submission.id}", user=other_user)
        self.assertFailed(resp, "No permission for this submission")

    def test_get_submission_rank_multiple_users(self):
        # 여러 유저 생성
        user1 = self.create_user(email="user1@test.com", username="user1", password="test1234!")
        user2 = self.create_user(email="user2@test.com", username="user2", password="test1234!")
        user3 = self.create_user(email="user3@test.com", username="user3", password="test1234!")

        problem = self.problem

        # user1: Accepted, time_cost 100, memory_cost 1024, 제출 시각 가장 빠름
        sub1 = self.create_submission(
            user1, problem, result=JudgeStatus.ACCEPTED, statistic_info={
                "time_cost": 100,
                "memory_cost": 1024
            })
        # 인위적으로 생성 시간 조절 (예: sub1가 가장 먼저 제출)
        Submission.objects.filter(id=sub1.id).update(create_time=timezone.now() - timedelta(minutes=10))

        # user2: Accepted, time_cost 200, memory_cost 2048
        sub2 = self.create_submission(
            user2, problem, result=JudgeStatus.ACCEPTED, statistic_info={
                "time_cost": 200,
                "memory_cost": 2048
            })
        Submission.objects.filter(id=sub2.id).update(create_time=timezone.now() - timedelta(minutes=5))

        # user3: Accepted, time_cost 150, memory_cost 1024
        sub3 = self.create_submission(
            user3, problem, result=JudgeStatus.ACCEPTED, statistic_info={
                "time_cost": 150,
                "memory_cost": 1024
            })
        Submission.objects.filter(id=sub3.id).update(create_time=timezone.now() - timedelta(minutes=1))

        # user3의 제출물로 랭크 조회
        resp = self.client.get(f"{self.url}?submission_id={sub3.id}")
        self.assertSuccess(resp)

        data = resp.data["data"]

        # solved_rank: sub1가 10분 전에 제출한 Accepted, sub2는 5분 전, sub3는 1분 전 -> solved_rank = 2 (2명 앞섬)
        self.assertEqual(data["solved_rank"], 3)

        # time_cost ranking:
        # sub1(100), sub3(150), sub2(200) 순
        # sub3의 time_cost는 150, 'time_cost < 150'인것은 sub1(100) 1개 -> rank = 2
        # total_count = 3
        self.assertEqual(data["time_cost_percent"], round(1 / 3 * 100, 2))

        # memory_cost ranking:
        # sub1(1024), sub3(1024), sub2(2048)
        # 'memory_cost < 1024'는 없음 -> rank = 1
        self.assertEqual(data["memory_cost_percent"], round(0 / 3 * 100, 2))

    def test_get_submission_rank_no_submission_id(self):
        resp = self.client.get(self.url)
        self.assertFailed(resp, "Parameter submission_id is required")

    def test_get_submission_rank_nonexistent(self):
        resp = self.client.get(f"{self.url}?submission_id=99999")
        self.assertFailed(resp, "Submission does not exist")

    def test_get_submission_rank_total_zero(self):
        # Accepted된 submission이 없는 상태: 새로 제출 생성 (Accepted 외 상태로)
        submission = self.create_submission(
            self.user, self.problem, result=JudgeStatus.PENDING, statistic_info={
                "time_cost": 100,
                "memory_cost": 1024
            })

        resp = self.client.get(f"{self.url}?submission_id={submission.id}")
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["time_cost_percent"], 0.0)
        self.assertEqual(resp.data["data"]["memory_cost_percent"], 0.0)
