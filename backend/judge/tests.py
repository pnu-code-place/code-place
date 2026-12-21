from datetime import timedelta
from unittest import mock

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from account.models import UserScore, UserSolved
from conf.models import JudgeServer
from contest.ai_hint_penalty import sync_ai_hint_penalty
from contest.models import ACMContestRank, Contest, ContestRuleType, OIContestRank
from contest.rank_cache import get_contest_rank_queryset
from judge.dispatcher import DispatcherBase, JudgeDispatcher
from judge.tasks import judge_task, cleanup_dead_judge_servers
from problem.models import ProblemAIHintLog
from problem.tests import ProblemCreateTestBase
from submission.models import JudgeStatus
from utils.constants import AI_HINT_PENALTY_SEC, AIHintMode, ProblemField, ProblemScore


class JudgeTaskObservabilityTest(SimpleTestCase):

    @mock.patch("judge.tasks.record_judge_task_outcome")
    @mock.patch("judge.tasks.JudgeDispatcher")
    @mock.patch("judge.tasks.User")
    @mock.patch("judge.tasks.Submission")
    def test_judge_task_records_success_outcome(self, submission_model, user_model, dispatcher, record_outcome):
        submission = mock.Mock(user_id=1, contest_id=None)
        submission_model.objects.get.return_value = submission
        user_model.objects.get.return_value = mock.Mock(is_disabled=False)
        judge_task.run(10, 20)

        dispatcher.assert_called_once_with(10, 20)
        dispatcher.return_value.judge.assert_called_once()
        record_outcome.assert_called_once_with("success", "practice")

    @mock.patch("judge.tasks.record_judge_task_outcome")
    @mock.patch("judge.tasks.JudgeDispatcher")
    @mock.patch("judge.tasks.User")
    @mock.patch("judge.tasks.Submission")
    def test_judge_task_records_disabled_user_outcome(self, submission_model, user_model, dispatcher, record_outcome):
        submission = mock.Mock(user_id=1, contest_id=7)
        submission_model.objects.get.return_value = submission
        user_model.objects.get.return_value = mock.Mock(is_disabled=True)
        judge_task.run(10, 20)

        dispatcher.assert_not_called()
        record_outcome.assert_called_once_with("user_disabled", "contest")


class CleanupDeadJudgeServersTest(TestCase):

    def test_cleanup_dead_judge_servers(self):
        """judge server dead 파드 제거 테스트"""
        JudgeServer.objects.create(
            hostname="dead_server",
            judger_version="1.0.4",
            cpu_core=4,
            memory_usage=80.3,
            cpu_usage=90.5,
            service_url="http://127.0.0.1",
            last_heartbeat=timezone.now() - timedelta(hours=13)
        )
        JudgeServer.objects.create(
            hostname="alive_server",
            judger_version="1.0.4",
            cpu_core=4,
            memory_usage=80.3,
            cpu_usage=90.5,
            service_url="http://127.0.0.1",
            last_heartbeat=timezone.now() - timedelta(hours=6)
        )

        deleted = cleanup_dead_judge_servers.run()

        self.assertEqual(deleted, 1)
        self.assertFalse(JudgeServer.objects.filter(hostname="dead_server").exists())
        self.assertTrue(JudgeServer.objects.filter(hostname="alive_server").exists())


class ContestRankCacheRefreshTest(SimpleTestCase):

    @mock.patch("judge.dispatcher.mark_public_rank_cache_stale")
    @mock.patch("judge.dispatcher.transaction.on_commit")
    @mock.patch("judge.dispatcher.ACMContestRank")
    def test_real_time_rank_cache_is_marked_stale_after_commit(self, rank_model, on_commit, mark_rank_cache_stale):
        dispatcher = JudgeDispatcher.__new__(JudgeDispatcher)
        dispatcher.contest = mock.Mock(id=42, rule_type=ContestRuleType.ACM, real_time_rank=True)
        dispatcher.submission = mock.Mock(user_id=7)
        dispatcher._update_acm_contest_rank = mock.Mock()
        rank = mock.Mock()
        rank_model.objects.select_for_update.return_value.get.return_value = rank

        dispatcher.update_contest_rank()

        dispatcher._update_acm_contest_rank.assert_called_once_with(rank)
        mark_rank_cache_stale.assert_not_called()
        on_commit.assert_called_once()

        callback = on_commit.call_args.args[0]
        callback()

        mark_rank_cache_stale.assert_called_once_with(42)


