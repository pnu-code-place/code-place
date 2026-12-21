import time
import os

from unittest import mock
from datetime import datetime, timedelta
from copy import deepcopy

from django.contrib import auth
from django.contrib.sessions.backends.cache import SessionStore as CacheOnlySessionStore
from django.core.cache import cache
from django.contrib.sessions.models import Session
from django.db import DatabaseError
from django.http.response import JsonResponse
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import decorators
from django.utils.timezone import now
from utils.api.tests import APIClient, APITestCase
from utils.api import APIView
from utils.shortcuts import rand_str
from options.options import SysOptions

from .models import AdminType, ProblemPermission, User
from .decorators import login_required, super_admin_required, scheduler_only
from utils.session_backend import SessionStore

from .views.oj import email_verified_key, email_code_attempts_key, email_code_key, email_code_cooldown_key, EMAIL_CODE_MAX_ATTEMPTS
from .middleware import (
    AdminRoleRequiredMiddleware,
    DURABLE_SESSION_MARKER,
    RequestIDMiddleware,
    RequestLogMiddleware,
    SessionRecordMiddleware,
)
from .views.oj import LOGIN_MAX_FAILURES
from .tasks import cleanup_expired_sessions, calculate_user_score_basis, calculate_user_score_fluctuation


class RequestIDMiddlewareTest(SimpleTestCase):

    def setUp(self):
        self.factory = RequestFactory()

    def test_generates_request_id_when_header_is_missing(self):
        middleware = RequestIDMiddleware(lambda request: JsonResponse({"ok": True}))
        request = self.factory.get("/")

        response = middleware(request)

        self.assertEqual(len(request.request_id), 32)
        self.assertEqual(response["X-Request-ID"], request.request_id)

    def test_accepts_existing_request_id_and_truncates_it(self):
        request_id = "a" * 150
        middleware = RequestIDMiddleware(lambda request: JsonResponse({"ok": True}))
        request = self.factory.get("/", HTTP_X_REQUEST_ID=request_id)

        response = middleware(request)

        self.assertEqual(request.request_id, "a" * 128)
        self.assertEqual(response["X-Request-ID"], request.request_id)

    def test_sanitizes_request_id_before_returning_response_header(self):
        middleware = RequestIDMiddleware(lambda request: JsonResponse({"ok": True}))
        request = self.factory.get("/", HTTP_X_REQUEST_ID="trace-1\nSet-Cookie:bad")

        response = middleware(request)

        self.assertEqual(request.request_id, "trace-1-Set-Cookie:bad")
        self.assertEqual(response["X-Request-ID"], request.request_id)

    def test_generates_request_id_when_header_has_no_safe_characters(self):
        middleware = RequestIDMiddleware(lambda request: JsonResponse({"ok": True}))
        request = self.factory.get("/", HTTP_X_REQUEST_ID="\n\t")

        response = middleware(request)

        self.assertEqual(len(request.request_id), 32)
        self.assertEqual(response["X-Request-ID"], request.request_id)


class RequestLogMiddlewareTest(SimpleTestCase):

    @mock.patch("account.middleware.HTTP_REQUEST_DURATION_SECONDS")
    @mock.patch("account.middleware.HTTP_REQUESTS_TOTAL")
    def test_records_request_metrics(self, requests_total, duration_seconds):
        request = RequestFactory().get("/api/problem")
        request.resolver_match = mock.Mock(view_name="problem_api")
        middleware = RequestLogMiddleware(lambda _: JsonResponse({}, status=201))

        middleware(request)

        requests_total.labels.assert_called_once_with("GET", "problem_api", "201")
        requests_total.labels.return_value.inc.assert_called_once()
        duration_seconds.labels.assert_called_once_with("GET", "problem_api")
        duration_seconds.labels.return_value.observe.assert_called_once()


