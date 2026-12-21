import copy
import json
import time
from datetime import datetime, timedelta
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from redis.exceptions import LockError

from utils.api.tests import APITestCase

from .models import ACMContestRank, ContestAnnouncement, ContestRuleType, Contest
from .rank_cache import (
    get_cached_public_rank,
    get_public_rank,
    mark_public_rank_cache_stale,
    public_rank_cache_generation_key,
    public_rank_cache_key,
    refresh_public_rank_cache,
)
from .serializers import ACMContestRankSerializer
from .views.oj import CONTEST_PASSWORD_MAX_FAILURES

DEFAULT_CONTEST_DATA = {
    "title": "test title",
    "description": "test description",
    "start_time": timezone.localtime(timezone.now()),
    "end_time": timezone.localtime(timezone.now()) + timedelta(days=1),
    "rule_type": ContestRuleType.ACM,
    "password": "123",
    "allowed_ip_ranges": [],
    "visible": True,
    "real_time_rank": True,
    "allow_paste": True
}


class ContestAdminAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.create_super_admin()
        self.url = self.reverse("contest_admin_api")
        self.data = copy.deepcopy(DEFAULT_CONTEST_DATA)

    def test_create_contest(self):
        response = self.client.post(self.url, data=self.data)
        self.assertSuccess(response)
        return response

    def test_create_contest_with_invalid_cidr(self):
        self.data["allowed_ip_ranges"] = ["127.0.0"]
        resp = self.client.post(self.url, data=self.data)
        self.assertTrue(resp.data["data"].endswith("is not a valid cidr network"))

    def test_update_contest(self):
        id = self.test_create_contest().data["data"]["id"]
        update_data = {
            "id": id,
            "title": "update title",
            "description": "update description",
            "password": "12345",
            "visible": False,
            "real_time_rank": False
        }
        data = copy.deepcopy(self.data)
        data.update(update_data)
        response = self.client.put(self.url, data=data)
        self.assertSuccess(response)
        response_data = response.data["data"]
        for k in data.keys():
            if isinstance(data[k], datetime):
                continue
            self.assertEqual(response_data[k], data[k])

    @mock.patch("contest.views.admin.mark_public_rank_cache_stale")
    def test_enabling_real_time_rank_marks_public_cache_stale(self, mark_rank_cache_stale):
        create_data = copy.deepcopy(self.data)
        create_data["real_time_rank"] = False
        create_response = self.client.post(self.url, data=create_data)
        self.assertSuccess(create_response)

        update_data = copy.deepcopy(create_data)
        contest_id = create_response.data["data"]["id"]
        update_data.update({"id": contest_id, "real_time_rank": True})

        response = self.client.put(self.url, data=update_data)

        self.assertSuccess(response)
        mark_rank_cache_stale.assert_called_once_with(contest_id)

    def test_get_contests(self):
        self.test_create_contest()
        response = self.client.get(self.url)
        self.assertSuccess(response)

    def test_get_one_contest(self):
        id = self.test_create_contest().data["data"]["id"]
        response = self.client.get("{}?id={}".format(self.url, id))
        self.assertSuccess(response)

    def test_create_contest_without_ai_field_defaults_to_false(self):
        """ai_assistant_enabled 필드 없이 대회를 생성하면 기본값이 False여야 한다."""
        # DEFAULT_CONTEST_DATA에 ai_assistant_enabled 없음 → 레거시 클라이언트 재현
        resp = self.client.post(self.url, data=DEFAULT_CONTEST_DATA)
        self.assertSuccess(resp)

        contest_id = resp.data["data"]["id"]
        contest = Contest.objects.get(id=contest_id)
        self.assertFalse(contest.ai_assistant_enabled)

    def test_create_contest_with_ai_enabled_explicit(self):
        """ai_assistant_enabled=True를 명시적으로 전달하면 True로 저장된다."""
        data = copy.deepcopy(DEFAULT_CONTEST_DATA)
        data["ai_assistant_enabled"] = True
        resp = self.client.post(self.url, data=data)
        self.assertSuccess(resp)

        contest_id = resp.data["data"]["id"]
        contest = Contest.objects.get(id=contest_id)
        self.assertTrue(contest.ai_assistant_enabled)


    def test_create_contest_with_chat_mode_and_limit(self):
        data = copy.deepcopy(DEFAULT_CONTEST_DATA)
        data.update({"ai_assistant_enabled": True, "ai_assistant_mode": "chat", "ai_assistant_chat_limit": 3})
        resp = self.client.post(self.url, data=data)
        self.assertSuccess(resp)

        contest = Contest.objects.get(id=resp.data["data"]["id"])
        self.assertEqual(contest.ai_assistant_mode, "chat")
        self.assertEqual(contest.ai_assistant_chat_limit, 3)
        self.assertTrue(resp.data["data"]["ai_assistant_enabled"])

    def test_create_contest_defaults_to_stage_mode(self):
        data = copy.deepcopy(DEFAULT_CONTEST_DATA)
        data["ai_assistant_enabled"] = True
        resp = self.client.post(self.url, data=data)
        self.assertSuccess(resp)

        contest = Contest.objects.get(id=resp.data["data"]["id"])
        self.assertEqual(contest.ai_assistant_mode, "stage")
        self.assertEqual(contest.ai_assistant_chat_limit, 3)

    def test_create_contest_rejects_invalid_ai_settings(self):
        invalid_settings = (
            ("ai_assistant_mode", "unknown"), ("ai_assistant_chat_limit", 0), ("ai_assistant_chat_limit", 101),
        )
        for field, value in invalid_settings:
            data = copy.deepcopy(DEFAULT_CONTEST_DATA)
            data[field] = value
            self.assertFailed(self.client.post(self.url, data=data))

    def test_create_oi_contest_turns_ai_assistant_off(self):
        data = copy.deepcopy(DEFAULT_CONTEST_DATA)
        data.update({"rule_type": ContestRuleType.OI, "ai_assistant_enabled": True})
        resp = self.client.post(self.url, data=data)
        self.assertSuccess(resp)

        self.assertFalse(Contest.objects.get(id=resp.data["data"]["id"]).ai_assistant_enabled)
        self.assertFalse(resp.data["data"]["ai_assistant_enabled"])

    def test_update_oi_contest_cannot_turn_ai_assistant_on(self):
        data = copy.deepcopy(DEFAULT_CONTEST_DATA)
        data["rule_type"] = ContestRuleType.OI
        contest_id = self.client.post(self.url, data=data).data["data"]["id"]

        data.update({"id": contest_id, "ai_assistant_enabled": True})
        resp = self.client.put(self.url, data=data)
        self.assertSuccess(resp)

        self.assertFalse(Contest.objects.get(id=contest_id).ai_assistant_enabled)

    def test_oi_contest_saved_with_ai_enabled_is_served_as_off(self):
        """이 변경 전에 AI 조교를 켜 둔 OI 대회도 꺼진 값으로 내려감"""
        data = copy.deepcopy(DEFAULT_CONTEST_DATA)
        data["rule_type"] = ContestRuleType.OI
        contest_id = self.client.post(self.url, data=data).data["data"]["id"]
        Contest.objects.filter(id=contest_id).update(ai_assistant_enabled=True)

        resp = self.client.get("{}?id={}".format(self.url, contest_id))

        self.assertFalse(resp.data["data"]["ai_assistant_enabled"])

    def test_update_contest_ai_mode_and_limit(self):
        contest_id = self.test_create_contest().data["data"]["id"]
        data = copy.deepcopy(self.data)
        data.update({
            "id": contest_id, "ai_assistant_enabled": True, "ai_assistant_mode": "chat",
            "ai_assistant_chat_limit": 10,
        })
        self.assertSuccess(self.client.put(self.url, data=data))

        contest = Contest.objects.get(id=contest_id)
        self.assertEqual(contest.ai_assistant_mode, "chat")
        self.assertEqual(contest.ai_assistant_chat_limit, 10)