class UpdateUserScoreTest(SimpleTestCase):

    @mock.patch.object(UserSolved, "save")
    @mock.patch.object(UserScore, "save")
    @mock.patch("judge.dispatcher.transaction")
    @mock.patch("judge.dispatcher.Problem")
    @mock.patch("judge.dispatcher.UserSolved")
    @mock.patch("judge.dispatcher.UserScore")
    def test_every_field_problem_updates_solved_count(self, user_score_model, user_solved_model, problem_model,
                                                      transaction, score_save, solved_save):
        """모든 영역의 문제를 맞혔을 때 영역별 푼 문제 수와 점수가 오류 없이 오르는지 검증"""
        for field, field_name in ProblemField.intToStr.items():
            with self.subTest(field=field_name):
                user_score = UserScore(user_id=1)
                user_solved = UserSolved(user_id=1)
                user_score_model.objects.select_for_update.return_value.get.return_value = user_score
                user_solved_model.objects.select_for_update.return_value.get.return_value = user_solved
                problem_model.objects.get.return_value = mock.Mock(
                    id=10, field=field, difficulty="Low", is_bonus=False, curr_week_info={"solver": [1]})

                dispatcher = JudgeDispatcher.__new__(JudgeDispatcher)
                dispatcher.submission = mock.Mock(user_id=1)
                dispatcher.problem = mock.Mock(id=10)
                dispatcher.update_user_score()

                self.assertEqual(getattr(user_solved, f"{field_name}_solved"), 1)
                self.assertEqual(user_solved.Low_solved, 1)
                self.assertEqual(user_solved.total_solved, 1)
                self.assertEqual(getattr(user_score, f"{field_name}_score"), ProblemScore.score["Low"])