class SessionRecordMiddlewareTest(SimpleTestCase):

    @staticmethod
    def make_session(data=None):
        values = dict(data or {})
        session = mock.MagicMock()
        session.session_key = "session-key"
        session.modified = False
        session.__contains__.side_effect = values.__contains__
        session.get.side_effect = values.get
        session.__getitem__.side_effect = values.__getitem__
        session.__setitem__.side_effect = values.__setitem__
        return session

    def setUp(self):
        self.middleware = SessionRecordMiddleware(lambda request: None)
        self.request = RequestFactory().get("/api/contest_rank", HTTP_USER_AGENT="test-agent")
        self.request.user = mock.Mock(is_authenticated=True)

    @mock.patch("account.middleware.now")
    def test_existing_cache_session_is_marked_for_database_persistence(self, current_time):
        current_time.return_value = now()
        self.request.session = self.make_session()

        self.middleware.process_request(self.request)

        self.assertTrue(self.request.session[DURABLE_SESSION_MARKER])
        self.assertEqual(self.request.session["last_activity"], current_time.return_value)
        self.assertTrue(self.request.session.modified)
        self.request.session.save.assert_not_called()

    @mock.patch("account.middleware.online.record")
    def test_stale_activity_records_online_student(self, record):
        self.request.user = mock.Mock(is_authenticated=True, id=7, admin_type=AdminType.REGULAR_USER)
        self.request.session = self.make_session()

        self.middleware.process_request(self.request)

        record.assert_called_once_with(7)

    @mock.patch("account.middleware.online.record")
    def test_admin_activity_is_not_recorded_online(self, record):
        self.request.user = mock.Mock(is_authenticated=True, id=1, admin_type=AdminType.SUPER_ADMIN)
        self.request.session = self.make_session()

        self.middleware.process_request(self.request)

        record.assert_not_called()

    @mock.patch("account.middleware.now")
    @mock.patch("account.middleware.online.record")
    def test_recent_activity_is_not_recorded_online_again(self, record, current_time):
        last_activity = now()
        current_time.return_value = last_activity + timedelta(seconds=30)
        self.request.user = mock.Mock(is_authenticated=True, id=7, admin_type=AdminType.REGULAR_USER)
        self.request.session = self.make_session({DURABLE_SESSION_MARKER: True, "user_agent": "test-agent",
                                                  "ip": "127.0.0.1", "last_activity": last_activity})

        self.middleware.process_request(self.request)

        record.assert_not_called()

    @mock.patch("account.middleware.now")
    def test_recent_activity_does_not_write_session_on_every_poll(self, current_time):
        last_activity = now()
        current_time.return_value = last_activity + timedelta(seconds=30)
        self.request.session = self.make_session({
            DURABLE_SESSION_MARKER: True,
            "user_agent": "test-agent",
            "ip": "127.0.0.1",
            "last_activity": last_activity,
        })

        self.middleware.process_request(self.request)

        self.assertEqual(self.request.session["last_activity"], last_activity)
        self.assertFalse(self.request.session.modified)
        self.request.session.save.assert_not_called()


class ResilientSessionBackendTest(TestCase):

    def test_legacy_cache_only_session_is_loaded_and_migrated_to_database(self):
        legacy_store = CacheOnlySessionStore()
        legacy_store["user_id"] = 42
        legacy_store.save()
        session_key = legacy_store.session_key
        self.assertFalse(Session.objects.filter(session_key=session_key).exists())

        store = SessionStore(session_key)
        self.assertEqual(store.load()["user_id"], 42)
        store.save()

        self.assertTrue(Session.objects.filter(session_key=session_key).exists())
        store.delete()

    def test_cache_failure_still_persists_and_loads_database_session(self):
        store = SessionStore()
        store["user_id"] = 42
        store["last_activity"] = now()
        with mock.patch.object(store._cache, "set", side_effect=ConnectionError("redis unavailable")):
            store.save()

        session_key = store.session_key
        database_session = Session.objects.get(session_key=session_key)
        self.assertEqual(store.decode(database_session.session_data)["user_id"], 42)

        fallback_store = SessionStore(session_key)
        with mock.patch.object(fallback_store._cache, "get", side_effect=ConnectionError("redis unavailable")), \
                mock.patch.object(fallback_store._cache, "set", side_effect=ConnectionError("redis unavailable")):
            fallback_data = fallback_store.load()
            self.assertEqual(fallback_data["user_id"], 42)
            self.assertIsInstance(fallback_data["last_activity"], datetime)

    def test_cache_failure_does_not_prevent_database_session_deletion(self):
        store = SessionStore()
        store["user_id"] = 42
        store.save()
        session_key = store.session_key

        with mock.patch.object(store._cache, "delete", side_effect=ConnectionError("redis unavailable")):
            store.delete()

        self.assertFalse(Session.objects.filter(session_key=session_key).exists())

    def test_cleanup_expired_sessions_keeps_active_sessions(self):
        expired_store = SessionStore()
        expired_store["user_id"] = 1
        expired_store.set_expiry(-1)
        expired_store.save()

        active_store = SessionStore()
        active_store["user_id"] = 2
        active_store.save()

        deleted = cleanup_expired_sessions.run()

        self.assertEqual(deleted, 1)
        self.assertFalse(Session.objects.filter(session_key=expired_store.session_key).exists())
        self.assertTrue(Session.objects.filter(session_key=active_store.session_key).exists())


class AdminRoleRequiredMiddlewareTest(SimpleTestCase):

    def setUp(self):
        self.factory = RequestFactory()

    def test_admin_api_requires_login_with_http_401(self):
        middleware = AdminRoleRequiredMiddleware(lambda request: JsonResponse({"ok": True}))
        request = self.factory.get("/api/admin/problem")
        request.user = mock.MagicMock()
        request.user.is_authenticated = False

        response = middleware(request)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data, {"error": "login-required", "data": "Please login in first"})

    def test_admin_api_requires_admin_role_with_http_403(self):
        middleware = AdminRoleRequiredMiddleware(lambda request: JsonResponse({"ok": True}))
        request = self.factory.get("/api/admin/problem")
        request.user = mock.MagicMock()
        request.user.is_authenticated = True
        request.user.is_admin_role.return_value = False

        response = middleware(request)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data, {"error": "login-required", "data": "Please login in first"})

    def test_admin_api_check_ignores_path_case(self):
        middleware = AdminRoleRequiredMiddleware(lambda request: JsonResponse({"ok": True}))
        request = self.factory.get("/api/Admin/problem")
        request.user = mock.MagicMock()
        request.user.is_authenticated = False

        response = middleware(request)

        self.assertEqual(response.status_code, 401)