class ContestOwnershipTest(APITestCase):
    """다른 관리자가 만든 대회는 지울 수 없다"""

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        owner = self.create_admin(email="owner@pusan.ac.kr", username="owner", login=False)
        self.contest = Contest.objects.create(created_by=owner, **{**DEFAULT_CONTEST_DATA,
                                                                    "start_time": timezone.now() + timedelta(days=1),
                                                                    "end_time": timezone.now() + timedelta(days=2)})
        self.create_admin(email="other@pusan.ac.kr", username="other")
        self.url = self.reverse("contest_admin_api")

    def test_other_admin_cannot_delete_contest(self):
        resp = self.client.delete(f"{self.url}?id={self.contest.id}")
        self.assertFailed(resp)
        self.assertTrue(Contest.objects.filter(id=self.contest.id).exists())

class ContestAIAssistantMigrationTest(APITestCase):
    """데이터 마이그레이션: 기존 대회 ai_assistant_enabled 일괄 False 전환 검증."""

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.admin = self.create_admin()

    def _bulk_disable(self):
        """0004 마이그레이션의 disable_ai_assistant 함수와 동일한 로직."""
        Contest.objects.filter(ai_assistant_enabled=True).update(ai_assistant_enabled=False)

    def test_all_enabled_contests_become_disabled(self):
        """ai_assistant_enabled=True인 대회가 모두 False로 전환된다."""
        c1 = Contest.objects.create(created_by=self.admin, **DEFAULT_CONTEST_DATA)
        c2 = Contest.objects.create(created_by=self.admin, **{**DEFAULT_CONTEST_DATA, "title": "second"})
        Contest.objects.filter(pk__in=[c1.pk, c2.pk]).update(ai_assistant_enabled=True)

        self._bulk_disable()

        c1.refresh_from_db()
        c2.refresh_from_db()
        self.assertFalse(c1.ai_assistant_enabled)
        self.assertFalse(c2.ai_assistant_enabled)

    def test_already_disabled_contests_remain_disabled(self):
        """이미 ai_assistant_enabled=False인 대회는 마이그레이션 후에도 False를 유지한다."""
        contest = Contest.objects.create(created_by=self.admin, **DEFAULT_CONTEST_DATA)
        self.assertFalse(contest.ai_assistant_enabled)

        self._bulk_disable()

        contest.refresh_from_db()
        self.assertFalse(contest.ai_assistant_enabled)

    def test_migration_does_not_affect_other_fields(self):
        """마이그레이션이 ai_assistant_enabled 외의 필드를 변경하지 않는다."""
        contest = Contest.objects.create(created_by=self.admin, **DEFAULT_CONTEST_DATA)
        Contest.objects.filter(pk=contest.pk).update(ai_assistant_enabled=True)

        self._bulk_disable()

        contest.refresh_from_db()
        self.assertFalse(contest.ai_assistant_enabled)
        self.assertEqual(contest.title, DEFAULT_CONTEST_DATA["title"])
        self.assertTrue(contest.visible)
        self.assertTrue(contest.real_time_rank)


class ContestAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        user = self.create_admin()
        self.contest = Contest.objects.create(created_by=user, **DEFAULT_CONTEST_DATA)
        self.url = self.reverse("contest_api") + "?id=" + str(self.contest.id)
        cache.delete_pattern("contest_password_failures:*")

    def test_get_contest_list(self):
        url = self.reverse("contest_list_api")
        response = self.client.get(url + "?limit=10")
        self.assertSuccess(response)
        self.assertEqual(len(response.data["data"]["results"]), 1)

    def test_get_one_contest(self):
        resp = self.client.get(self.url)
        self.assertSuccess(resp)

    def test_contest_creator_has_no_private_fields(self):
        self.client.logout()
        resp = self.client.get(self.url)
        self.assertEqual(set(resp.data["data"]["created_by"]), {"id", "username", "avatar"})

    def test_regular_user_validate_contest_password(self):
        self.create_user(email="test@test.com", username="test", password="test1234!")
        url = self.reverse("contest_password_api")
        resp = self.client.post(url, {"contest_id": self.contest.id, "password": "error_password"})
        self.assertDictEqual(resp.data, {"error": "error", "data": "Wrong password or password expired"})

        resp = self.client.post(url, {"contest_id": self.contest.id, "password": DEFAULT_CONTEST_DATA["password"]})
        self.assertSuccess(resp)

    def test_contest_password_locked_after_too_many_failures(self):
        self.create_user(email="test@test.com", username="test", password="test1234!")
        url = self.reverse("contest_password_api")
        for _ in range(CONTEST_PASSWORD_MAX_FAILURES):
            self.client.post(url, {"contest_id": self.contest.id, "password": "error_password"})

        resp = self.client.post(url, {"contest_id": self.contest.id, "password": DEFAULT_CONTEST_DATA["password"]})
        self.assertFailed(resp, "비밀번호를 너무 많이 틀렸습니다. 10분 뒤에 다시 시도해 주세요.")

    def test_regular_user_access_contest(self):
        self.create_user(email="test@test.com", username="test", password="test1234!")
        url = self.reverse("contest_access_api")
        resp = self.client.get(url + "?contest_id=" + str(self.contest.id))
        self.assertFalse(resp.data["data"]["access"])

        password_url = self.reverse("contest_password_api")
        resp = self.client.post(password_url, {
            "contest_id": self.contest.id,
            "password": DEFAULT_CONTEST_DATA["password"]
        })
        self.assertSuccess(resp)
        resp = self.client.get(self.url)
        self.assertSuccess(resp)


class ContestAnnouncementAdminAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.create_super_admin()
        self.url = self.reverse("contest_announcement_admin_api")
        contest_id = self.create_contest().data["data"]["id"]
        self.data = {"title": "test title", "content": "test content", "contest_id": contest_id, "visible": True}

    def create_contest(self):
        url = self.reverse("contest_admin_api")
        data = DEFAULT_CONTEST_DATA
        return self.client.post(url, data=data)

    def test_create_contest_announcement(self):
        response = self.client.post(self.url, data=self.data)
        self.assertSuccess(response)
        return response

    def test_delete_contest_announcement(self):
        id = self.test_create_contest_announcement().data["data"]["id"]
        response = self.client.delete("{}?id={}".format(self.url, id))
        self.assertSuccess(response)
        self.assertFalse(ContestAnnouncement.objects.filter(id=id).exists())

    def test_get_contest_announcements(self):
        self.test_create_contest_announcement()
        response = self.client.get(self.url + "?contest_id=" + str(self.data["contest_id"]))
        self.assertSuccess(response)

    def test_get_one_contest_announcement(self):
        id = self.test_create_contest_announcement().data["data"]["id"]
        response = self.client.get("{}?id={}".format(self.url, id))
        self.assertSuccess(response)


class ContestAnnouncementListAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.create_super_admin()
        self.url = self.reverse("contest_announcement_api")

    def create_contest_announcements(self):
        contest_id = self.client.post(self.reverse("contest_admin_api"), data=DEFAULT_CONTEST_DATA).data["data"]["id"]
        url = self.reverse("contest_announcement_admin_api")
        self.client.post(url, data={"title": "test title1", "content": "test content1", "contest_id": contest_id})
        self.client.post(url, data={"title": "test title2", "content": "test content2", "contest_id": contest_id})
        return contest_id

    def test_get_contest_announcement_list(self):
        contest_id = self.create_contest_announcements()
        response = self.client.get(self.url, data={"contest_id": contest_id})
        self.assertSuccess(response)


class ContestRankAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.admin = self.create_admin()
        contest_data = {**DEFAULT_CONTEST_DATA, "password": ""}
        self.acm_contest = Contest.objects.create(created_by=self.admin, **contest_data)
        self.rank_user = self.create_user(email="test@test.com", username="test", password="test1234!")
        self.rank = ACMContestRank.objects.create(
            contest=self.acm_contest,
            user=self.rank_user,
            accepted_number=1,
            submission_number=1,
            submission_info={"1": {"is_ac": True}},
        )
        # The public and admin URL modules currently share this route name,
        # so use the public path explicitly for the regular-user contract test.
        self.url = "/api/contest_rank"

    @mock.patch("contest.rank_cache.cache")
    def test_regular_rank_payload_excludes_private_user_fields(self, rank_cache):
        rank_cache.get_many.return_value = {}
        self.client.force_authenticate(user=self.rank_user)
        resp = self.client.get(self.url, {"contest_id": self.acm_contest.id, "limit": 30})

        self.assertSuccess(resp)
        user_data = resp.data["data"]["results"][0]["user"]
        self.assertEqual(set(user_data), {"id", "username", "avatar"})

        cached_snapshot = json.loads(rank_cache.set.call_args.args[1])
        cached_user_data = cached_snapshot["data"][0]["user"]
        self.assertEqual(set(cached_user_data), {"id", "username", "avatar"})

    def test_admin_rank_payload_keeps_export_user_fields(self):
        data = ACMContestRankSerializer(self.rank, is_contest_admin=True).data["user"]
        self.assertTrue({"real_name", "email", "school", "major", "student_id"}.issubset(data))

    @mock.patch("contest.views.oj.get_public_rank")
    def test_regular_user_csv_request_is_rejected_before_rank_loading(self, get_public_rank):
        self.client.force_authenticate(user=self.rank_user)
        resp = self.client.get(
            self.url,
            {"contest_id": self.acm_contest.id, "download_csv": "1"},
        )

        self.assertFailed(resp, "No permission to download contest rank")
        get_public_rank.assert_not_called()

    def test_rank_serialization_does_not_query_each_user_profile(self):
        ranks = list(
            ACMContestRank.objects.filter(contest=self.acm_contest)
            .select_related("user", "user__userprofile")
        )
        with CaptureQueriesContext(connection) as queries:
            ACMContestRankSerializer(ranks, many=True).data
        self.assertEqual(len(queries), 0)

    @mock.patch("contest.views.oj.get_public_rank", return_value=None)
    def test_rank_api_falls_back_to_db_when_redis_is_unavailable(self, _get_public_rank):
        self.client.force_authenticate(user=self.rank_user)
        resp = self.client.get(self.url, {"contest_id": self.acm_contest.id, "limit": 30})
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["results"][0]["user"]["username"], self.rank_user.username)

    @mock.patch("contest.rank_cache.cache")
    def test_rank_cache_read_failure_returns_cache_miss(self, rank_cache):
        rank_cache.get_many.side_effect = ConnectionError("redis unavailable")
        self.assertIsNone(get_cached_public_rank(self.acm_contest.id))

    @mock.patch("contest.rank_cache.cache")
    def test_rank_cache_write_failure_still_returns_db_snapshot(self, rank_cache):
        rank_cache.get_many.return_value = {}
        rank_cache.set.side_effect = ConnectionError("redis unavailable")
        data = refresh_public_rank_cache(self.acm_contest)
        self.assertEqual(data[0]["user"]["username"], self.rank_user.username)
        rank_cache.delete.assert_not_called()
        self.assertEqual(rank_cache.set.call_args.kwargs["timeout"], 300)

    @mock.patch("contest.rank_cache.cache")
    def test_fresh_rank_snapshot_is_reused_without_locking(self, rank_cache):
        cached_data = list(ACMContestRankSerializer([self.rank], many=True).data)
        cache_key = public_rank_cache_key(self.acm_contest.id)
        generation_key = public_rank_cache_generation_key(self.acm_contest.id)
        rank_cache.get_many.return_value = {
            cache_key: json.dumps({
                "generation": 3,
                "refreshed_at": time.time(),
                "data": cached_data,
            }),
            generation_key: 3,
        }

        data = refresh_public_rank_cache(self.acm_contest)

        self.assertEqual(data, cached_data)
        rank_cache.lock.assert_not_called()
        rank_cache.delete.assert_not_called()
        rank_cache.set.assert_not_called()

    @mock.patch("contest.rank_cache.serialize_public_rank")
    @mock.patch("contest.rank_cache.cache")
    def test_stale_snapshot_is_served_while_another_request_rebuilds(self, rank_cache, serialize_rank):
        cached_data = [{"user": {"username": "cached"}}]
        cache_key = public_rank_cache_key(self.acm_contest.id)
        generation_key = public_rank_cache_generation_key(self.acm_contest.id)
        rank_cache.get_many.return_value = {
            cache_key: json.dumps({"generation": 3, "data": cached_data}),
            generation_key: 4,
        }
        rank_cache.lock.return_value.__enter__.side_effect = LockError("busy")

        data = get_public_rank(self.acm_contest)

        self.assertEqual(data, cached_data)
        self.assertEqual(rank_cache.lock.call_args.kwargs["blocking_timeout"], 0)
        serialize_rank.assert_not_called()
        rank_cache.delete.assert_not_called()

    @mock.patch("contest.rank_cache.serialize_public_rank")
    @mock.patch("contest.rank_cache.cache")
    def test_expired_snapshot_is_served_while_another_request_rebuilds(self, rank_cache, serialize_rank):
        cached_data = [{"user": {"username": "cached"}}]
        cache_key = public_rank_cache_key(self.acm_contest.id)
        generation_key = public_rank_cache_generation_key(self.acm_contest.id)
        rank_cache.get_many.return_value = {
            cache_key: json.dumps({
                "generation": 3,
                "refreshed_at": time.time() - 31,
                "data": cached_data,
            }),
            generation_key: 3,
        }
        rank_cache.lock.return_value.__enter__.side_effect = LockError("busy")

        data = get_public_rank(self.acm_contest)

        self.assertEqual(data, cached_data)
        self.assertEqual(rank_cache.lock.call_args.kwargs["blocking_timeout"], 0)
        serialize_rank.assert_not_called()
        rank_cache.delete.assert_not_called()

    @mock.patch("contest.rank_cache.cache")
    def test_expired_snapshot_is_rebuilt_without_waiting_for_redis_expiry(self, rank_cache):
        cached_data = [{"user": {"username": "cached"}}]
        cache_key = public_rank_cache_key(self.acm_contest.id)
        generation_key = public_rank_cache_generation_key(self.acm_contest.id)
        rank_cache.get_many.return_value = {
            cache_key: json.dumps({
                "generation": 3,
                "refreshed_at": time.time() - 31,
                "data": cached_data,
            }),
            generation_key: 3,
        }

        data = get_public_rank(self.acm_contest)

        self.assertEqual(data[0]["user"]["username"], self.rank_user.username)
        payload = json.loads(rank_cache.set.call_args.args[1])
        self.assertEqual(payload["generation"], 3)
        self.assertGreater(payload["refreshed_at"], time.time() - 5)
        self.assertEqual(rank_cache.set.call_args.kwargs["timeout"], 300)

    @mock.patch("contest.rank_cache.cache")
    def test_stale_snapshot_is_rebuilt_without_deleting_it_first(self, rank_cache):
        cached_data = [{"user": {"username": "cached"}}]
        cache_key = public_rank_cache_key(self.acm_contest.id)
        generation_key = public_rank_cache_generation_key(self.acm_contest.id)
        rank_cache.get_many.return_value = {
            cache_key: json.dumps({"generation": 3, "data": cached_data}),
            generation_key: 4,
        }

        data = get_public_rank(self.acm_contest)

        self.assertEqual(data[0]["user"]["username"], self.rank_user.username)
        rank_cache.delete.assert_not_called()
        payload = json.loads(rank_cache.set.call_args.args[1])
        self.assertEqual(payload["generation"], 4)
        self.assertEqual(payload["data"], data)
        self.assertIn("refreshed_at", payload)

    @mock.patch("contest.rank_cache.cache")
    def test_marking_rank_cache_stale_only_increments_generation(self, rank_cache):
        rank_cache.incr.return_value = 4

        generation = mark_public_rank_cache_stale(self.acm_contest.id)

        self.assertEqual(generation, 4)
        rank_cache.incr.assert_called_once_with(
            public_rank_cache_generation_key(self.acm_contest.id),
            ignore_key_check=True,
        )
        rank_cache.delete.assert_not_called()
        rank_cache.set.assert_not_called()

    @mock.patch("contest.rank_cache.cache")
    def test_marking_rank_cache_stale_ignores_redis_failure(self, rank_cache):
        rank_cache.incr.side_effect = ConnectionError("redis unavailable")

        generation = mark_public_rank_cache_stale(self.acm_contest.id)

        self.assertIsNone(generation)
        rank_cache.delete.assert_not_called()
        rank_cache.set.assert_not_called()