class JudgeServerRoutingTest(TestCase):

    def setUp(self):
        with mock.patch.object(DispatcherBase, "__init__", lambda self: setattr(self, "token", "test_token")):
            self.dispatcher_base = DispatcherBase()

    def test_routing_with_pod_ip(self):
        """Pod IP가 있을 때 K8s Service 대신 개별 Pod IP로 라우팅되는지 검증"""
        server = mock.Mock(
            hostname="judge-pod-abc",
            ip="10.42.1.248",
            service_url="http://judge-server:8080",
        )
        judge_url = self.dispatcher_base._get_target_url(server, "/judge")
        spj_url = self.dispatcher_base._get_target_url(server, "compile_spj")

        self.assertEqual(judge_url, "http://10.42.1.248:8080/judge")
        self.assertEqual(spj_url, "http://10.42.1.248:8080/compile_spj")

    def test_routing_preserves_custom_port(self):
        """service_url에 명시된 포트 번호가 Pod IP URL에도 유지되는지 검증"""
        server = mock.Mock(
            hostname="judge-pod-abc",
            ip="10.42.1.248",
            service_url="http://judge-server:9090",
        )
        url = self.dispatcher_base._get_target_url(server, "/judge")
        self.assertEqual(url, "http://10.42.1.248:9090/judge")

    def test_routing_fallback_when_ip_is_none(self):
        """Pod IP가 None일 때 기존 service_url로 정상 fallback 되는지 검증"""
        server = mock.Mock(
            hostname="legacy-judge",
            ip=None,
            service_url="http://judge-server:8080",
        )
        judge_url = self.dispatcher_base._get_target_url(server, "/judge")
        self.assertEqual(judge_url, "http://judge-server:8080/judge")

    def test_routing_default_port_when_no_port_in_service_url(self):
        """service_url에 포트가 없을 때 기본 포트 8080이 사용되는지 검증"""
        server = mock.Mock(
            hostname="judge-pod-abc",
            ip="10.42.2.100",
            service_url="http://judge-server",
        )
        judge_url = self.dispatcher_base._get_target_url(server, "/judge")
        self.assertEqual(judge_url, "http://10.42.2.100:8080/judge")

    @mock.patch("judge.dispatcher.Submission")
    @mock.patch("judge.dispatcher.Problem")
    @mock.patch("judge.dispatcher.ChooseJudgeServer")
    def test_judge_dispatcher_calls_pod_ip_url(self, mock_choose_server, mock_problem, mock_submission):
        """JudgeDispatcher.judge 실행 시 Pod IP 직통 URL로 HTTP 요청이 전송되는지 검증"""
        mock_submission.objects.get.return_value = mock.Mock(
            id=123, contest_id=None, info=None, result=None, language="C", code="int main() {}"
        )
        mock_problem.objects.get.return_value = mock.Mock(
            id=456, test_case_id="test_case_1", time_limit=1000, memory_limit=128,
            spj=False, spj_version=None, spj_code=None, io_mode={"io_mode": "standard"},
            rule_type="ACM", template={}
        )
        server = mock.Mock(
            hostname="judge-server-pod-xyz",
            ip="10.42.3.15",
            service_url="http://judge-server:8080",
            task_number=1,
        )
        mock_choose_server.return_value.__enter__.return_value = server
        mock_choose_server.return_value.__exit__.return_value = None

        dispatcher = JudgeDispatcher(submission_id=123, problem_id=456)
        with mock.patch.object(dispatcher, "_request", return_value={"err": None, "data": []}) as mock_req:
            with mock.patch.object(dispatcher, "_compute_statistic_info"):
                with mock.patch.object(dispatcher, "update_problem_status"):
                    dispatcher.judge()
                    mock_req.assert_called_once()
                    call_args, _ = mock_req.call_args
                    self.assertEqual(call_args[0], "http://10.42.3.15:8080/judge")

    @mock.patch("judge.dispatcher.requests.post")
    def test_request_timeout(self, mock_post):
        """_request 호출 시 connect 5초, read 300초(5분) 타임아웃이 적용되는지 검증"""
        mock_resp = mock.Mock(status_code=200)
        mock_resp.json.return_value = {"err": None, "data": "ok"}
        mock_post.return_value = mock_resp

        self.dispatcher_base._request("http://10.42.1.100:8080/judge", data={"test": 1})
        mock_post.assert_called_once()
        _, kwargs = mock_post.call_args
        self.assertEqual(kwargs.get("timeout"), (5, 300))


