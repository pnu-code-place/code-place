import copy
import datetime
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile

from django.utils import timezone

from contest.models import Contest
from problem.tests import DEFAULT_PROBLEM_DATA, ProblemCreateTestBase
from submission.models import JudgeStatus, Submission
from utils.api.tests import APITestCase


class UserProfileActivityAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.user = self.create_user(email="test@test.com", username="test", password="test1234!")
        self.other_user = self.create_user(
            email="other@test.com",
            username="other",
            password="test1234!",
            login=False,
        )
        problem_data = copy.deepcopy(DEFAULT_PROBLEM_DATA)
        problem_data["_id"] = "ACTIVITY-1"
        self.problem = ProblemCreateTestBase.add_problem(problem_data, self.user)
        self.url = self.reverse("user_profile_activity_api")
        self.current_timezone = timezone.get_current_timezone()
        self.now = timezone.make_aware(
            datetime.datetime(2026, 6, 26, 12, 0),
            self.current_timezone,
        )

    def create_problem(self, problem_id, contest=None):
        problem_data = copy.deepcopy(DEFAULT_PROBLEM_DATA)
        problem_data["_id"] = problem_id
        problem_data["contest"] = contest
        return ProblemCreateTestBase.add_problem(problem_data, self.user)

    def create_submission(self, user, result, created_at, *, problem=None, contest=None):
        submission = Submission.objects.create(
            user_id=user.id,
            username=user.username,
            problem=problem or self.problem,
            code="print(1)",
            language="Python3",
            result=result,
            contest=contest,
        )
        Submission.objects.filter(id=submission.id).update(create_time=created_at)
        return submission

    def create_contest(self):
        contest = Contest.objects.create(
            title="Test Contest",
            description="Test Contest Description",
            real_time_rank=True,
            rule_type="ACM",
            start_time=self.now - datetime.timedelta(days=1),
            end_time=self.now + datetime.timedelta(days=1),
            created_by=self.user,
        )
        return contest

    def test_counts_only_accepted_submissions_for_requested_user(self):
        today = self.now.date()
        yesterday = today - datetime.timedelta(days=1)
        yesterday_at_noon = timezone.make_aware(
            datetime.datetime.combine(yesterday, datetime.time(hour=12)),
            self.current_timezone,
        )

        problem_a = self.create_problem("ACTIVITY-2")
        problem_b = self.create_problem("ACTIVITY-3")
        problem_c = self.create_problem("ACTIVITY-4")

        self.create_submission(self.user, JudgeStatus.ACCEPTED, yesterday_at_noon, problem=problem_a)
        self.create_submission(self.user, JudgeStatus.ACCEPTED, yesterday_at_noon + datetime.timedelta(minutes=5), problem=problem_b)
        self.create_submission(self.user, JudgeStatus.WRONG_ANSWER, yesterday_at_noon + datetime.timedelta(minutes=10), problem=problem_c)
        self.create_submission(self.other_user, JudgeStatus.ACCEPTED, yesterday_at_noon, problem=problem_a)

        with mock.patch("profile.views.oj.timezone.now", return_value=self.now):
            response = self.client.get(self.url, {"username": self.user.username, "days": 7})

        self.assertSuccess(response)
        data = response.data["data"]
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["max_count"], 2)
        self.assertEqual(data["end_date"], today.isoformat())
        self.assertEqual(data["current_streak"], 0)
        self.assertEqual(data["longest_streak"], 1)
        self.assertEqual(data["day_boundary"], "6:00 UTC+9")
        self.assertEqual(data["days"], [{"date": yesterday.isoformat(), "count": 2}])

    def test_excludes_accepted_submissions_outside_requested_window(self):
        old_date = self.now.date() - datetime.timedelta(days=7)
        old_datetime = timezone.make_aware(
            datetime.datetime.combine(old_date, datetime.time(hour=12)),
            self.current_timezone,
        )
        self.create_submission(self.user, JudgeStatus.ACCEPTED, old_datetime)

        with mock.patch("profile.views.oj.timezone.now", return_value=self.now):
            response = self.client.get(self.url, {"username": self.user.username, "days": 7})

        self.assertSuccess(response)
        data = response.data["data"]
        self.assertEqual(data["total"], 0)
        self.assertEqual(data["max_count"], 0)
        self.assertEqual(data["days"], [])

    def test_rejects_invalid_days(self):
        response = self.client.get(self.url, {"username": self.user.username, "days": 0})

        self.assertFailed(response, "days must be between 1 and 366")

    def test_activity_day_changes_at_six_am_kst_and_streaks_are_server_calculated(self):
        today = self.now.date()
        three_days_ago = today - datetime.timedelta(days=3)
        two_days_ago = today - datetime.timedelta(days=2)
        yesterday = today - datetime.timedelta(days=1)

        boundary_problems = [self.create_problem(f"ACTIVITY-{index}") for index in range(2, 6)]

        # 05:59 belongs to the previous activity day; 06:00 starts the new one.
        self.create_submission(
            self.user,
            JudgeStatus.ACCEPTED,
            timezone.make_aware(datetime.datetime.combine(yesterday, datetime.time(hour=5, minute=59)),
                                self.current_timezone),
            problem=boundary_problems[0],
        )
        self.create_submission(
            self.user,
            JudgeStatus.ACCEPTED,
            timezone.make_aware(datetime.datetime.combine(yesterday, datetime.time(hour=6)), self.current_timezone),
            problem=boundary_problems[1],
        )
        self.create_submission(
            self.user,
            JudgeStatus.ACCEPTED,
            timezone.make_aware(datetime.datetime.combine(today, datetime.time(hour=6)), self.current_timezone),
            problem=boundary_problems[2],
        )
        self.create_submission(
            self.user,
            JudgeStatus.ACCEPTED,
            timezone.make_aware(datetime.datetime.combine(three_days_ago, datetime.time(hour=7)),
                                self.current_timezone),
            problem=boundary_problems[3],
        )

        with mock.patch("profile.views.oj.timezone.now", return_value=self.now):
            response = self.client.get(self.url, {"username": self.user.username, "days": 7})

        self.assertSuccess(response)
        data = response.data["data"]
        self.assertEqual(data["current_streak"], 4)
        self.assertEqual(data["longest_streak"], 4)
        self.assertEqual(data["days"], [
            {"date": three_days_ago.isoformat(), "count": 1},
            {"date": two_days_ago.isoformat(), "count": 1},
            {"date": yesterday.isoformat(), "count": 1},
            {"date": today.isoformat(), "count": 1},
        ])

    def test_excludes_contest_submissions_from_activity_count(self):
        contest = self.create_contest()
        contest_problem = self.create_problem("A", contest=contest)
        today = self.now.date()
        yesterday = today - datetime.timedelta(days=1)
        yesterday_at_noon = timezone.make_aware(
            datetime.datetime.combine(yesterday, datetime.time(hour=12)),
            self.current_timezone,
        )

        self.create_submission(self.user, JudgeStatus.ACCEPTED, yesterday_at_noon, problem=contest_problem, contest=contest)
        self.create_submission(self.user, JudgeStatus.ACCEPTED, yesterday_at_noon + datetime.timedelta(minutes=5))

        with mock.patch("profile.views.oj.timezone.now", return_value=self.now):
            response = self.client.get(self.url, {"username": self.user.username, "days": 7})

        self.assertSuccess(response)
        data = response.data["data"]
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["days"], [{"date": yesterday.isoformat(), "count": 1}])

    def test_contest_only_submission_does_not_count_toward_activity(self):
        contest = self.create_contest()
        contest_problem = self.create_problem("A", contest=contest)
        yesterday = self.now.date() - datetime.timedelta(days=1)
        yesterday_at_noon = timezone.make_aware(
            datetime.datetime.combine(yesterday, datetime.time(hour=12)),
            self.current_timezone,
        )
        self.create_submission(self.user, JudgeStatus.ACCEPTED, yesterday_at_noon, problem=contest_problem, contest=contest)

        with mock.patch("profile.views.oj.timezone.now", return_value=self.now):
            response = self.client.get(self.url, {"username": self.user.username, "days": 7})

        self.assertSuccess(response)
        self.assertEqual(response.data["data"]["total"], 0)
        self.assertEqual(response.data["data"]["days"], [])

    def test_counts_repeated_accepted_problem_only_on_first_solved_day(self):
        today = self.now.date()
        two_days_ago = today - datetime.timedelta(days=2)
        two_days_ago_at_noon = timezone.make_aware(
            datetime.datetime.combine(two_days_ago, datetime.time(hour=12)),
            self.current_timezone,
        )
        self.create_submission(self.user, JudgeStatus.ACCEPTED, two_days_ago_at_noon)
        self.create_submission(self.user, JudgeStatus.ACCEPTED, two_days_ago_at_noon + datetime.timedelta(minutes=5))
        self.create_submission(self.user, JudgeStatus.ACCEPTED, two_days_ago_at_noon + datetime.timedelta(days=1))

        with mock.patch("profile.views.oj.timezone.now", return_value=self.now):
            response = self.client.get(self.url, {"username": self.user.username, "days": 7})

        self.assertSuccess(response)
        data = response.data["data"]
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["days"], [{"date": two_days_ago.isoformat(), "count": 1}])

    def test_excludes_problems_already_solved_before_requested_window(self):
        today = self.now.date()
        yesterday_at_noon = timezone.make_aware(
            datetime.datetime.combine(today - datetime.timedelta(days=1), datetime.time(hour=12)),
            self.current_timezone,
        )
        before_window = timezone.make_aware(
            datetime.datetime.combine(today - datetime.timedelta(days=30), datetime.time(hour=12)),
            self.current_timezone,
        )
        self.create_submission(self.user, JudgeStatus.ACCEPTED, before_window)
        self.create_submission(self.user, JudgeStatus.ACCEPTED, yesterday_at_noon)

        with mock.patch("profile.views.oj.timezone.now", return_value=self.now):
            response = self.client.get(self.url, {"username": self.user.username, "days": 7})

        self.assertSuccess(response)
        self.assertEqual(response.data["data"]["total"], 0)
        self.assertEqual(response.data["data"]["days"], [])


class ProfileProblemAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.user = self.create_user(email="problem@test.com", username="problem", password="test1234!")
        problem_data = copy.deepcopy(DEFAULT_PROBLEM_DATA)
        problem_data["_id"] = "PROFILE-PROBLEM-1"
        self.problem = ProblemCreateTestBase.add_problem(problem_data, self.user)
        self.url = self.reverse("profile_problem_api")

    def create_submission(self, result, created_at):
        submission = Submission.objects.create(
            user_id=self.user.id,
            username=self.user.username,
            problem=self.problem,
            code="print(1)",
            language="Python3",
            result=result,
        )
        Submission.objects.filter(id=submission.id).update(create_time=created_at)
        return submission

    def test_returns_all_problem_submissions_in_latest_order(self):
        current_timezone = timezone.get_current_timezone()
        base_time = timezone.make_aware(datetime.datetime(2026, 6, 25, 12, 0), current_timezone)
        older_submission = self.create_submission(JudgeStatus.WRONG_ANSWER, base_time)
        latest_submission = self.create_submission(JudgeStatus.ACCEPTED, base_time + datetime.timedelta(minutes=5))

        response = self.client.get(self.url, {"username": self.user.username})

        self.assertSuccess(response)
        data = response.data["data"]
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["submissionId"], latest_submission.id)
        self.assertEqual(data[0]["id"], self.problem._id)
        self.assertEqual(data[0]["serviceDate"], base_time.date().isoformat())
        self.assertEqual(data[0]["serviceMonth"], "2026-06")
        self.assertEqual(data[0]["status"], JudgeStatus.ACCEPTED)
        self.assertEqual(data[1]["submissionId"], older_submission.id)
        self.assertEqual(data[1]["id"], self.problem._id)
        self.assertEqual(data[1]["status"], JudgeStatus.WRONG_ANSWER)

    def test_returns_service_date_by_six_am_kst_boundary(self):
        before_boundary = datetime.datetime(2026, 6, 26, 20, 59, tzinfo=datetime.timezone.utc)
        after_boundary = datetime.datetime(2026, 6, 26, 21, 0, tzinfo=datetime.timezone.utc)
        self.create_submission(JudgeStatus.ACCEPTED, before_boundary)
        self.create_submission(JudgeStatus.ACCEPTED, after_boundary)

        response = self.client.get(self.url, {"username": self.user.username})

        self.assertSuccess(response)
        data = response.data["data"]
        self.assertEqual(data[0]["serviceDate"], "2026-06-27")
        self.assertEqual(data[0]["serviceMonth"], "2026-06")
        self.assertEqual(data[1]["serviceDate"], "2026-06-26")
        self.assertEqual(data[1]["serviceMonth"], "2026-06")

    def test_filters_problem_field_by_numeric_or_string_value(self):
        current_timezone = timezone.get_current_timezone()
        created_at = timezone.make_aware(datetime.datetime(2026, 6, 25, 12, 0), current_timezone)
        self.create_submission(JudgeStatus.ACCEPTED, created_at)

        numeric_response = self.client.get(self.url, {"username": self.user.username, "field": "0"})
        string_response = self.client.get(self.url, {"username": self.user.username, "field": "implementation"})

        self.assertSuccess(numeric_response)
        self.assertSuccess(string_response)
        self.assertEqual(numeric_response.data["data"], string_response.data["data"])
        self.assertEqual(len(string_response.data["data"]), 1)

    def test_invalid_problem_field_filter_returns_api_error(self):
        response = self.client.get(self.url, {"username": self.user.username, "field": "unknown"})

        self.assertFailed(response, "Invalid field")

    def test_missing_username_returns_api_error(self):
        response = self.client.get(self.url)

        self.assertFailed(response, "username is required")

    def test_unknown_username_returns_api_error(self):
        response = self.client.get(self.url, {"username": "missing"})

        self.assertFailed(response, "User does not exist")

    def test_guest_cannot_access_other_user_problem_submissions(self):
        self.create_submission(JudgeStatus.ACCEPTED, timezone.now())
        self.client.logout()

        response = self.client.get(self.url, {"username": self.user.username})

        self.assertEqual(response.status_code, 401)
        self.assertFailed(response, "Please login first")

    def test_invalid_problem_status_filter_returns_api_error(self):
        response = self.client.get(self.url, {"username": self.user.username, "status": "unknown"})

        self.assertFailed(response, "Invalid status")

    def test_failed_status_filter_excludes_pending_submissions(self):
        current_timezone = timezone.get_current_timezone()
        base_time = timezone.make_aware(datetime.datetime(2026, 6, 25, 12, 0), current_timezone)
        self.create_submission(JudgeStatus.WRONG_ANSWER, base_time)
        self.create_submission(JudgeStatus.PENDING, base_time + datetime.timedelta(minutes=1))
        self.create_submission(JudgeStatus.JUDGING, base_time + datetime.timedelta(minutes=2))

        response = self.client.get(self.url, {"username": self.user.username, "status": "Failed"})

        self.assertSuccess(response)
        data = response.data["data"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["status"], JudgeStatus.WRONG_ANSWER)


class UserProfileDashboardAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.user = self.create_user(email="dash@test.com", username="dash", password="test1234!")
        self.url = self.reverse("user_profile_dashboard_api")

    def test_returns_dashboard_for_existing_user(self):
        response = self.client.get(self.url, {"username": "dash"})

        self.assertSuccess(response)
        self.assertIn("ojStatus", response.data["data"])
        self.assertIn("fieldInfo", response.data["data"])
        self.assertIn("difficultyInfo", response.data["data"])

    def test_missing_username_returns_api_error(self):
        response = self.client.get(self.url)

        self.assertFailed(response, "username is required")

    def test_unknown_username_returns_404_api_error(self):
        response = self.client.get(self.url, {"username": "missing"})

        self.assertEqual(response.status_code, 404)
        self.assertFailed(response, "user does not exist")


class UserProfileAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.create_user(email="other@test.com", username="other", password="test1234!", login=False)
        self.me = self.create_user(email="me@test.com", username="me", password="test1234!")
        self.url = self.reverse("user_profile_api")

    def test_other_user_profile_hides_private_fields(self):
        resp = self.client.get(self.url, {"username": "other"})
        self.assertSuccess(resp)
        data = resp.data["data"]
        self.assertEqual(data["user"], {"id": data["user"]["id"], "username": "other"})
        for field in ("student_id", "real_name", "acm_problems_status", "oi_problems_status"):
            self.assertNotIn(field, data)

    def test_own_profile_keeps_private_fields(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.data["data"]["user"]["email"], "me@test.com")

    def test_other_user_history_hides_contest_submissions(self):
        other = self.create_user(email="owner@test.com", username="owner", password="test1234!", login=False)
        problem_data = copy.deepcopy(DEFAULT_PROBLEM_DATA)
        problem_data["_id"] = "PROFILE-CONTEST-1"
        problem = ProblemCreateTestBase.add_problem(problem_data, other)
        now = timezone.now()
        contest = Contest.objects.create(title="c", description="d", rule_type="ACM", created_by=other,
                                         real_time_rank=True,
                                         start_time=now - datetime.timedelta(days=1),
                                         end_time=now + datetime.timedelta(days=1))
        for contest_id in (None, contest.id):
            Submission.objects.create(user_id=other.id, username=other.username, problem=problem, code="print(1)",
                                      language="Python3", result=JudgeStatus.ACCEPTED, contest_id=contest_id)

        resp = self.client.get(self.reverse("profile_problem_api"), {"username": "owner"})

        self.assertSuccess(resp)
        self.assertEqual(len(resp.data["data"]), 1)

    def test_change_to_taken_username_is_rejected(self):
        resp = self.client.put(self.url, data={"username": "OTHER"})
        self.assertFailed(resp, "이미 사용 중인 닉네임입니다.")

    def test_avatar_must_be_image(self):
        fake = SimpleUploadedFile("a.png", b"<script>alert(1)</script>", content_type="image/png")
        resp = self.client.post(self.reverse("avatar_upload_api"), data={"image": fake})
        self.assertFailed(resp, "Invalid file content")
