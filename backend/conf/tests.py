import hashlib
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase
from django.utils import timezone

from options.options import SysOptions
from problem.models import AIHintMode, ProblemAIHintLog
from problem.tests import ProblemCreateTestBase
from submission.models import JudgeStatus, Submission
from utils import online
from utils.cache import cache
from utils.api.tests import APITestCase
from .models import JudgeServer
from . import infra
from .realtime import CACHE_KEY


class SMTPConfigTest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.user = self.create_super_admin()
        self.url = self.reverse("smtp_admin_api")
        self.password = "testtest"

    def test_create_smtp_config(self):
        data = {
            "server": "smtp.test.com",
            "email": "test@test.com",
            "port": 465,
            "tls": True,
            "password": self.password
        }
        resp = self.client.post(self.url, data=data)
        self.assertSuccess(resp)
        self.assertTrue("password" not in resp.data)
        return resp

    def test_edit_without_password(self):
        self.test_create_smtp_config()
        data = {"server": "smtp1.test.com", "email": "test2@test.com", "port": 465, "tls": True}
        resp = self.client.put(self.url, data=data)
        self.assertSuccess(resp)

    def test_edit_without_password1(self):
        self.test_create_smtp_config()
        data = {"server": "smtp.test.com", "email": "test@test.com", "port": 465, "tls": True, "password": ""}
        resp = self.client.put(self.url, data=data)
        self.assertSuccess(resp)

    def test_edit_with_password(self):
        self.test_create_smtp_config()
        data = {
            "server": "smtp1.test.com",
            "email": "test2@test.com",
            "port": 465,
            "tls": True,
            "password": "newpassword"
        }
        resp = self.client.put(self.url, data=data)
        self.assertSuccess(resp)

    @mock.patch("conf.views.send_email")
    def test_test_smtp(self, mocked_send_email):
        url = self.reverse("smtp_test_api")
        self.test_create_smtp_config()
        resp = self.client.post(url, data={"email": "test@test.com"})
        self.assertSuccess(resp)
        mocked_send_email.assert_called_once()