class ACMRankAIHintPenaltyTest(ProblemCreateTestBase):
    """ACM 순위의 총 시간에 AI 조교 사용 벌점이 더해지는지 검증"""

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        admin = self.create_admin(login=False)
        self.user = self.create_user(email="test@test.com", username="test", password="test1234!", login=False)
        self.start_time = timezone.now() - timedelta(hours=2)
        self.contest = Contest.objects.create(
            created_by=admin, title="t", description="d", start_time=self.start_time,
            end_time=self.start_time + timedelta(days=1), rule_type=ContestRuleType.ACM, password="",
            allowed_ip_ranges=[], visible=True, real_time_rank=True, allow_paste=True,
            ai_assistant_enabled=True, ai_assistant_mode=AIHintMode.CHAT,
        )
        self.problem = self.create_problem_with_custom_field(admin, _id="C-900")
        self.problem.contest = self.contest
        self.problem.save(update_fields=["contest"])
        self.rank = ACMContestRank.objects.create(user=self.user, contest=self.contest)

    def _hint(self, minutes_after_start, content="답변", mode=AIHintMode.CHAT):
        log = ProblemAIHintLog.objects.create(
            user=self.user, problem=self.problem, hint_content=content, mode=mode, student_question="질문",
        )
        ProblemAIHintLog.objects.filter(pk=log.pk).update(
            created_at=self.start_time + timedelta(minutes=minutes_after_start))

    def _judge(self, result, minutes_after_start):
        dispatcher = JudgeDispatcher.__new__(JudgeDispatcher)
        dispatcher.contest = self.contest
        dispatcher.contest_id = self.contest.id
        dispatcher.problem = self.problem
        dispatcher.submission = mock.Mock(
            user_id=self.user.id, problem_id=self.problem.id, result=result,
            create_time=self.start_time + timedelta(minutes=minutes_after_start),
        )
        dispatcher._update_acm_contest_rank(self.rank)
        return self.rank.submission_info[str(self.problem.id)]

    def test_accepted_adds_five_minutes_per_answered_hint(self):
        self._hint(10)
        self._hint(20, mode=AIHintMode.STAGE)
        # 답변을 못 받은 요청과 정답 제출 뒤의 사용은 세지 않음
        self._hint(25, content="")
        self._hint(40)

        info = self._judge(JudgeStatus.ACCEPTED, 30)

        self.assertEqual(info["ai_hint_number"], 2)
        self.assertEqual(self.rank.total_time, 30 * 60 + 2 * AI_HINT_PENALTY_SEC)

    def test_penalty_is_added_with_wrong_answer_penalty(self):
        self._judge(JudgeStatus.WRONG_ANSWER, 5)
        self.assertEqual(self.rank.total_time, 0)
        self._hint(10)

        info = self._judge(JudgeStatus.ACCEPTED, 30)

        self.assertEqual(info["ai_hint_number"], 1)
        self.assertEqual(self.rank.total_time, 30 * 60 + 20 * 60 + AI_HINT_PENALTY_SEC)

    def test_no_penalty_without_hint_or_accepted(self):
        self._hint(10)
        info = self._judge(JudgeStatus.WRONG_ANSWER, 20)
        self.assertNotIn("ai_hint_number", info)
        self.assertEqual(self.rank.total_time, 0)

    def test_other_users_hints_are_not_counted(self):
        other = self.create_user(email="other@test.com", username="other", password="test1234!", login=False)
        ProblemAIHintLog.objects.create(
            user=other, problem=self.problem, hint_content="답변", mode=AIHintMode.CHAT, student_question="질문",
        )
        ProblemAIHintLog.objects.filter(user=other).update(created_at=self.start_time + timedelta(minutes=5))

        info = self._judge(JudgeStatus.ACCEPTED, 30)

        self.assertEqual(info["ai_hint_number"], 0)
        self.assertEqual(self.rank.total_time, 30 * 60)

    def test_stage_contest_gets_same_penalty_as_chat_contest(self):
        """힌트형 대회도 대화형과 똑같이 1회당 5분"""
        Contest.objects.filter(pk=self.contest.pk).update(ai_assistant_mode=AIHintMode.STAGE)
        self.contest.refresh_from_db()
        for minute in (5, 10, 15):
            self._hint(minute, content="[1단계] 힌트", mode=AIHintMode.STAGE)

        info = self._judge(JudgeStatus.ACCEPTED, 30)

        self.assertEqual(info["ai_hint_number"], 3)
        self.assertEqual(self.rank.total_time, 30 * 60 + 3 * AI_HINT_PENALTY_SEC)

    def test_penalty_is_per_problem(self):
        """다른 문제에서 쓴 횟수는 이 문제 벌점에 들어가지 않음"""
        other_problem = self.create_problem_with_custom_field(self.problem.created_by, _id="C-901")
        other_problem.contest = self.contest
        other_problem.save(update_fields=["contest"])
        log = ProblemAIHintLog.objects.create(
            user=self.user, problem=other_problem, hint_content="답변", mode=AIHintMode.CHAT, student_question="질문",
        )
        ProblemAIHintLog.objects.filter(pk=log.pk).update(created_at=self.start_time + timedelta(minutes=5))
        self._hint(10)

        info = self._judge(JudgeStatus.ACCEPTED, 30)

        self.assertEqual(info["ai_hint_number"], 1)
        self.assertEqual(self.rank.total_time, 30 * 60 + AI_HINT_PENALTY_SEC)

    def test_penalty_applies_through_rank_update_entry(self):
        """채점 뒤 호출되는 순위 갱신 진입점에서도 벌점이 반영되고 저장됨"""
        self._hint(10)
        dispatcher = JudgeDispatcher.__new__(JudgeDispatcher)
        dispatcher.contest = self.contest
        dispatcher.contest_id = self.contest.id
        dispatcher.problem = self.problem
        dispatcher.submission = mock.Mock(
            user_id=self.user.id, problem_id=self.problem.id, result=JudgeStatus.ACCEPTED,
            create_time=self.start_time + timedelta(minutes=30),
        )

        dispatcher.update_contest_rank()

        self.rank.refresh_from_db()
        self.assertEqual(self.rank.accepted_number, 1)
        self.assertEqual(self.rank.total_time, 30 * 60 + AI_HINT_PENALTY_SEC)
        self.assertEqual(self.rank.submission_info[str(self.problem.id)]["ai_hint_number"], 1)

    def test_oi_rank_ignores_ai_hints(self):
        """OI 순위는 점수 합계만 쓰고 AI 조교 기록의 영향을 받지 않음"""
        Contest.objects.filter(pk=self.contest.pk).update(rule_type=ContestRuleType.OI)
        self.contest.refresh_from_db()
        self._hint(10)
        self._hint(20, mode=AIHintMode.STAGE)
        dispatcher = JudgeDispatcher.__new__(JudgeDispatcher)
        dispatcher.contest = self.contest
        dispatcher.contest_id = self.contest.id
        dispatcher.problem = self.problem
        dispatcher.submission = mock.Mock(
            user_id=self.user.id, problem_id=self.problem.id, result=JudgeStatus.PARTIALLY_ACCEPTED,
            statistic_info={"score": 80}, create_time=self.start_time + timedelta(minutes=30),
        )

        dispatcher.update_contest_rank()

        rank = OIContestRank.objects.get(user=self.user, contest=self.contest)
        self.assertEqual(rank.total_score, 80)
        self.assertEqual(rank.submission_info, {str(self.problem.id): 80})


