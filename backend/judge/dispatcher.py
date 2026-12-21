import hashlib
import json
import logging
from urllib.parse import urljoin, urlsplit

from django.utils import timezone
from utils.shortcuts import get_env

import requests
from django.db import transaction, IntegrityError
from django.db.models import F

from account.models import User, UserScore, UserSolved
from conf.models import JudgeServer
from contest.ai_hint_penalty import count_ai_hints
from contest.rank_cache import mark_public_rank_cache_stale
from contest.models import ContestRuleType, ACMContestRank, OIContestRank, ContestStatus
from options.options import SysOptions
from problem.models import Problem, ProblemRuleType
from problem.utils import parse_problem_template
from submission.models import JudgeStatus, Submission
from utils.cache import cache
from utils.constants import AI_HINT_PENALTY_SEC, CacheKey, ProblemScore, ProblemField, Tier
from utils.observability_tracing import get_tracer

logger = logging.getLogger(__name__)
tracer = get_tracer(__name__)


# 继续处理在队列中的问题
def process_pending_task():
    if cache.llen(CacheKey.waiting_queue):
        # 防止循环引入
        from judge.tasks import judge_task
        tmp_data = cache.rpop(CacheKey.waiting_queue)
        print("process_pending_task tmp: ", tmp_data)
        if tmp_data:
            data = json.loads(tmp_data.decode("utf-8"))
            judge_task.apply_async(kwargs=data)


class ChooseJudgeServer:

    def __init__(self):
        self.server = None

    def has_capacity(self, server):
        return server.task_number <= server.cpu_core * 2

    def __enter__(self) -> [JudgeServer, None]:
        with tracer.start_as_current_span("judge_server.select") as span:
            with transaction.atomic():
                servers = JudgeServer.objects.select_for_update().filter(is_disabled=False).order_by("task_number")
                servers = [s for s in servers if s.status == "normal"]
                span.set_attribute("codeplace.judge_server.candidates", len(servers))
                for server in servers:
                    if self.has_capacity(server):
                        server.task_number = F("task_number") + 1
                        server.save(update_fields=["task_number"])
                        self.server = server
                        span.set_attribute("codeplace.judge_server.selected", True)
                        span.set_attribute("codeplace.judge_server.hostname", server.hostname)
                        return server
            span.set_attribute("codeplace.judge_server.selected", False)
        return None

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.server:
            JudgeServer.objects.filter(id=self.server.id).update(task_number=F("task_number") - 1)


class DispatcherBase(object):

    def __init__(self):
        self.token = hashlib.sha256(SysOptions.judge_server_token.encode("utf-8")).hexdigest()

    def _get_target_url(self, server, endpoint):
        """
        채점서버 pod의 내부 ip로 채점 요청 url 생성
        fallback : k3s service url 사용
        """
        if server.ip:
            port = 8080
            scheme = "http"
            if server.service_url:
                parsed = urlsplit(server.service_url)
                scheme = parsed.scheme or "http"
                port = parsed.port or 8080
            return f"{scheme}://{server.ip}:{port}/{endpoint.lstrip('/')}"
        return urljoin(server.service_url, endpoint)

    def _request(self, url, data=None, timeout=300, raise_errors=False):
        kwargs = {"headers": {"X-Judge-Server-Token": self.token}, "timeout": (5, timeout)}
        if data:
            kwargs["json"] = data
        try:
            with tracer.start_as_current_span("judge_server.request") as span:
                span.set_attribute("http.url", url)
                resp = requests.post(url, **kwargs)
                span.set_attribute("http.status_code", resp.status_code)
                return resp.json()
        except Exception:
            logger.exception("Failed to call judge-server")
            if raise_errors:
                raise
            return None