class PermissionDecoratorTest(APITestCase):
    """
    데코레이터 테스트
    """

    def setUp(self):
        self.regular_user = User.objects.create(username="regular_user")
        self.admin = User.objects.create(username="admin")
        self.super_admin = User.objects.create(username="super_admin")
        self.request = mock.MagicMock()
        self.request.user.is_authenticated = mock.MagicMock()

    def test_login_required(self):
        class TestAPIView(APIView):

            @login_required
            def get(self, request):
                return self.success("Success")

        self.request.user.is_authenticated = False

        response = TestAPIView().get(self.request)

        self.assertEqual(response.status_code, 401)
        self.assertFailed(response, "Please login first")

    def test_admin_required(self):
        pass

    def test_super_admin_required(self):
        class TestAPIView(APIView):

            @super_admin_required
            def get(self, request):
                return self.success("Success")

        admin_request = mock.MagicMock()
        admin_request.user.is_authenticated = True
        admin_request.user.is_disabled = False
        admin_request.user.is_super_admin.return_value = False
        super_request = mock.MagicMock()
        super_request.user.is_authenticated = True
        super_request.user.is_disabled = False
        super_request.user.is_super_admin.return_value = True

        self.assertEqual(TestAPIView().get(super_request).status_code, 200)
        self.assertEqual(TestAPIView().get(admin_request).status_code, 403)

    def test_decorator_keeps_no_request_state(self):
        # 데코레이터 객체는 스레드끼리 공유되므로 요청을 저장하면 다른 요청의 권한으로 검사될 수 있다
        decorator = login_required(lambda view, request: "ok")
        request = mock.MagicMock()
        request.user.is_authenticated = True
        request.user.is_disabled = False
        self.assertEqual(decorator(None, request), "ok")
        self.assertFalse(hasattr(decorator, "request"))


class SchedulerOnlyDecoratorTest(APITestCase):
    """SchedulerOnly Decorator Test"""

    class TestAPIView(APIView):
        """ Test APIView to test scheduler_only decorator"""

        @scheduler_only
        def post(self, request):
            return self.success("Success")

    def setUp(self) -> None:
        """Set up the test case with a request factory and a test view."""
        self.factory = RequestFactory()
        self.view = self.TestAPIView()

    def test_empty_environment_token(self):
        """ Test when SCHEDULER_TOKEN is not set in the environment."""
        request = self.factory.post("/", HTTP_X_SCHEDULER_TOKEN='secret')
        response = self.view.post(request)
        self.assertEqual(response.status_code, 403)
        self.assertFailed(response)

    def test_missing_header_token(self):
        """ Test when SCHEDULER_TOKEN is not set in the environment and request header is missing."""
        with mock.patch('os.environ', {}):
            request = self.factory.post("/")
            response = self.view.post(request)
        self.assertEqual(response.status_code, 403)
        self.assertFailed(response)

    def test_valid_token(self):
        """ Test when SCHEDULER_TOKEN is set and matches the request header."""
        with mock.patch('os.environ', {'SCHEDULER_TOKEN': 'secret'}):
            request = self.factory.post("/", HTTP_X_SCHEDULER_TOKEN='secret')
            response = self.view.post(request)
        self.assertSuccess(response)

    def test_invalid_token(self):
        """ Test when SCHEDULER_TOKEN is set but does not match the request header."""
        with mock.patch('os.environ', {'SCHEDULER_TOKEN': 'secret'}):
            request = self.factory.post("/", HTTP_X_SCHEDULER_TOKEN='wrong_secret')
            response = self.view.post(request)
        self.assertEqual(response.status_code, 403)
        self.assertFailed(response)


class DuplicateUserCheckAPITest(APITestCase):
    """
    닉네임 또는 이메일 유효성 검사 API 테스트
    """

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.email = "test@test.com"
        self.username = "test"
        self.password = "test1234!"
        self.create_user(email=self.email, username=self.username, password=self.password, login=False)
        self.url = self.reverse("check_username_or_email")

    def test_duplicate_username(self):
        resp = self.client.post(self.url, data={"username": "test"})
        data = resp.data["data"]
        self.assertEqual(data["username"], True)
        resp = self.client.post(self.url, data={"username": "Test"})
        self.assertEqual(resp.data["data"]["username"], True)

    def test_ok_username(self):
        resp = self.client.post(self.url, data={"username": "test1"})
        data = resp.data["data"]
        self.assertFalse(data["username"])

    def test_duplicate_email(self):
        resp = self.client.post(self.url, data={"email": "test@test.com"})
        self.assertEqual(resp.data["data"]["email"], True)
        resp = self.client.post(self.url, data={"email": "Test@Test.com"})
        self.assertTrue(resp.data["data"]["email"])

    def test_ok_email(self):
        resp = self.client.post(self.url, data={"email": "aa@test.com"})
        self.assertFalse(resp.data["data"]["email"])