class WebsiteConfigAPITest(APITestCase):

    def test_create_website_config(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.create_super_admin()
        url = self.reverse("website_config_api")
        data = {
            "website_base_url": "http://test.com",
            "website_name": "test name",
            "website_name_shortcut": "test oj",
            "website_footer": "<a>test</a>",
            "allow_register": True,
            "submission_list_show_all": False
        }
        resp = self.client.post(url, data=data)
        self.assertSuccess(resp)

    def test_edit_website_config(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.create_super_admin()
        url = self.reverse("website_config_api")
        data = {
            "website_base_url": "http://test.com",
            "website_name": "test name",
            "website_name_shortcut": "test oj",
            "website_footer": "<img onerror=alert(1) src=#>",
            "allow_register": True,
            "submission_list_show_all": False
        }
        resp = self.client.post(url, data=data)
        self.assertSuccess(resp)
        self.assertEqual(SysOptions.website_footer, '<img src="#" />')

    def test_get_website_config(self):
        # do not need to login
        url = self.reverse("website_info_api")
        resp = self.client.get(url)
        self.assertSuccess(resp)


class HealthCheckAPITest(APITestCase):

    def test_health_check_without_auth(self):
        resp = self.client.get(self.reverse("health_check_api"))
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(resp.content, b"")


class JudgeServerHeartbeatTest(APITestCase):

    def setUp(self):
        self.url = self.reverse("judge_server_heartbeat_api")
        self.data = {
            "hostname": "testhostname",
            "judger_version": "1.0.4",
            "cpu_core": 4,
            "cpu": 90.5,
            "memory": 80.3,
            "action": "heartbeat",
            "service_url": "http://127.0.0.1"
        }
        self.token = "test"
        self.hashed_token = hashlib.sha256(self.token.encode("utf-8")).hexdigest()
        SysOptions.judge_server_token = self.token
        self.headers = {"HTTP_X_JUDGE_SERVER_TOKEN": self.hashed_token, settings.IP_HEADER: "1.2.3.4"}

    def test_new_heartbeat(self):
        resp = self.client.post(self.url, data=self.data, **self.headers)
        self.assertSuccess(resp)
        server = JudgeServer.objects.first()
        self.assertEqual(server.ip, "127.0.0.1")

    def test_update_heartbeat(self):
        self.test_new_heartbeat()
        data = self.data
        data["judger_version"] = "2.0.0"
        resp = self.client.post(self.url, data=data, **self.headers)
        self.assertSuccess(resp)
        self.assertEqual(JudgeServer.objects.get(hostname=self.data["hostname"]).judger_version, data["judger_version"])
        # 헤더로 보낸 IP가 아니라 실제 접속 주소가 저장된다
        self.assertEqual(JudgeServer.objects.get(hostname=self.data["hostname"]).ip, "127.0.0.1")


class JudgeServerAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.server = JudgeServer.objects.create(
            **{
                "hostname": "testhostname",
                "judger_version": "1.0.4",
                "cpu_core": 4,
                "cpu_usage": 90.5,
                "memory_usage": 80.3,
                "last_heartbeat": timezone.now()
            })
        self.url = self.reverse("judge_server_api")
        self.create_super_admin()

    def test_get_judge_server(self):
        resp = self.client.get(self.url)
        self.assertSuccess(resp)
        self.assertEqual(len(resp.data["data"]["servers"]), 1)

    def test_delete_judge_server(self):
        resp = self.client.delete(self.url + "?hostname=testhostname")
        self.assertSuccess(resp)
        self.assertFalse(JudgeServer.objects.filter(hostname="testhostname").exists())

    def test_disabled_judge_server(self):
        resp = self.client.put(self.url, data={"is_disabled": True, "id": self.server.id})
        self.assertSuccess(resp)
        self.assertTrue(JudgeServer.objects.get(id=self.server.id).is_disabled)


class LanguageListAPITest(APITestCase):

    def test_get_languages(self):
        resp = self.client.get(self.reverse("language_list_api"))
        self.assertSuccess(resp)


class TestCasePruneAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.url = self.reverse("prune_test_case_api")
        self.create_super_admin()

    def test_get_isolated_test_case(self):
        resp = self.client.get(self.url)
        self.assertSuccess(resp)

    @mock.patch("conf.views.TestCasePruneAPI.delete_one")
    @mock.patch("conf.views.os.listdir")
    @mock.patch("conf.views.Problem")
    def test_delete_test_case(self, mocked_problem, mocked_listdir, mocked_delete_one):
        valid_id = "1172980672983b2b49820be3a741b109"
        mocked_problem.return_value = [
            valid_id,
        ]
        mocked_listdir.return_value = [valid_id, ".test", "aaa"]
        resp = self.client.delete(self.url)
        self.assertSuccess(resp)
        mocked_delete_one.assert_called_once_with(valid_id)


class ReleaseNoteAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.url = self.reverse("get_release_notes_api")
        self.create_super_admin()
        self.latest_data = {
            "update": [{
                "version": "2099-12-25",
                "level": 1,
                "title": "Update at 2099-12-25",
                "details": ["test get",]
            }]
        }

    def test_get_versions(self):
        resp = self.client.get(self.url)
        self.assertSuccess(resp)


class DashboardInfoAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.url = self.reverse("dashboard_info_api")
        self.create_admin()

    def test_get_info(self):
        resp = self.client.get(self.url)
        self.assertSuccess(resp)
        self.assertEqual(resp.data["data"]["user_count"], 1)


class RealtimeStatusAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.admin = self.create_super_admin()
        self.student = self.create_user(email="s@test.com", username="student", password="test1234!", login=False)
        self.problem = ProblemCreateTestBase.create_problem_with_custom_field(self.admin, _id="RT-1")
        self.url = self.reverse("realtime_status_api")
        cache.delete(CACHE_KEY)
        now_minute = online.minute_of()
        for m in range(now_minute - 61, now_minute + 2):
            cache.delete(online.KEY.format(m))

    def submit(self, user, result, minutes_ago):
        s = Submission.objects.create(user_id=user.id, username=user.username, problem=self.problem,
                                      code="x", language="Python3", result=result)
        Submission.objects.filter(id=s.id).update(create_time=timezone.now() - timedelta(minutes=minutes_ago))

    def ask(self, user, content, minutes_ago):
        log = ProblemAIHintLog.objects.create(user=user, problem=self.problem, hint_content=content,
                                              mode=AIHintMode.CHAT)
        ProblemAIHintLog.objects.filter(id=log.id).update(created_at=timezone.now() - timedelta(minutes=minutes_ago))

    def test_requires_super_admin(self):
        self.client.logout()
        self.create_admin(email="a@test.com", username="admin2")
        resp = self.client.get(self.url)
        self.assertEqual(resp.data["error"], "permission-denied")

    def test_counts_recent_student_activity_only(self):
        self.submit(self.student, JudgeStatus.ACCEPTED, 1)
        self.submit(self.student, JudgeStatus.WRONG_ANSWER, 2)
        self.submit(self.student, JudgeStatus.WRONG_ANSWER, 20)   # 10분 밖, 30분 안
        self.submit(self.student, JudgeStatus.WRONG_ANSWER, 90)   # 60분 밖
        self.submit(self.admin, JudgeStatus.WRONG_ANSWER, 1)      # 관리자
        self.ask(self.student, "답변", 3)
        self.ask(self.student, "  ", 3)                           # 내용 없는 기록
        self.ask(self.admin, "답변", 3)

        data = self.client.get(self.url).data["data"]

        self.assertEqual(data["submissions"]["count"], 2)
        self.assertEqual(data["submissions"]["accepted"], 1)
        self.assertEqual(data["submissions"]["users"], 1)
        self.assertEqual(sum(data["timeline"]["submissions"]), 3)
        self.assertEqual(data["ai"], {"questions": 1, "users": 1, "practice": 1, "contest": 0})
        stuck = data["stuck_problems"][0]
        self.assertEqual((stuck["display_id"], stuck["submissions"], stuck["wrong"], stuck["ai_questions"]),
                         ("RT-1", 3, 2, 1))

    def test_result_is_cached(self):
        first = self.client.get(self.url).data["data"]
        self.submit(self.student, JudgeStatus.ACCEPTED, 0)
        self.assertEqual(self.client.get(self.url).data["data"]["submissions"]["count"],
                         first["submissions"]["count"])
        cache.delete(CACHE_KEY)
        self.assertEqual(self.client.get(self.url).data["data"]["submissions"]["count"],
                         first["submissions"]["count"] + 1)

    def test_online_students(self):
        other = self.create_user(email="o@test.com", username="other", password="test1234!", login=False)
        online.record(self.student.id)
        online.record(other.id)
        online.record(self.student.id)

        data = self.client.get(self.url).data["data"]

        self.assertEqual(data["online"]["now"], 2)
        self.assertEqual(data["timeline"]["online_users"][-1], 2)

    def test_judge_turnaround(self):
        for _ in range(3):
            self.submit(self.student, JudgeStatus.ACCEPTED, 1)
        for (sid, create_time), seconds in zip(Submission.objects.values_list("id", "create_time"), (2, 4, 30)):
            Submission.objects.filter(id=sid).update(judge_end_time=create_time + timedelta(seconds=seconds))
        self.submit(self.student, JudgeStatus.PENDING, 1)   # 아직 결과 없음

        judge = self.client.get(self.url).data["data"]["judge"]["turnaround"]

        self.assertEqual((judge["median"], judge["max"]), (4.0, 30.0))


class InfraStatusTest(SimpleTestCase):
    NS = "code-place-prod"
    VECTORS = {
        "kube_deployment_spec_replicas": [({"deployment": "backend"}, 6), ({"deployment": "frontend"}, 4)],
        "kube_deployment_status_replicas_available": [({"deployment": "backend"}, 5), ({"deployment": "frontend"}, 4)],
        "kube_statefulset_replicas": [({"statefulset": "redis-sentinel"}, 3)],
        "kube_statefulset_status_replicas_ready": [({"statefulset": "redis-sentinel"}, 3)],
        "kube_pod_status_ready": [({"pod": "postgres-1"}, 1), ({"pod": "postgres-2"}, 1)],
        "kube_pod_container_status_restarts_total": [({"pod": "backend-7c9d8f6b5-x2k4p"}, 2.0),
                                                     ({"pod": "backend-7c9d8f6b5-q9w8e"}, 1.0)],
        "node_uname_info": [({"instance": "10.0.0.1:9100", "nodename": "node-a"}, 1)],
        "node_cpu_seconds_total": [({"instance": "10.0.0.1:9100"}, 0.42)],
        "node_memory_MemAvailable_bytes": [({"instance": "10.0.0.1:9100"}, 0.6)],
        "node_filesystem_avail_bytes": [({"instance": "10.0.0.1:9100"}, 0.81)],
        "kubelet_volume_stats_used_bytes": [({"persistentvolumeclaim": "postgres-1"}, 8e9)],
        "kubelet_volume_stats_capacity_bytes": [({"persistentvolumeclaim": "postgres-1"}, 10e9)],
        "cnpg_pg_database_size_bytes": [({}, 7.5e8)],
        "redis_memory_used_bytes": [({}, 1e8)],
        "redis_memory_max_bytes": [({}, 0)],
    }
    ALERTS = [
        {"labels": {"alertname": "PostgresUnavailable", "severity": "critical", "priority": "P0", "namespace": NS},
         "annotations": {"summary": "db down"}, "startsAt": "2026-12-21T00:00:00Z",
         "receivers": [{"name": "monitoring/codeplace-alert-routing/p0-discord"}]},
        {"labels": {"alertname": "BackendTargetDown", "priority": "P0", "namespace": "code-place-dev"},
         "receivers": [{"name": "p0-discord"}]},
        {"labels": {"alertname": "PublicEndpointDown", "severity": "warning", "namespace": NS},
         "receivers": [{"name": "monitoring/codeplace-alert-routing/dev-p1-muted"}]},
        {"labels": {"alertname": "Watchdog", "severity": "none"},
         "receivers": [{"name": "monitoring/codeplace-alert-routing/unmatched-muted"}, {"name": "null"}]},
        {"labels": {"alertname": "LonghornDiskUsageHigh", "severity": "warning", "namespace": "longhorn-system"},
         "receivers": [{"name": "p1-discord"}]},
    ]

    def fake_get(self, url, params=None, timeout=None):
        if url.endswith("/api/v2/alerts"):
            self.assertEqual(params["silenced"], "false")
            return mock.Mock(json=lambda: self.ALERTS, raise_for_status=lambda: None)
        else:
            name = next(k for k in self.VECTORS if k in params["query"])
            data = {"result": [{"metric": m, "value": [0, str(v)]} for m, v in self.VECTORS[name]]}
        return mock.Mock(json=lambda: {"status": "success", "data": data}, raise_for_status=lambda: None)

    def test_not_in_cluster_does_not_query(self):
        with mock.patch.object(infra, "NAMESPACE_FILE", "/nonexistent"), \
                mock.patch("conf.infra.requests.get") as get:
            self.assertEqual(infra.collect()["reason"], "not_in_cluster")
        get.assert_not_called()

    @mock.patch.dict("os.environ", {"PROMETHEUS_NAMESPACE": NS})
    def test_collects_from_prometheus(self):
        with mock.patch("conf.infra.requests.get", side_effect=self.fake_get):
            data = infra.collect()

        self.assertTrue(data["available"])
        self.assertEqual([a["name"] for a in data["alerts"]], ["PostgresUnavailable", "LonghornDiskUsageHigh"])
        backend = data["workloads"][0]
        self.assertEqual((backend["name"], backend["ready"], backend["desired"], backend["ok"], backend["restarts_1h"]),
                         ("backend", 5, 6, False, 3))
        self.assertIn({"name": "postgres", "ready": 2, "desired": 2, "restarts_1h": 0, "ok": True}, data["workloads"])
        self.assertEqual(data["nodes"], [{"name": "node-a", "cpu": 42, "memory": 60, "disk": 81}])
        self.assertEqual(data["storage"]["volumes"][0]["percent"], 80)
        self.assertEqual(data["storage"]["db_bytes"], 750000000)

    @mock.patch.dict("os.environ", {"PROMETHEUS_NAMESPACE": NS})
    def test_prometheus_down_is_reported_not_raised(self):
        with mock.patch("conf.infra.requests.get", side_effect=infra.requests.ConnectionError):
            self.assertEqual(infra.collect()["reason"], "prometheus_unreachable")

    @mock.patch.dict("os.environ", {"PROMETHEUS_NAMESPACE": NS})
    def test_slow_prometheus_stops_at_total_deadline(self):
        clock = iter(range(0, 100, 3))   # 질의 하나에 3초씩 걸린다고 본다
        with mock.patch("conf.infra.time.monotonic", side_effect=lambda: next(clock)), \
                mock.patch("conf.infra.requests.get", side_effect=self.fake_get) as get:
            self.assertEqual(infra.collect()["reason"], "prometheus_unreachable")
        self.assertLessEqual(get.call_count, 2)

    @mock.patch.dict("os.environ", {"PROMETHEUS_NAMESPACE": NS})
    def test_alertmanager_down_keeps_other_infra(self):
        def get(url, params=None, timeout=None):
            if url.endswith("/api/v2/alerts"):
                raise infra.requests.ConnectionError
            return self.fake_get(url, params, timeout)

        with mock.patch("conf.infra.requests.get", side_effect=get):
            data = infra.collect()

        self.assertTrue(data["available"])
        self.assertIsNone(data["alerts"])
        self.assertTrue(data["workloads"])