class SPJCompiler(DispatcherBase):

    def __init__(self, spj_code, spj_version, spj_language):
        super().__init__()
        spj_compile_config = \
            list(filter(lambda config: spj_language == config["name"], SysOptions.spj_languages))[0]["spj"][
                "compile"]
        self.data = {"src": spj_code, "spj_version": spj_version, "spj_compile_config": spj_compile_config}

    def compile_spj(self):
        with ChooseJudgeServer() as server:
            if not server:
                return "No available judge_server"
            target_url = self._get_target_url(server, "compile_spj")
            logger.info(f"Dispatching SPJ compile request to {target_url} (server: {server.hostname})")
            result = self._request(target_url, data=self.data)
            if not result:
                return "Failed to call judge server"
            if result["err"]:
                return result["data"]


class JudgeDispatcher(DispatcherBase):

    def __init__(self, submission_id, problem_id):
        super().__init__()
        self.submission = Submission.objects.get(id=submission_id)
        self.contest_id = self.submission.contest_id
        self.last_result = self.submission.result if self.submission.info else None

        if self.contest_id:
            self.problem = Problem.objects.select_related("contest").get(id=problem_id, contest_id=self.contest_id)
            self.contest = self.problem.contest
        else:
            self.problem = Problem.objects.get(id=problem_id)

    def _compute_statistic_info(self, resp_data):
        # 用时和内存占用保存为多个测试点中最长的那个
        print("_compute_statistic_info:", resp_data)
        self.submission.statistic_info["time_cost"] = max([x["cpu_time"] for x in resp_data])
        self.submission.statistic_info["memory_cost"] = max([x["memory"] for x in resp_data])

        # sum up the score in OI mode
        if self.problem.rule_type == ProblemRuleType.OI:
            score = 0
            try:
                for i in range(len(resp_data)):
                    if resp_data[i]["result"] == JudgeStatus.ACCEPTED:
                        resp_data[i]["score"] = self.problem.test_case_score[i]["score"]
                        score += resp_data[i]["score"]
                    else:
                        resp_data[i]["score"] = 0
            except IndexError:
                logger.error(f"Index Error raised when summing up the score in problem {self.problem.id}")
                self.submission.statistic_info["score"] = 0
                return
            self.submission.statistic_info["score"] = score

    def judge(self):
        with tracer.start_as_current_span("submission.judge") as span:
            span.set_attribute("codeplace.submission_id", self.submission.id)
            span.set_attribute("codeplace.problem_id", self.problem.id)
            self._judge(span)

    def _judge(self, span):
        language = self.submission.language
        sub_config = list(filter(lambda item: language == item["name"], SysOptions.languages))[0]
        spj_config = {}

        if self.problem.spj_code:
            for lang in SysOptions.spj_languages:
                if lang["name"] == self.problem.spj_language:
                    spj_config = lang["spj"]
                    break

        if language in self.problem.template:
            template = parse_problem_template(self.problem.template[language])
            code = f"{template['prepend']}\n{self.submission.code}\n{template['append']}"
        else:
            code = self.submission.code

        data = {
            "language_config": sub_config["config"],
            "src": code,
            "max_cpu_time": self.problem.time_limit,
            "max_memory": 1024 * 1024 * self.problem.memory_limit,
            "test_case_id": self.problem.test_case_id,
            "output": False,
            "spj_version": self.problem.spj_version,
            "spj_config": spj_config.get("config"),
            "spj_compile_config": spj_config.get("compile"),
            "spj_src": self.problem.spj_code,
            "io_mode": self.problem.io_mode
        }

        with ChooseJudgeServer() as server:
            if not server:
                data = {"submission_id": self.submission.id, "problem_id": self.problem.id}
                cache.lpush(CacheKey.waiting_queue, json.dumps(data))
                span.set_attribute("codeplace.judge.queued", True)
                return
            target_url = self._get_target_url(server, "/judge")
            span.set_attribute("codeplace.judge_server.hostname", server.hostname)
            if server.ip:
                span.set_attribute("codeplace.judge_server.ip", server.ip)
            logger.info(
                f"Dispatching judge request to {target_url} (server: {server.hostname}, current tasks: {server.task_number})"
            )
            Submission.objects.filter(id=self.submission.id).update(result=JudgeStatus.JUDGING)
            self.submission.judge_start_time = timezone.now()
            resp = self._request(target_url, data=data)
            self.submission.judge_end_time = timezone.now()

        if not resp:
            Submission.objects.filter(id=self.submission.id).update(result=JudgeStatus.SYSTEM_ERROR)
            span.set_attribute("codeplace.judge.result", "system_error")
            return

        if resp["err"]:
            self.submission.result = JudgeStatus.COMPILE_ERROR
            self.submission.statistic_info["err_info"] = resp["data"]
            self.submission.statistic_info["score"] = 0
        else:
            resp["data"].sort(key=lambda x: int(x["test_case"]))
            self.submission.info = resp
            self._compute_statistic_info(resp["data"])
            error_test_case = list(filter(lambda case: case["result"] != 0, resp["data"]))

            if not error_test_case:
                self.submission.result = JudgeStatus.ACCEPTED
            else:
                # 첫번째 오답 테스트 케이스의 인덱스를 저장, 추후 연습 문제에서 오답 테스트 케이스 힌트를 보여주기 위해 사용
                self.submission.first_failed_tc_idx = int(error_test_case[0]["test_case"])

                # ACM모드: 모든 테스트 케이스가 정답이면 Accepted, 그렇지 않으면 첫번째 오답 테스트케이스의 상태를 가짐
                # OI모드: 모든 테스트 케이스가 맞으면 Accepted, 모두 틀리면 첫번째 오답 테스트케이스의 상태, 그렇지 않으면 Partially Accepted
                if self.problem.rule_type == ProblemRuleType.ACM or len(error_test_case) == len(resp["data"]):
                    self.submission.result = error_test_case[0]["result"]
                else:
                    self.submission.result = JudgeStatus.PARTIALLY_ACCEPTED
        with tracer.start_as_current_span("submission.result_save") as save_span:
            save_span.set_attribute("codeplace.submission_id", self.submission.id)
            save_span.set_attribute("codeplace.problem_id", self.problem.id)
            save_span.set_attribute("codeplace.judge.result", self.submission.result)
            self.submission.save()
        span.set_attribute("codeplace.judge.result", self.submission.result)

        if self.contest_id:
            if self.contest.status != ContestStatus.CONTEST_UNDERWAY or \
                    User.objects.get(id=self.submission.user_id).is_contest_admin(self.contest):
                logger.info("Contest debug mode, id: " + str(self.contest_id) + ", submission id: " +
                            self.submission.id)
                return
            with transaction.atomic():
                self.update_contest_problem_status()
                self.update_contest_rank()
        else:
            if self.last_result:
                self.update_problem_status_rejudge()
            else:
                self.update_problem_status()

        # 문제 채점 끝, 작업 대기열에 남아 있는 작업 처리
        process_pending_task()

    def update_problem_status_rejudge(self):
        result = str(self.submission.result)
        problem_id = str(self.problem.id)
        with transaction.atomic():
            # update problem status
            problem = Problem.objects.select_for_update().get(contest_id=self.contest_id, id=self.problem.id)
            if self.last_result != JudgeStatus.ACCEPTED and self.submission.result == JudgeStatus.ACCEPTED:
                problem.accepted_number += 1
                problem.curr_week_info['accepted'] += 1
            problem_info = problem.statistic_info
            problem_info[self.last_result] = problem_info.get(self.last_result, 1) - 1
            problem_info[result] = problem_info.get(result, 0) + 1
            problem.save(update_fields=["accepted_number", "statistic_info"])
            problem.calculate_success_rate()

            profile = User.objects.select_for_update().get(id=self.submission.user_id).userprofile
            if problem.rule_type == ProblemRuleType.ACM:
                acm_problems_status = profile.acm_problems_status.get("problems", {})
                if acm_problems_status[problem_id]["status"] != JudgeStatus.ACCEPTED:
                    acm_problems_status[problem_id]["status"] = self.submission.result
                    if self.submission.result == JudgeStatus.ACCEPTED:
                        profile.accepted_number += 1
                        self.update_user_score()
                profile.acm_problems_status["problems"] = acm_problems_status
                profile.save(update_fields=["accepted_number", "acm_problems_status"])

            else:
                oi_problems_status = profile.oi_problems_status.get("problems", {})
                score = self.submission.statistic_info["score"]
                if oi_problems_status[problem_id]["status"] != JudgeStatus.ACCEPTED:
                    # minus last time score, add this tim score
                    profile.add_score(this_time_score=score, last_time_score=oi_problems_status[problem_id]["score"])
                    oi_problems_status[problem_id]["score"] = score
                    oi_problems_status[problem_id]["status"] = self.submission.result
                    if self.submission.result == JudgeStatus.ACCEPTED:
                        profile.accepted_number += 1
                profile.oi_problems_status["problems"] = oi_problems_status
                profile.save(update_fields=["accepted_number", "oi_problems_status"])

    def update_problem_status(self):
        print("in update_problem_status")
        result = str(self.submission.result)
        problem_id = str(self.problem.id)
        with transaction.atomic():
            # update problem status
            problem = Problem.objects.select_for_update().get(contest_id=self.contest_id, id=self.problem.id)
            problem.submission_number += 1
            problem.curr_week_info['submission'] += 1
            if self.submission.result == JudgeStatus.ACCEPTED:
                problem.accepted_number += 1
                problem.curr_week_info['accepted'] += 1
            problem_info = problem.statistic_info
            problem_info[result] = problem_info.get(result, 0) + 1
            problem.save(update_fields=["accepted_number", "submission_number", "statistic_info", "curr_week_info"])
            problem.calculate_success_rate()

            # update_userprofile
            user = User.objects.select_for_update().get(id=self.submission.user_id)
            user_profile = user.userprofile
            user_profile.submission_number += 1
            if problem.rule_type == ProblemRuleType.ACM:
                acm_problems_status = user_profile.acm_problems_status.get("problems", {})
                if problem_id not in acm_problems_status:
                    acm_problems_status[problem_id] = {"status": self.submission.result, "_id": self.problem._id}
                    if self.submission.result == JudgeStatus.ACCEPTED:
                        user_profile.accepted_number += 1
                        self.update_user_score()
                elif acm_problems_status[problem_id]["status"] != JudgeStatus.ACCEPTED:
                    acm_problems_status[problem_id]["status"] = self.submission.result
                    if self.submission.result == JudgeStatus.ACCEPTED:
                        user_profile.accepted_number += 1
                        self.update_user_score()
                user_profile.acm_problems_status["problems"] = acm_problems_status
                user_profile.save(update_fields=["submission_number", "accepted_number", "acm_problems_status"])

            else:
                oi_problems_status = user_profile.oi_problems_status.get("problems", {})
                score = self.submission.statistic_info["score"]
                if problem_id not in oi_problems_status:
                    user_profile.add_score(score)
                    oi_problems_status[problem_id] = {
                        "status": self.submission.result,
                        "_id": self.problem._id,
                        "score": score
                    }
                    if self.submission.result == JudgeStatus.ACCEPTED:
                        user_profile.accepted_number += 1
                elif oi_problems_status[problem_id]["status"] != JudgeStatus.ACCEPTED:
                    # minus last time score, add this time score
                    user_profile.add_score(
                        this_time_score=score, last_time_score=oi_problems_status[problem_id]["score"])
                    oi_problems_status[problem_id]["score"] = score
                    oi_problems_status[problem_id]["status"] = self.submission.result
                    if self.submission.result == JudgeStatus.ACCEPTED:
                        user_profile.accepted_number += 1
                user_profile.oi_problems_status["problems"] = oi_problems_status
                user_profile.save(update_fields=["submission_number", "accepted_number", "oi_problems_status"])

    def update_contest_problem_status(self):
        with transaction.atomic():
            user = User.objects.select_for_update().get(id=self.submission.user_id)
            user_profile = user.userprofile
            problem_id = str(self.problem.id)
            if self.contest.rule_type == ContestRuleType.ACM:
                contest_problems_status = user_profile.acm_problems_status.get("contest_problems", {})
                if problem_id not in contest_problems_status:
                    contest_problems_status[problem_id] = {"status": self.submission.result, "_id": self.problem._id}
                elif contest_problems_status[problem_id]["status"] != JudgeStatus.ACCEPTED:
                    contest_problems_status[problem_id]["status"] = self.submission.result
                else:
                    # 如果已AC， 直接跳过 不计入任何计数器
                    return
                user_profile.acm_problems_status["contest_problems"] = contest_problems_status
                user_profile.save(update_fields=["acm_problems_status"])

            elif self.contest.rule_type == ContestRuleType.OI:
                contest_problems_status = user_profile.oi_problems_status.get("contest_problems", {})
                score = self.submission.statistic_info["score"]
                if problem_id not in contest_problems_status:
                    contest_problems_status[problem_id] = {
                        "status": self.submission.result,
                        "_id": self.problem._id,
                        "score": score
                    }
                else:
                    contest_problems_status[problem_id]["score"] = score
                    contest_problems_status[problem_id]["status"] = self.submission.result
                user_profile.oi_problems_status["contest_problems"] = contest_problems_status
                user_profile.save(update_fields=["oi_problems_status"])

            problem = Problem.objects.select_for_update().get(contest_id=self.contest_id, id=self.problem.id)
            result = str(self.submission.result)
            problem_info = problem.statistic_info
            problem_info[result] = problem_info.get(result, 0) + 1
            problem.submission_number += 1
            if self.submission.result == JudgeStatus.ACCEPTED:
                problem.accepted_number += 1
            problem.save(update_fields=["submission_number", "accepted_number", "statistic_info"])

    def update_contest_rank(self):
        def get_rank(model):
            return model.objects.select_for_update().get(user_id=self.submission.user_id, contest=self.contest)

        if self.contest.rule_type == ContestRuleType.ACM:
            model = ACMContestRank
            func = self._update_acm_contest_rank
        else:
            model = OIContestRank
            func = self._update_oi_contest_rank

        try:
            rank = get_rank(model)
        except model.DoesNotExist:
            try:
                model.objects.create(user_id=self.submission.user_id, contest=self.contest)
                rank = get_rank(model)
            except IntegrityError:
                rank = get_rank(model)
        func(rank)

        if self.contest.rule_type == ContestRuleType.OI or self.contest.real_time_rank:
            contest_id = self.contest.id
            transaction.on_commit(
                lambda current_contest_id=contest_id: mark_public_rank_cache_stale(current_contest_id)
            )

    def _update_acm_contest_rank(self, rank):
        info = rank.submission_info.get(str(self.submission.problem_id))
        # 因前面更改过，这里需要重新获取
        problem = Problem.objects.select_for_update().get(contest_id=self.contest_id, id=self.problem.id)
        # 此题提交过
        if info:
            if info["is_ac"]:
                return

            rank.submission_number += 1
            if self.submission.result == JudgeStatus.ACCEPTED:
                rank.accepted_number += 1
                info["is_ac"] = True
                info["ac_time"] = (self.submission.create_time - self.contest.start_time).total_seconds()
                rank.total_time += info["ac_time"] + info["error_number"] * 20 * 60
                self._add_ai_hint_penalty(rank, info)

                if problem.accepted_number == 1:
                    info["is_first_ac"] = True
            elif self.submission.result != JudgeStatus.COMPILE_ERROR:
                info["error_number"] += 1

        # 第一次提交
        else:
            rank.submission_number += 1
            info = {"is_ac": False, "ac_time": 0, "error_number": 0, "is_first_ac": False}
            if self.submission.result == JudgeStatus.ACCEPTED:
                rank.accepted_number += 1
                info["is_ac"] = True
                info["ac_time"] = (self.submission.create_time - self.contest.start_time).total_seconds()
                rank.total_time += info["ac_time"]
                self._add_ai_hint_penalty(rank, info)

                if problem.accepted_number == 1:
                    info["is_first_ac"] = True

            elif self.submission.result != JudgeStatus.COMPILE_ERROR:
                info["error_number"] = 1
        rank.submission_info[str(self.submission.problem_id)] = info
        rank.save()

    def _add_ai_hint_penalty(self, rank, info):
        # 정답 제출 전까지 이 문제에서 답변을 받은 AI 조교 횟수만큼 벌점, 실패한 요청은 세지 않음
        # 이 순간 답변이 나오는 중인 요청은 답변이 끝날 때 sync_ai_hint_penalty 가 채움
        ai_hint_number = count_ai_hints(self.submission.user_id, self.problem.id, self.submission.create_time)
        info["ai_hint_number"] = ai_hint_number
        rank.total_time += ai_hint_number * AI_HINT_PENALTY_SEC

    def _update_oi_contest_rank(self, rank):
        problem_id = str(self.submission.problem_id)
        current_score = self.submission.statistic_info["score"]
        last_score = rank.submission_info.get(problem_id)
        if last_score:
            rank.total_score = rank.total_score - last_score + current_score
        else:
            rank.total_score = rank.total_score + current_score
        rank.submission_info[problem_id] = current_score
        rank.save()

    def update_user_score(self):
        with transaction.atomic():
            try:
                user_score = UserScore.objects.select_for_update().get(user_id=self.submission.user_id)
                user_solved = UserSolved.objects.select_for_update().get(user_id=self.submission.user_id)
                problem = Problem.objects.get(id=self.problem.id)
            except (UserScore.DoesNotExist, Problem.DoesNotExist, UserSolved.DoesNotExist):
                logger.warning(
                    "Skip user score update: user_score | problem | user_solved doesn't exist (user_id=%s, problem_id=%s)",
                    self.submission.user_id, self.problem.id)
                return
            """ update UserScore Model """

            # update user score
            field_name_score = ProblemField.intToStr[problem.field] + '_score'
            difficulty_name_score = problem.difficulty + '_score'

            # bonus problem score multiplier
            score_multiplier = 2 if problem.is_bonus else 1
            problem_score = ProblemScore.score[problem.difficulty] * score_multiplier

            # update user total score
            user_score.total_score += problem_score

            # update user score by field
            new_field_score = getattr(user_score, field_name_score) + problem_score
            setattr(user_score, field_name_score, new_field_score)

            # update user score by difficulty
            new_difficulty_score = getattr(user_score, difficulty_name_score) + problem_score
            setattr(user_score, difficulty_name_score, new_difficulty_score)
            """ update UserSolved Model """

            # update solved problem count by difficulty
            difficulty_name_solved = problem.difficulty + '_solved'
            new_difficulty_solved = getattr(user_solved, difficulty_name_solved) + 1
            setattr(user_solved, difficulty_name_solved, new_difficulty_solved)

            # update solved problem count by field
            field_name_solved = ProblemField.intToStr[problem.field] + '_solved'
            new_field_solved = getattr(user_solved, field_name_solved) + 1
            setattr(user_solved, field_name_solved, new_field_solved)

            user_score.save()
            user_solved.save()

            # update tier
            while user_score.total_score >= user_score.next_tier_score:
                if user_score.tier != 'diamond1':
                    new_tier, new_current_score, new_next_score = Tier.next_tier(user_score.tier)
                    user_score.tier = new_tier
                    user_score.current_tier_score = new_current_score
                    user_score.next_tier_score = new_next_score if new_next_score else 10000000
                    user_score.save()

        if self.submission.user_id not in problem.curr_week_info['solver']:
            problem.curr_week_info['solver'].append(self.submission.user_id)
            problem.save(update_fields=['curr_week_info'])