class UserLoginAPITest(APITestCase):
    """
    로그인 API 테스트
    """

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.email = "test@test.com"
        self.username = "test"
        self.password = "test1234!"
        self.user = self.create_user(email=self.email, username=self.username, password=self.password, login=False)
        self.login_url = self.reverse("user_login_api")
        cache.delete(f"login_failures:{self.email}")

    def test_login_with_correct_info(self):
        response = self.client.post(self.login_url, data={"username": self.email, "password": self.password})
        self.assertDictEqual(response.data, {"error": None, "data": "Succeeded"})

        user = auth.get_user(self.client)
        self.assertTrue(user.is_authenticated)

    def test_login_with_correct_info_upper_username(self):
        resp = self.client.post(self.login_url, data={"username": self.email.upper(), "password": self.password})
        self.assertDictEqual(resp.data, {"error": None, "data": "Succeeded"})
        user = auth.get_user(self.client)
        self.assertTrue(user.is_authenticated)

    def test_login_with_wrong_info(self):
        response = self.client.post(self.login_url, data={"username": self.email, "password": "invalid_password"})
        self.assertDictEqual(response.data, {"error": "error", "data": "Invalid username or password"})

        user = auth.get_user(self.client)
        self.assertFalse(user.is_authenticated)

    def test_user_disabled(self):
        self.user.is_disabled = True
        self.user.save()
        resp = self.client.post(self.login_url, data={"username": self.email, "password": self.password})
        self.assertDictEqual(resp.data, {"error": "error", "data": "Your account has been disabled"})

    def test_login_locked_after_too_many_failures(self):
        for _ in range(LOGIN_MAX_FAILURES):
            self.client.post(self.login_url, data={"username": self.email.upper(), "password": "invalid_password"})

        resp = self.client.post(self.login_url, data={"username": self.email, "password": self.password})
        self.assertFailed(resp, "로그인 시도가 너무 많습니다. 10분 뒤에 다시 시도해 주세요.")
        self.assertFalse(auth.get_user(self.client).is_authenticated)

    def test_login_works_when_failure_counter_is_down(self):
        with mock.patch("utils.throttling.cache.get", side_effect=ConnectionError("redis down")):
            resp = self.client.post(self.login_url, data={"username": self.email, "password": self.password})
        self.assertSuccess(resp)


class CaptchaTest(APITestCase):

    def _set_captcha(self, session):
        captcha = rand_str(4)
        session["_django_captcha_key"] = captcha
        session["_django_captcha_expires_time"] = int(time.time()) + 30
        session.save()
        return captcha


class UserRegisterAPITest(CaptchaTest):

    def setUp(self):
        self.client = APIClient()
        self.register_url = self.reverse("user_register_api")
        self.email = "test@pusan.ac.kr"
        self.username = "test"
        self.password = "test1234!"
        self.create_school_fixtures(1, "Test", 1, "Test")
        cache.set(email_verified_key(self.email), True)
        self.data = {
            "email": "test@pusan.ac.kr",
            "password": "test1234!",
            "username": "test",
            "real_name": "realname",
            "student_id": "202400000",
            "collegeId": 1,
            "departmentId": 1,
            "privacy_agreed": True
        }

    def test_website_config_limit(self):
        SysOptions.allow_register = False
        resp = self.client.post(self.register_url, data=self.data)
        self.assertDictEqual(resp.data, {"error": "error", "data": "Register function has been disabled by admin"})

    def test_register_with_correct_info(self):
        response = self.client.post(self.register_url, data=self.data)
        self.assertDictEqual(response.data, {"error": None, "data": "Succeeded"})

    def test_register_without_privacy_agreement(self):
        expected = {"error": "error", "data": "Privacy policy agreement is required"}
        self.data["privacy_agreed"] = False
        response = self.client.post(self.register_url, data=self.data)
        self.assertDictEqual(response.data, expected)
        del self.data["privacy_agreed"]
        response = self.client.post(self.register_url, data=self.data)
        self.assertDictEqual(response.data, expected)
        self.assertFalse(User.objects.filter(username=self.username).exists())

    def test_username_already_exists(self):
        self.test_register_with_correct_info()
        cache.set(email_verified_key(self.email), True)
        self.data["username"] = "test"
        response = self.client.post(self.register_url, data=self.data)
        self.assertDictEqual(response.data, {"error": "error", "data": "nickname already exists"})

    def test_email_already_exists(self):
        self.test_register_with_correct_info()
        cache.set(email_verified_key(self.email), True)
        self.data["username"] = "user_2"
        response = self.client.post(self.register_url, data=self.data)
        self.assertDictEqual(response.data, {"error": "error", "data": "email already exists"})

    def test_register_without_email_verification(self):
        cache.delete(email_verified_key(self.email))
        response = self.client.post(self.register_url, data=self.data)
        self.assertEqual(response.data["error"], "error")
        self.assertFalse(User.objects.filter(username=self.username).exists())

    def test_register_with_non_school_email(self):
        cache.set(email_verified_key("qa@example.invalid"), True)
        self.data["email"] = "qa@example.invalid"
        response = self.client.post(self.register_url, data=self.data)
        self.assertEqual(response.data["error"], "error")
        self.assertFalse(User.objects.filter(username=self.username).exists())

    def test_email_case_variant_is_duplicate(self):
        User.objects.create(username="kim", email="Test@pusan.ac.kr")
        response = self.client.post(self.register_url, data=self.data)
        self.assertDictEqual(response.data, {"error": "error", "data": "email already exists"})

    def test_verification_is_used_once(self):
        self.test_register_with_correct_info()
        self.assertIsNone(cache.get(email_verified_key(self.email)))