class ContestParticipantsAPITest(APITestCase):

    def setUp(self):
        from problem.tests import DEFAULT_PROBLEM_DATA, ProblemCreateTestBase

        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.admin = self.create_admin()
        self.user = self.create_user(email="test@test.com", username="test", password="test1234!", login=False)
        self.contest = Contest.objects.create(created_by=self.admin, **DEFAULT_CONTEST_DATA)
        self.problem = ProblemCreateTestBase.add_problem(DEFAULT_PROBLEM_DATA, self.admin)
        self.problem.contest_id = self.contest.id
        self.problem.save()
        self.url = self.reverse("contest_participants_api")

    def test_participants_are_grouped_by_user_id(self):
        from submission.models import JudgeStatus, Submission

        Submission.objects.create(
            user_id=self.user.id,
            username="oldname",
            language="C++",
            code="test code",
            problem_id=self.problem.id,
            ip="127.0.0.1",
            contest_id=self.contest.id,
            result=JudgeStatus.PENDING,
            statistic_info={"time_cost": "100", "memory_cost": "1024"},
            shared=False,
            first_failed_tc_idx=None,
        )
        Submission.objects.create(
            user_id=self.user.id,
            username="newname",
            language="C++",
            code="test code",
            problem_id=self.problem.id,
            ip="127.0.0.1",
            contest_id=self.contest.id,
            result=JudgeStatus.PENDING,
            statistic_info={"time_cost": "100", "memory_cost": "1024"},
            shared=False,
            first_failed_tc_idx=None,
        )

        resp = self.client.get(f"{self.url}?contest_id={self.contest.id}")
        self.assertSuccess(resp)

        participants = resp.data["data"]
        self.assertEqual(len(participants), 1)
        self.assertEqual(participants[0]["user_id"], self.user.id)
        self.assertEqual(participants[0]["username"], self.user.username)
        self.assertEqual(participants[0]["submission_count"], 2)

    def test_participants_requires_contest_id(self):
        resp = self.client.get(self.url)
        self.assertFailed(resp, "Invalid parameter, contest_id is required")

    def test_participants_rejects_invalid_contest_id(self):
        resp = self.client.get(f"{self.url}?contest_id=abc")
        self.assertFailed(resp, "Invalid parameter, contest_id is required")

    def test_participants_fallback_to_submission_username_when_user_is_missing(self):
        from submission.models import JudgeStatus, Submission

        older_submission = Submission.objects.create(
            user_id=self.user.id,
            username="zzz_user",
            language="C++",
            code="test code",
            problem_id=self.problem.id,
            ip="9.9.9.9",
            contest_id=self.contest.id,
            result=JudgeStatus.PENDING,
            statistic_info={"time_cost": "100", "memory_cost": "1024"},
            shared=False,
            first_failed_tc_idx=None,
        )
        latest_submission = Submission.objects.create(
            user_id=self.user.id,
            username="aaa_user",
            language="C++",
            code="test code",
            problem_id=self.problem.id,
            ip="1.1.1.1",
            contest_id=self.contest.id,
            result=JudgeStatus.PENDING,
            statistic_info={"time_cost": "100", "memory_cost": "1024"},
            shared=False,
            first_failed_tc_idx=None,
        )
        Submission.objects.filter(id=older_submission.id).update(create_time=timezone.now() - timedelta(minutes=1))
        Submission.objects.filter(id=latest_submission.id).update(create_time=timezone.now())

        self.user.delete()

        resp = self.client.get(f"{self.url}?contest_id={self.contest.id}")
        self.assertSuccess(resp)

        participants = resp.data["data"]
        self.assertEqual(len(participants), 1)
        self.assertEqual(participants[0]["username"], "aaa_user")
        self.assertEqual(participants[0]["email"], "")
        self.assertEqual(participants[0]["avatar"], f"{settings.AVATAR_URI_PREFIX}/default.png")
        self.assertEqual(participants[0]["school"], "")
        self.assertEqual(participants[0]["major"], "")
        self.assertEqual(participants[0]["last_submission_ip"], "1.1.1.1")