class ACMRankAIHintPenaltySyncTest(ACMRankAIHintPenaltyTest):
    """답변이 나오는 중에 정답 처리된 경우, 답변이 끝난 뒤 벌점이 채워지는지 검증"""

    def _pending_hint(self, minutes_after_start):
        log = ProblemAIHintLog.objects.create(
            user=self.user, problem=self.problem, hint_content="", mode=AIHintMode.CHAT, student_question="질문",
        )
        ProblemAIHintLog.objects.filter(pk=log.pk).update(
            created_at=self.start_time + timedelta(minutes=minutes_after_start))
        return log

    def _finish(self, log):
        log.hint_content = "답변"
        log.save(update_fields=["hint_content"])
        return sync_ai_hint_penalty(self.contest, self.user.id, self.problem.id)

    def _saved_rank(self):
        return ACMContestRank.objects.get(pk=self.rank.pk)

    def test_hint_answered_after_accepted_adds_penalty(self):
        log = self._pending_hint(29)
        info = self._judge(JudgeStatus.ACCEPTED, 30)
        # 정답 처리 순간에는 답변이 안 끝나 세지 않음
        self.assertEqual(info["ai_hint_number"], 0)
        self.assertEqual(self._saved_rank().total_time, 30 * 60)

        self.assertTrue(self._finish(log))

        rank = self._saved_rank()
        self.assertEqual(rank.submission_info[str(self.problem.id)]["ai_hint_number"], 1)
        self.assertEqual(rank.total_time, 30 * 60 + AI_HINT_PENALTY_SEC)

    def test_sync_twice_does_not_add_penalty_twice(self):
        log = self._pending_hint(29)
        self._judge(JudgeStatus.ACCEPTED, 30)
        self._finish(log)

        self.assertFalse(sync_ai_hint_penalty(self.contest, self.user.id, self.problem.id))

        self.assertEqual(self._saved_rank().total_time, 30 * 60 + AI_HINT_PENALTY_SEC)

    def test_failed_hint_adds_no_penalty(self):
        log = self._pending_hint(29)
        self._judge(JudgeStatus.ACCEPTED, 30)
        # 실패한 요청은 기록이 지워짐
        log.delete()

        self.assertFalse(sync_ai_hint_penalty(self.contest, self.user.id, self.problem.id))

        self.assertEqual(self._saved_rank().total_time, 30 * 60)

    def test_hint_asked_after_accepted_adds_no_penalty(self):
        self._judge(JudgeStatus.ACCEPTED, 30)
        log = self._pending_hint(31)

        self.assertFalse(self._finish(log))

        self.assertEqual(self._saved_rank().total_time, 30 * 60)

    def test_hint_answered_before_accepted_is_counted_once(self):
        log = self._pending_hint(10)
        # 아직 못 푼 문제는 답변이 끝나도 순위를 고치지 않음
        self.assertFalse(self._finish(log))
        self.assertEqual(self._saved_rank().total_time, 0)

        self._judge(JudgeStatus.ACCEPTED, 30)

        self.assertFalse(sync_ai_hint_penalty(self.contest, self.user.id, self.problem.id))
        self.assertEqual(self._saved_rank().total_time, 30 * 60 + AI_HINT_PENALTY_SEC)

    def test_sync_keeps_wrong_answer_penalty(self):
        self._judge(JudgeStatus.WRONG_ANSWER, 5)
        log = self._pending_hint(29)
        self._judge(JudgeStatus.ACCEPTED, 30)

        self._finish(log)

        self.assertEqual(self._saved_rank().total_time, 30 * 60 + 20 * 60 + AI_HINT_PENALTY_SEC)

    def test_oi_contest_is_ignored(self):
        self.contest.rule_type = ContestRuleType.OI
        self.contest.save(update_fields=["rule_type"])
        self.assertFalse(sync_ai_hint_penalty(self.contest, self.user.id, self.problem.id))