class UserEmailValidCheckAPITest(APITestCase):

    def setUp(self):
        self.apply_url = self.reverse("apply_user_email_valid_check")
        self.check_url = self.reverse("user_email_valid_check")

    @mock.patch("account.views.oj.send_email_async.apply_async")
    def test_apply_rejects_non_school_email(self, apply_async):
        response = self.client.post(self.apply_url, data={"email": "qa@example.invalid"})
        self.assertEqual(response.status_code, 400)
        apply_async.assert_not_called()

    @mock.patch("account.views.oj.send_email_async.apply_async")
    def test_correct_code_marks_email_verified(self, apply_async):
        email = "Student@Pusan.ac.kr"
        cache.delete(email_code_cooldown_key(email.lower()))
        self.client.post(self.apply_url, data={"email": email})
        code = cache.get(email_code_key(email.lower()))
        response = self.client.post(self.check_url, data={"email": email, "code": code})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(cache.get(email_verified_key(email.lower())))

    def test_wrong_code_does_not_mark_email_verified(self):
        email = "other@pusan.ac.kr"
        cache.delete(email_verified_key(email))
        cache.set(email_code_key(email), "abcdef")
        self.client.post(self.check_url, data={"email": email, "code": "000000"})
        self.assertIsNone(cache.get(email_verified_key(email)))

    def test_code_is_discarded_after_too_many_wrong_attempts(self):
        email = "brute@pusan.ac.kr"
        cache.set(email_code_key(email), "abcdef")
        cache.delete(email_code_attempts_key(email))
        for _ in range(EMAIL_CODE_MAX_ATTEMPTS):
            self.client.post(self.check_url, data={"email": email, "code": "000000"})
        response = self.client.post(self.check_url, data={"email": email, "code": "abcdef"})
        self.assertNotEqual(response.status_code, 200)
        self.assertIsNone(cache.get(email_verified_key(email)))

    @mock.patch("account.views.oj.send_email_async.apply_async")
    def test_apply_cannot_write_other_cache_keys(self, apply_async):
        # 이메일 값이 캐시 키로 그대로 쓰이면 인증 플래그나 채점 대기열을 덮어쓸 수 있었다
        victim = "victim@pusan.ac.kr"
        cache.delete(email_verified_key(victim))
        for raw in ["email_verified:" + victim, "email_code_attempts:" + victim, "waiting_queue", "1"]:
            response = self.client.post(self.apply_url, data={"email": raw})
            self.assertEqual(response.status_code, 400)
        self.assertIsNone(cache.get(email_verified_key(victim)))
        self.assertIsNone(cache.get("waiting_queue"))
        apply_async.assert_not_called()

    @mock.patch("account.views.oj.send_email_async.apply_async")
    def test_apply_has_resend_cooldown(self, apply_async):
        email = "cooldown@pusan.ac.kr"
        cache.delete(email_code_cooldown_key(email))
        first = self.client.post(self.apply_url, data={"email": email})
        second = self.client.post(self.apply_url, data={"email": email})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 400)
        self.assertEqual(apply_async.call_count, 1)


class SessionManagementAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.email = "test@test.com"
        self.username = "test"
        self.password = "test1234!"
        self.create_user(email=self.email, username=self.username, password=self.password, login=False)
        self.url = self.reverse("session_management_api")
        login_url = self.reverse("user_login_api")
        self.client.post(login_url, data={"username": self.email, "password": self.password})

    def test_get_sessions(self):
        resp = self.client.get(self.url)
        self.assertSuccess(resp)
        data = resp.data["data"]
        self.assertEqual(len(data), 1)
        self.assertNotIn("session_key", data[0])
        self.assertNotIn(self.client.session.session_key, str(data))

    def test_delete_session_with_invalid_key(self):
        resp = self.client.delete(self.url + "?session_id=aaaaaaaaaa")
        self.assertDictEqual(resp.data, {"error": "error", "data": "Invalid session_id"})

    def test_delete_session_by_id(self):
        sid = self.client.get(self.url).data["data"][0]["session_id"]
        resp = self.client.delete(self.url + f"?session_id={sid}")
        self.assertSuccess(resp)
        self.assertEqual(User.objects.get(username=self.username).session_keys, [])

    def test_disabled_user_session_is_logged_out(self):
        User.objects.filter(username=self.username).update(is_disabled=True)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 401)
        # 다시 활성화해도 이전 세션은 남아 있지 않다
        User.objects.filter(username=self.username).update(is_disabled=False)
        self.assertEqual(self.client.get(self.url).status_code, 401)


#
# class UserProfileAPITest(APITestCase):
#     def setUp(self):
#         self.url = self.reverse("user_profile_api")
#
#     def test_get_profile_without_login(self):
#         resp = self.client.get(self.url)
#         self.assertDictEqual(resp.data, {"error": None, "data": None})
#
#     def test_get_profile(self):
#         self.create_user("test", "test123")
#         resp = self.client.get(self.url)
#         self.assertSuccess(resp)
#
#     def test_update_profile(self):
#         self.create_user("test", "test123")
#         update_data = {"real_name": "zemal", "submission_number": 233, "language": "en-US"}
#         resp = self.client.put(self.url, data=update_data)
#         self.assertSuccess(resp)
#         data = resp.data["data"]
#         self.assertEqual(data["real_name"], "zemal")
#         self.assertEqual(data["submission_number"], 0)
#         self.assertEqual(data["language"], "en-US")


@mock.patch("account.views.oj.send_email_async.apply_async")
class ApplyResetPasswordAPITest(CaptchaTest):
    """
    비밀번호 재설정 (로그인 전) 이메일 발송 API 테스트
    """

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.email = "test@test.com"
        self.username = "test"
        self.password = "test1234!"
        self.create_user(email=self.email, username=self.username, password=self.password, login=False)
        self.url = self.reverse("apply_reset_password_api")
        self.data = {"email": "test@test.com", "captcha": self._set_captcha(self.client.session)}

    def _refresh_captcha(self):
        self.data["captcha"] = self._set_captcha(self.client.session)

    def test_apply_reset_password(self, send_email_apply_async):
        resp = self.client.post(self.url, data=self.data)
        self.assertSuccess(resp)
        send_email_apply_async.assert_called()

    def test_apply_reset_password_twice_in_20_mins(self, send_email_apply_async):
        self.test_apply_reset_password()
        send_email_apply_async.reset_mock()
        self._refresh_captcha()
        resp = self.client.post(self.url, data=self.data)
        self.assertDictEqual(resp.data, {"error": "error", "data": "You can only reset password once per 20 minutes"})
        send_email_apply_async.assert_not_called()

    def test_apply_reset_password_again_after_20_mins(self, send_email_apply_async):
        self.test_apply_reset_password()
        user = User.objects.first()
        user.reset_password_token_expire_time = now() - timedelta(minutes=21)
        user.save()
        self._refresh_captcha()
        self.test_apply_reset_password()


class ResetPasswordAPITest(CaptchaTest):
    """
    비밀번호 재설정 (로그인 전) API 테스트
    """

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.create_user(email="test@test.com", username="test", password="test1234!", login=False)
        self.url = self.reverse("reset_password_api")
        user = User.objects.first()
        user.reset_password_token = "online_judge?"
        user.reset_password_token_expire_time = now() + timedelta(minutes=20)
        user.save()
        self.data = {
            "token": user.reset_password_token,
            "captcha": self._set_captcha(self.client.session),
            "password": "test1111!"
        }

    def test_reset_password_with_invalid_password(self):
        # 8자보다 짧은 비밀번호
        self.data["password"] = "invalid"
        resp = self.client.post(self.url, data=self.data)
        self.assertDictEqual(resp.data, {
            "error": "invalid-password",
            "data": "password: Ensure this field has at least 8 characters."
        })
        # 특수문자 없는 비밀번호
        self.data["password"] = "aaaaa33234"
        resp = self.client.post(self.url, data=self.data)
        self.assertDictEqual(resp.data, {
            "error": "invalid-password",
            "data": "password: This value does not match the required pattern."
        })
        # 숫자 없는 비밀번호
        self.data["password"] = "aaaaa!!!!!"
        resp = self.client.post(self.url, data=self.data)
        self.assertDictEqual(resp.data, {
            "error": "invalid-password",
            "data": "password: This value does not match the required pattern."
        })

    def test_reset_password_with_correct_token(self):
        resp = self.client.post(self.url, data=self.data)
        self.assertSuccess(resp)
        self.assertTrue(self.client.login(username="test@test.com", password="test1111!"))

    def test_reset_password_with_invalid_token(self):
        self.data["token"] = "aaaaaaaaaaa"
        resp = self.client.post(self.url, data=self.data)
        self.assertDictEqual(resp.data, {"error": "error", "data": "Token does not exist"})

    def test_reset_password_with_expired_token(self):
        user = User.objects.first()
        user.reset_password_token_expire_time = now() - timedelta(seconds=30)
        user.save()
        resp = self.client.post(self.url, data=self.data)
        self.assertDictEqual(resp.data, {"error": "error", "data": "Token has expired"})


class GenerateUserAPITest(APITestCase):

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.create_super_admin()
        self.url = self.reverse("generate_user_api")
        self.data = {
            "college": 1,
            "department": 1,
            "prefix": "pre",
            "num_of_mock": 10,
        }

    def test_error_case(self):
        data = deepcopy(self.data)
        data["prefix"] = "a" * 11
        resp = self.client.post(self.url, data=data)
        self.assertEqual(resp.data["data"], "prefix: Ensure this field has no more than 10 characters.")

        data2 = deepcopy(self.data)
        data2["num_of_mock"] = 21
        resp = self.client.post(self.url, data=data2)
        self.assertEqual(resp.data["data"], "num_of_mock: Ensure this value is less than or equal to 20.")

    @mock.patch("account.views.admin.xlsxwriter.Workbook")
    def test_generate_user_success(self, mock_workbook):
        resp = self.client.post(self.url, data=self.data)
        self.assertSuccess(resp)
        mock_workbook.assert_called()


class CalculateUserScoreBasisAPITest(APITestCase):
    """Calculate User Score Basis API Test"""

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.create_user(email="test@test.com", username="test", password="test1234!", login=False)
        self.user = User.objects.first()

    def test_successful_calculate_user_score_basis(self):
        user_score = self.user.userscore
        user_score.yesterday_score = 100
        user_score.total_score = 200
        user_score.save()

        calculate_user_score_basis()

        user_score.refresh_from_db()

        self.assertEqual(user_score.yesterday_score, 200)
        self.assertEqual(user_score.fluctuation, 0)

    def test_database_error_calculate_user_score_basis(self):
        user_score = self.user.userscore
        user_score.yesterday_score = 100
        user_score.total_score = 200
        user_score.save()

        with mock.patch('account.models.UserScore.objects.update', side_effect=DatabaseError("Test Database Error")):
            with self.assertRaises(DatabaseError):
                calculate_user_score_basis()
        self.assertEqual(user_score.yesterday_score, 100)