class ACMRankOrderWithAIHintTest(ProblemCreateTestBase):
    """AI 조교 벌점이 대회 순위의 순서를 바꾸는지 검증"""

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.admin = self.create_admin(login=False)
        self.start_time = timezone.now() - timedelta(hours=3)
        self.contest = Contest.objects.create(
            created_by=self.admin, title="t", description="d", start_time=self.start_time,
            end_time=self.start_time + timedelta(days=1), rule_type=ContestRuleType.ACM, password="",
            allowed_ip_ranges=[], visible=True, real_time_rank=True, allow_paste=True,
            ai_assistant_enabled=True, ai_assistant_mode=AIHintMode.CHAT,
        )
        self.problem_a = self._problem("C-910")
        self.problem_b = self._problem("C-911")
        self.fast = self.create_user(email="fast@test.com", username="fast", password="test1234!", login=False)
        self.slow = self.create_user(email="slow@test.com", username="slow", password="test1234!", login=False)

    def _problem(self, display_id):
        problem = self.create_problem_with_custom_field(self.admin, _id=display_id)
        problem.contest = self.contest
        problem.save(update_fields=["contest"])
        return problem

    def _hints(self, user, problem, count, before_minute):
        for i in range(count):
            log = ProblemAIHintLog.objects.create(
                user=user, problem=problem, hint_content="답변", mode=AIHintMode.CHAT, student_question="질문",
            )
            ProblemAIHintLog.objects.filter(pk=log.pk).update(
                created_at=self.start_time + timedelta(minutes=before_minute, seconds=-(i + 1)))

    def _submit(self, user, problem, minute, result=JudgeStatus.ACCEPTED):
        dispatcher = JudgeDispatcher.__new__(JudgeDispatcher)
        dispatcher.contest = self.contest
        dispatcher.contest_id = self.contest.id
        dispatcher.problem = problem
        dispatcher.submission = mock.Mock(
            user_id=user.id, problem_id=problem.id, result=result,
            create_time=self.start_time + timedelta(minutes=minute),
        )
        dispatcher.update_contest_rank()

    def _solve(self, user, problem, minute, hints=0, wrongs=0):
        self._hints(user, problem, hints, minute)
        for i in range(wrongs):
            self._submit(user, problem, minute - wrongs + i, JudgeStatus.WRONG_ANSWER)
        self._submit(user, problem, minute)

    def _order(self):
        return [rank.user.username for rank in get_contest_rank_queryset(self.contest)]

    def _total_minutes(self, user):
        return ACMContestRank.objects.get(user=user, contest=self.contest).total_time / 60

    def test_faster_solver_drops_below_when_hint_penalty_is_larger_than_the_gap(self):
        """10분에 풀었지만 AI 조교 3회(+15분)면 20분에 AI 없이 푼 사람보다 아래"""
        self._solve(self.fast, self.problem_a, 10, hints=3)
        self._solve(self.slow, self.problem_a, 20)

        self.assertEqual(self._total_minutes(self.fast), 25)
        self.assertEqual(self._total_minutes(self.slow), 20)
        self.assertEqual(self._order(), ["slow", "fast"])

    def test_faster_solver_stays_ahead_when_hint_penalty_is_smaller_than_the_gap(self):
        """10분에 풀고 AI 조교 1회(+5분)면 20분에 푼 사람보다 여전히 위"""
        self._solve(self.fast, self.problem_a, 10, hints=1)
        self._solve(self.slow, self.problem_a, 20)

        self.assertEqual(self._total_minutes(self.fast), 15)
        self.assertEqual(self._order(), ["fast", "slow"])

    def test_same_solve_time_is_ordered_by_hint_count(self):
        """정답 시각이 같으면 AI 조교를 덜 쓴 사람이 위"""
        self._solve(self.fast, self.problem_a, 30, hints=2)
        self._solve(self.slow, self.problem_a, 30, hints=1)

        self.assertEqual(self._order(), ["slow", "fast"])

    def test_solved_count_comes_before_hint_penalty(self):
        """AI 조교를 많이 써도 더 많이 푼 사람이 위"""
        self._solve(self.fast, self.problem_a, 30, hints=3)
        self._solve(self.fast, self.problem_b, 60, hints=3)
        self._solve(self.slow, self.problem_a, 5)

        self.assertEqual(self._total_minutes(self.fast), 30 + 60 + 6 * 5)
        self.assertEqual(self._order(), ["fast", "slow"])

    def test_four_hints_equal_one_wrong_answer(self):
        """AI 조교 4회(20분)와 오답 1회(20분)는 같은 벌점"""
        self._solve(self.fast, self.problem_a, 30, hints=4)
        self._solve(self.slow, self.problem_a, 30, wrongs=1)

        self.assertEqual(self._total_minutes(self.fast), self._total_minutes(self.slow))

    def test_hint_and_wrong_answer_penalties_add_up_in_order(self):
        """오답과 AI 조교 벌점이 합쳐져 순위가 뒤집힘"""
        self._solve(self.fast, self.problem_a, 10, hints=1, wrongs=1)
        self._solve(self.slow, self.problem_a, 30)

        self.assertEqual(self._total_minutes(self.fast), 10 + 20 + 5)
        self.assertEqual(self._order(), ["slow", "fast"])

    def test_hints_on_unsolved_problem_do_not_change_order(self):
        """못 푼 문제에서 쓴 AI 조교는 순위에 영향 없음"""
        self._solve(self.fast, self.problem_a, 10)
        self._hints(self.fast, self.problem_b, 3, 15)
        self._submit(self.fast, self.problem_b, 16, JudgeStatus.WRONG_ANSWER)
        self._solve(self.slow, self.problem_a, 12)

        self.assertEqual(self._total_minutes(self.fast), 10)
        self.assertEqual(self._order(), ["fast", "slow"])