class CalculateUserScoreFluctuationAPITest(APITestCase):
    """Calculate User Score Fluctuation API Test"""

    def setUp(self):
        self.create_school_fixtures(college_id=1, college_name="Test", department_id=1, department_name="Test")
        self.create_user(email="test@test.com", username="test", password="test1234!", login=False)
        self.user = User.objects.first()
        self.url = self.reverse("calculate_user_score_fluctuation_api")

    def test_successful_calculate_user_score_fluctuation(self):
        user_score = self.user.userscore
        user_score.yesterday_score = 100
        user_score.total_score = 300
        user_score.fluctuation = 0
        user_score.save()

        calculate_user_score_fluctuation()

        user_score.refresh_from_db()

        self.assertEqual(user_score.fluctuation, 200)    # 300 - 100 = 200

    def test_database_error_calculate_user_score_fluctuation(self):
        user_score = self.user.userscore
        user_score.yesterday_score = 100
        user_score.total_score = 300
        user_score.fluctuation = 0
        user_score.save()

        with mock.patch('account.models.UserScore.objects.update', side_effect=DatabaseError("Test Database Error")):
            with self.assertRaises(DatabaseError):
                calculate_user_score_fluctuation()
        self.assertEqual(user_score.fluctuation, 0)    # Fluctuation should not change if error occurs


# class UserChangePasswordAPITest(APITestCase):
#     def setUp(self):
#         self.url = self.reverse("user_change_password_api")
#
#         # Create user at first
#         self.username = "test_user"
#         self.old_password = "testuserpassword"
#         self.new_password = "new_password"
#         self.user = self.create_user(username=self.username, password=self.old_password, login=False)
#
#         self.data = {"old_password": self.old_password, "new_password": self.new_password}
#
#     def _get_tfa_code(self):
#         user = User.objects.first()
#         code = OtpAuth(user.tfa_token).totp()
#         if len(str(code)) < 6:
#             code = (6 - len(str(code))) * "0" + str(code)
#         return code
#
#     def test_login_required(self):
#         response = self.client.post(self.url, data=self.data)
#         self.assertEqual(response.data, {"error": "permission-denied", "data": "Please login first"})
#
#     def test_valid_ola_password(self):
#         self.assertTrue(self.client.login(username=self.username, password=self.old_password))
#         response = self.client.post(self.url, data=self.data)
#         self.assertEqual(response.data, {"error": None, "data": "Succeeded"})
#         self.assertTrue(self.client.login(username=self.username, password=self.new_password))
#
#     def test_invalid_old_password(self):
#         self.assertTrue(self.client.login(username=self.username, password=self.old_password))
#         self.data["old_password"] = "invalid"
#         response = self.client.post(self.url, data=self.data)
#         self.assertEqual(response.data, {"error": "error", "data": "Invalid old password"})
#
#     def test_tfa_code_required(self):
#         self.user.two_factor_auth = True
#         self.user.tfa_token = "tfa_token"
#         self.user.save()
#         self.assertTrue(self.client.login(username=self.username, password=self.old_password))
#         self.data["tfa_code"] = rand_str(6)
#         resp = self.client.post(self.url, data=self.data)
#         self.assertEqual(resp.data, {"error": "error", "data": "Invalid two factor verification code"})
#
#         self.data["tfa_code"] = self._get_tfa_code()
#         resp = self.client.post(self.url, data=self.data)
#         self.assertSuccess(resp)

#
# class UserRankAPITest(APITestCase):
#     def setUp(self):
#         self.url = self.reverse("user_rank_api")
#         self.create_user("test1", "test123", login=False)
#         self.create_user("test2", "test123", login=False)
#         test1 = User.objects.get(username="test1")
#         profile1 = test1.userprofile
#         profile1.submission_number = 10
#         profile1.accepted_number = 10
#         profile1.total_score = 240
#         profile1.save()
#
#         test2 = User.objects.get(username="test2")
#         profile2 = test2.userprofile
#         profile2.submission_number = 15
#         profile2.accepted_number = 10
#         profile2.total_score = 700
#         profile2.save()
#
#     def test_get_acm_rank(self):
#         resp = self.client.get(self.url, data={"rule": ContestRuleType.ACM})
#         self.assertSuccess(resp)
#         data = resp.data["data"]["results"]
#         self.assertEqual(data[0]["user"]["username"], "test1")
#         self.assertEqual(data[1]["user"]["username"], "test2")
#
#     def test_get_oi_rank(self):
#         resp = self.client.get(self.url, data={"rule": ContestRuleType.OI})
#         self.assertSuccess(resp)
#         data = resp.data["data"]["results"]
#         self.assertEqual(data[0]["user"]["username"], "test2")
#         self.assertEqual(data[1]["user"]["username"], "test1")
#
#     def test_admin_role_filted(self):
#         self.create_admin("admin", "admin123")
#         admin = User.objects.get(username="admin")
#         profile1 = admin.userprofile
#         profile1.submission_number = 20
#         profile1.accepted_number = 5
#         profile1.total_score = 300
#         profile1.save()
#         resp = self.client.get(self.url, data={"rule": ContestRuleType.ACM})
#         self.assertSuccess(resp)
#         self.assertEqual(len(resp.data["data"]), 2)
#
#         resp = self.client.get(self.url, data={"rule": ContestRuleType.OI})
#         self.assertSuccess(resp)
#         self.assertEqual(len(resp.data["data"]), 2)

#
#
# class AdminUserTest(APITestCase):
#     def setUp(self):
#         self.user = self.create_super_admin(login=True)
#         self.username = self.password = "test"
#         self.regular_user = self.create_user(username=self.username, password=self.password, login=False)
#         self.url = self.reverse("user_admin_api")
#         self.data = {"id": self.regular_user.id, "username": self.username, "real_name": "test_name",
#                      "email": "test@qq.com", "admin_type": AdminType.REGULAR_USER,
#                      "problem_permission": ProblemPermission.OWN, "open_api": True,
#                      "two_factor_auth": False, "is_disabled": False}
#
#     def test_user_list(self):
#         response = self.client.get(self.url)
#         self.assertSuccess(response)
#
#     def test_edit_user_successfully(self):
#         response = self.client.put(self.url, data=self.data)
#         self.assertSuccess(response)
#         resp_data = response.data["data"]
#         self.assertEqual(resp_data["username"], self.username)
#         self.assertEqual(resp_data["email"], "test@qq.com")
#         self.assertEqual(resp_data["open_api"], True)
#         self.assertEqual(resp_data["two_factor_auth"], False)
#         self.assertEqual(resp_data["is_disabled"], False)
#         self.assertEqual(resp_data["problem_permission"], ProblemPermission.NONE)
#
#         self.assertTrue(self.regular_user.check_password("test"))
#
#     def test_edit_user_password(self):
#         data = self.data
#         new_password = "testpassword"
#         data["password"] = new_password
#         response = self.client.put(self.url, data=data)
#         self.assertSuccess(response)
#         user = User.objects.get(id=self.regular_user.id)
#         self.assertFalse(user.check_password(self.password))
#         self.assertTrue(user.check_password(new_password))
#
#     def test_edit_user_tfa(self):
#         data = self.data
#         self.assertIsNone(self.regular_user.tfa_token)
#         data["two_factor_auth"] = True
#         response = self.client.put(self.url, data=data)
#         self.assertSuccess(response)
#         resp_data = response.data["data"]
#         # if `tfa_token` is None, a new value will be generated
#         self.assertTrue(resp_data["two_factor_auth"])
#         token = User.objects.get(id=self.regular_user.id).tfa_token
#         self.assertIsNotNone(token)
#
#         response = self.client.put(self.url, data=data)
#         self.assertSuccess(response)
#         resp_data = response.data["data"]
#         # if `tfa_token` is not None, the value is not changed
#         self.assertTrue(resp_data["two_factor_auth"])
#         self.assertEqual(User.objects.get(id=self.regular_user.id).tfa_token, token)
#
#     def test_edit_user_openapi(self):
#         data = self.data
#         self.assertIsNone(self.regular_user.open_api_appkey)
#         data["open_api"] = True
#         response = self.client.put(self.url, data=data)
#         self.assertSuccess(response)
#         resp_data = response.data["data"]
#         # if `open_api_appkey` is None, a new value will be generated
#         self.assertTrue(resp_data["open_api"])
#         key = User.objects.get(id=self.regular_user.id).open_api_appkey
#         self.assertIsNotNone(key)
#
#         response = self.client.put(self.url, data=data)
#         self.assertSuccess(response)
#         resp_data = response.data["data"]
#         # if `openapi_app_key` is not None, the value is not changed
#         self.assertTrue(resp_data["open_api"])
#         self.assertEqual(User.objects.get(id=self.regular_user.id).open_api_appkey, key)
#
#     def test_import_users(self):
#         data = {"users": [["user1", "pass1", "eami1@e.com", "user1"],
#                           ["user2", "pass3", "eamil3@e.com", "user2"]]
#                 }
#         resp = self.client.post(self.url, data)
#         self.assertSuccess(resp)
#         # successfully created 2 users
#         self.assertEqual(User.objects.all().count(), 4)
#
#     def test_import_duplicate_user(self):
#         data = {"users": [["user1", "pass1", "eami1@e.com", "user1"],
#                           ["user1", "pass1", "eami1@e.com", "user1"]]
#                 }
#         resp = self.client.post(self.url, data)
#         self.assertFailed(resp, "DETAIL:  Key (username)=(user1) already exists.")
#         # no user is created
#         self.assertEqual(User.objects.all().count(), 2)
#
#     def test_delete_users(self):
#         self.test_import_users()
#         user_ids = User.objects.filter(username__in=["user1", "user2"]).values_list("id", flat=True)
#         user_ids = ",".join([str(id) for id in user_ids])
#         resp = self.client.delete(self.url + "?id=" + user_ids)
#         self.assertSuccess(resp)
#         self.assertEqual(User.objects.all().count(), 2)
