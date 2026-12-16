import hashlib
import os
from datetime import datetime, timedelta, timezone as datetime_timezone
from importlib import import_module
import json

import qrcode
from django.conf import settings
from django.contrib import auth
from django.db.models.functions import Concat
from django.template.loader import render_to_string
from django.utils.decorators import method_decorator
from django.utils.timezone import now
from django.views.decorators.csrf import ensure_csrf_cookie, csrf_exempt
from otpauth import TOTP
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import HttpResponseBadRequest, HttpResponseNotFound, HttpResponseForbidden, HttpResponseServerError, \
    JsonResponse
from django.db.models import F, Count, Q, Sum, Value, TextField
from django.db import DatabaseError, transaction

from contest.models import Contest
from problem.models import Problem
from school.models import College, Department
from utils.constants import ContestRuleType, UNDEFINED_SMTP_USER, EMAIL_SUFFIX
from options.options import SysOptions
from utils.api import APIView, validate_serializer, CSRFExemptAPIView
from utils.captcha import Captcha
from utils.shortcuts import rand_str, img2base64, datetime2str
from utils.throttling import failure_count, record_failure
from ..decorators import login_required, scheduler_only
from ..models import User, UserProfile, AdminType, UserScore, UserSolved
from ..serializers import (ApplyResetPasswordSerializer, ResetPasswordSerializer, UserChangePasswordSerializer,
                           UserLoginSerializer, UserRegisterSerializer, UsernameOrEmailCheckSerializer,
                           RankInfoSerializer, SSOSerializer)
from ..serializers import TwoFactorAuthCodeSerializer
from ..tasks import send_email_async


EMAIL_VERIFIED_TTL_SEC = 60 * 30
EMAIL_CODE_MAX_ATTEMPTS = 5
EMAIL_CODE_RESEND_COOLDOWN_SEC = 60


def email_verified_key(email):
    return f"email_verified:{email}"


def email_code_attempts_key(email):
    return f"email_code_attempts:{email}"


def email_code_key(email):
    # 캐시는 채점 대기열, 제출 제한 같은 키와 같은 공간이라 사용자 입력을 키로 바로 쓰지 않는다
    return f"email_code:{email}"


def email_code_cooldown_key(email):
    return f"email_code_cooldown:{email}"


def normalize_school_email(raw):
    """학교 메일 형식이면 소문자 주소를, 아니면 None을 돌려준다"""
    if not isinstance(raw, str):
        return None
    email = raw.strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        return None
    if not email.endswith(EMAIL_SUFFIX) or email.count("@") != 1:
        return None
    return email


def get_totp_auth(token):
    return TOTP(token.encode("utf-8"))


def valid_totp(token, code):
    code = str(code)
    if not code.isdigit() or len(code) > 6:
        return False
    return get_totp_auth(token).verify(int(code))


class TwoFactorAuthAPI(APIView):

    @login_required
    def get(self, request):
        """
        Get QR code
        """
        user = request.user
        if user.two_factor_auth:
            return self.error("2FA is already turned on")
        token = rand_str()
        user.tfa_token = token
        user.save()

        label = f"{SysOptions.website_name_shortcut}:{user.username}"
        image = qrcode.make(get_totp_auth(token).to_uri(label, SysOptions.website_name.replace(" ", "")))
        return self.success(img2base64(image))

    @login_required
    @validate_serializer(TwoFactorAuthCodeSerializer)
    def post(self, request):
        """
        Open 2FA
        """
        code = request.data["code"]
        user = request.user
        if valid_totp(user.tfa_token, code):
            user.two_factor_auth = True
            user.save()
            return self.success("Succeeded")
        else:
            return self.error("Invalid code")

    @login_required
    @validate_serializer(TwoFactorAuthCodeSerializer)
    def put(self, request):
        code = request.data["code"]
        user = request.user
        if not user.two_factor_auth:
            return self.error("2FA is already turned off")
        if valid_totp(user.tfa_token, code):
            user.two_factor_auth = False
            user.save()
            return self.success("Succeeded")
        else:
            return self.error("Invalid code")


class CheckTFARequiredAPI(APIView):

    @validate_serializer(UsernameOrEmailCheckSerializer)
    def post(self, request):
        """
        Check TFA is required
        """
        data = request.data
        result = False
        if data.get("username"):
            try:
                user = User.objects.get(username=data["username"])
                result = user.two_factor_auth
            except User.DoesNotExist:
                pass
        return self.success({"result": result})


LOGIN_MAX_FAILURES = 10


class UserLoginAPI(APIView):

    @validate_serializer(UserLoginSerializer)
    def post(self, request):
        """
        User login api
        """
        data = request.data
        failure_key = f"login_failures:{data['username'].lower()}"
        if failure_count(failure_key) >= LOGIN_MAX_FAILURES:
            return self.error("로그인 시도가 너무 많습니다. 10분 뒤에 다시 시도해 주세요.")
        user = auth.authenticate(username=data["username"], password=data["password"])
        # None is returned if username or password is wrong
        if user:
            if user.is_disabled:
                return self.error("Your account has been disabled")
            if not user.two_factor_auth:
                auth.login(request, user)
                return self.success("Succeeded")

            # `tfa_code` not in post data
            if user.two_factor_auth and "tfa_code" not in data:
                return self.error("tfa_required")

            if valid_totp(user.tfa_token, data["tfa_code"]):
                auth.login(request, user)
                return self.success("Succeeded")
            else:
                record_failure(failure_key)
                return self.error("Invalid two factor verification code")
        else:
            record_failure(failure_key)
            return self.error("Invalid username or password")


class UserLogoutAPI(APIView):

    def get(self, request):
        auth.logout(request)
        return self.success()


class UsernameOrEmailCheck(APIView):

    @validate_serializer(UsernameOrEmailCheckSerializer)
    def post(self, request):
        """
        check username or email is duplicate
        """
        data = request.data
        # True means already exist.
        result = {"username": False, "email": False}
        if data.get("username"):
            result["username"] = User.objects.filter(username=data["username"].lower()).exists()
        if data.get("email"):
            result["email"] = User.objects.filter(email=data["email"].lower()).exists()
        return self.success(result)


class ApplyUserEmailValidCheckAPI(APIView):

    def post(self, request):
        data = request.data
        if not data.get("email"):
            return HttpResponseBadRequest("no email in body")

        email = normalize_school_email(data["email"])
        if not email:
            return HttpResponseBadRequest("only pusan.ac.kr email is allowed")

        if User.objects.filter(email__iexact=email).exists():
            return HttpResponseBadRequest("email already exists")

        # 같은 주소로 메일을 연달아 보내지 못하게 막는다
        if not cache.add(email_code_cooldown_key(email), 1, timeout=EMAIL_CODE_RESEND_COOLDOWN_SEC):
            return HttpResponseBadRequest("please wait before requesting another code")

        code = rand_str(6)
        # key: email_code:<이메일>, value: 코드값(6자리), timeout=5분
        cache.set(email_code_key(email), code, timeout=60 * 5)
        cache.delete(email_code_attempts_key(email))

        email_html = render_to_string("email_valid_email.html", {'code': code})
        send_email_async.apply_async(
            kwargs={
                "from_name": SysOptions.website_name_shortcut,
                "to_email": email,
                "to_name": UNDEFINED_SMTP_USER,
                "subject": "[부산대학교 코드플레이스] 이메일 확인 인증번호입니다.",
                "content": email_html
            })
        return self.success('email validation code sent')


class UserEmailValidCheckAPI(APIView):

    def post(self, request):
        data = request.data

        if not data.get('email'):
            return HttpResponseBadRequest('no email in request data')
        if not data.get('code'):
            return HttpResponseBadRequest('no code in request data')

        email = normalize_school_email(data["email"])
        if not email:
            return HttpResponseBadRequest("only pusan.ac.kr email is allowed")
        code = data["code"]

        valid_code = cache.get(email_code_key(email))
        if not valid_code:
            return HttpResponseServerError("code expired or invalid email")

        if code == valid_code:
            cache.delete(email_code_key(email))
            # 가입 API가 인증을 거쳤는지 확인할 수 있게 남겨 둔다
            cache.set(email_verified_key(email), True, timeout=EMAIL_VERIFIED_TTL_SEC)
            print("code validation complete")
            return self.success('user email validation complete')
        else:
            # 6자리 코드를 대입해 남의 학교 메일로 가입하지 못하게 몇 번 틀리면 코드를 버린다
            attempts = (cache.get(email_code_attempts_key(email)) or 0) + 1
            cache.set(email_code_attempts_key(email), attempts, timeout=60 * 5)
            if attempts >= EMAIL_CODE_MAX_ATTEMPTS:
                cache.delete(email_code_key(email))
                cache.delete(email_code_attempts_key(email))
            return HttpResponseServerError("validation code mismatch")


class NicknameValidCheckAPI(APIView):

    def get(self, request):
        nickname = request.GET.get("nickname")
        if not nickname:
            return HttpResponseBadRequest('no nickname in request')
        if User.objects.filter(username=nickname.lower()).exists():
            return HttpResponseBadRequest('nickname already exists')
        return self.success("nickname validation complete")


class UserRegisterAPI(APIView):

    @validate_serializer(UserRegisterSerializer)
    def post(self, request):
        """
        User register api
        """
        if not SysOptions.allow_register:
            return self.error("Register function has been disabled by admin")

        data = request.data
        if data.get("privacy_agreed") is not True:
            return self.error("Privacy policy agreement is required")
        data["username"] = data["username"].lower()
        data["email"] = normalize_school_email(data["email"]) or ""

        # 화면을 거치지 않고 API를 직접 불러도 학교 메일 인증 없이는 가입할 수 없게 한다
        if not data["email"] or not cache.get(email_verified_key(data["email"])):
            return self.error("웹메일 인증이 완료되지 않았습니다. 인증을 다시 진행해 주세요.")

        # 중복 체크
        if User.objects.filter(username=data["username"]).exists():
            return self.error("nickname already exists")
        # 로그인은 대소문자를 구분하지 않으니 중복도 같은 기준으로 본다
        if User.objects.filter(email__iexact=data["email"]).exists():
            return self.error("email already exists")

        college = College.objects.get(id=data['collegeId'])
        department = Department.objects.get(id=data['departmentId'])

        with transaction.atomic():
            user = User.objects.create(username=data["username"], email=data["email"])
            user.set_password(data["password"])
            user.save()
            user_profile = UserProfile.objects.create(
                user=user,
                school=college.college_name,
                major=department.department_name,
                college=college,
                department=department,
                real_name=data["real_name"],
                student_id=data["student_id"])
            user_profile.save()
            user_score = UserScore.objects.create(user=user)
            user_score.save()
            user_solved = UserSolved.objects.create(user=user)
            user_solved.save()
        cache.delete(email_verified_key(data["email"]))
        return self.success("Succeeded")


class UserChangePasswordAPI(APIView):

    @validate_serializer(UserChangePasswordSerializer)
    @login_required
    def post(self, request):
        """
        User change password api
        """
        data = request.data
        username = request.user.email
        user = auth.authenticate(username=username, password=data["old_password"])
        if user:
            user.set_password(data["new_password"])
            user.save()
            return self.success("Succeeded")
        else:
            return self.error("Invalid old password")


class ApplyResetPasswordAPI(APIView):

    @validate_serializer(ApplyResetPasswordSerializer)
    def post(self, request):
        if request.user.is_authenticated:
            return self.error("You have already logged in, are you kidding me? ")
        data = request.data
        captcha = Captcha(request)
        if not captcha.check(data["captcha"]):
            return self.error("Invalid captcha")
        try:
            print("validate user existance")
            user = User.objects.get(email__iexact=data["email"])
        except User.DoesNotExist:
            return self.error("User does not exist")
        if user.reset_password_token_expire_time and 0 < int(
            (user.reset_password_token_expire_time - now()).total_seconds()) < 20 * 60:
            return self.error("You can only reset password once per 20 minutes")
        user.reset_password_token = rand_str()
        user.reset_password_token_expire_time = now() + timedelta(minutes=20)
        user.save()
        render_data = {
            "username": user.username,
            "website_name": SysOptions.website_name,
            "link": f"{SysOptions.website_base_url}/reset-password/{user.reset_password_token}"
        }
        email_html = render_to_string("reset_password_email.html", render_data)
        send_email_async.apply_async(
            kwargs={
                "from_name": SysOptions.website_name_shortcut,
                "to_email": user.email,
                "to_name": user.username,
                "subject": "CSEP 비밀번호 재설정 요청",
                "content": email_html
            })
        return self.success("Succeeded")


class ResetPasswordAPI(APIView):

    @validate_serializer(ResetPasswordSerializer)
    def post(self, request):
        data = request.data
        captcha = Captcha(request)
        if not captcha.check(data["captcha"]):
            return self.error("Invalid captcha")
        try:
            user = User.objects.get(reset_password_token=data["token"])
        except User.DoesNotExist:
            return self.error("Token does not exist")
        if user.reset_password_token_expire_time < now():
            return self.error("Token has expired")
        user.reset_password_token = None
        user.two_factor_auth = False
        user.set_password(data["password"])
        user.save()
        return self.success("Succeeded")


def session_id(session_key):
    # 세션 키를 그대로 내려주면 XSS 한 번으로 남의 로그인 쿠키를 가져갈 수 있어 해시만 보낸다
    return hashlib.sha256(session_key.encode()).hexdigest()[:16]


class SessionManagementAPI(APIView):

    @login_required
    def get(self, request):
        engine = import_module(settings.SESSION_ENGINE)
        session_store = engine.SessionStore
        current_session = request.session.session_key
        session_keys = request.user.session_keys

        result = []
        modified = False
        for key in session_keys[:]:
            session = request.session if key == current_session else session_store(key)
            # session does not exist or is expiry
            if not session._session:
                session_keys.remove(key)
                modified = True
                continue
            s = {}
            if current_session == key:
                s["current_session"] = True
            s["ip"] = session.get("ip", "")
            s["user_agent"] = session.get("user_agent", "")
            last_activity = session.get("last_activity")
            if isinstance(last_activity, (int, float)):
                last_activity = datetime.fromtimestamp(last_activity, tz=datetime_timezone.utc)
            s["last_activity"] = datetime2str(last_activity) if isinstance(last_activity, datetime) else None
            s["session_id"] = session_id(key)
            result.append(s)
        if modified:
            request.user.save()
        return self.success(result)

    @login_required
    def delete(self, request):
        sid = request.GET.get("session_id")
        if not sid:
            return self.error("Parameter Error")
        session_key = next((key for key in request.user.session_keys if session_id(key) == sid), None)
        if session_key is None:
            return self.error("Invalid session_id")
        request.session.delete(session_key)
        request.user.session_keys.remove(session_key)
        request.user.save()
        return self.success("Succeeded")


class ProfileProblemDisplayIDRefreshAPI(APIView):

    @login_required
    def get(self, request):
        profile = request.user.userprofile
        acm_problems = profile.acm_problems_status.get("problems", {})
        oi_problems = profile.oi_problems_status.get("problems", {})
        ids = list(acm_problems.keys()) + list(oi_problems.keys())
        if not ids:
            return self.success()
        display_ids = Problem.objects.filter(id__in=ids, visible=True).values_list("_id", flat=True)
        id_map = dict(zip(ids, display_ids))
        for k, v in acm_problems.items():
            v["_id"] = id_map[k]
        for k, v in oi_problems.items():
            v["_id"] = id_map[k]
        profile.save(update_fields=["acm_problems_status", "oi_problems_status"])
        return self.success()


class OpenAPIAppkeyAPI(APIView):

    @login_required
    def post(self, request):
        user = request.user
        if not user.open_api:
            return self.error("OpenAPI function is truned off for you")
        api_appkey = rand_str()
        user.open_api_appkey = api_appkey
        user.save()
        return self.success({"appkey": api_appkey})


class SSOAPI(CSRFExemptAPIView):

    @login_required
    def get(self, request):
        token = rand_str()
        request.user.auth_token = token
        request.user.save()
        return self.success({"token": token})

    @method_decorator(csrf_exempt)
    @validate_serializer(SSOSerializer)
    def post(self, request):
        try:
            user = User.objects.get(auth_token=request.data["token"])
        except User.DoesNotExist:
            return self.error("User does not exist")
        return self.success({
            "username": user.username,
            "avatar": user.userprofile.avatar,
            "admin_type": user.admin_type
        })


class CalculateUserScoreBasisAPI(APIView):
    """API endpoint to reset all users' score baselines.

    This endpoint is intended to be used by the scheduler only.
    Only requests authenticated with a valid scheduler token will be processed.
    """

    @scheduler_only
    def post(self, request):
        """Handle POST requests to reset user score baselines.

        This method updates all users' `yesterday_score` to their total scores
        and resets their `fluctuation` to 0.

        Returns:
            JsonResponse: A success message if the operation was successful,
                          or an error message if an exception occurred.
        """
        try:
            UserScore.objects.update(yesterday_score=F('total_score'), fluctuation=0)
            return self.success("User scores have been reset successfully")
        except DatabaseError as e:
            return self.error(f"Database error: {str(e)}")
        except Exception as e:
            return self.error(f"An error occurred while calculating user scores: {str(e)}")


class CalculateUserScoreFluctuationAPI(APIView):
    """API endpoint to calculate user score fluctuations.

    This endpoint is intended to be used by the scheduler only.
    Only requests authenticated with a valid scheduler token will be processed.
    """

    @scheduler_only
    def post(self, request):
        """Handle POST requests to calculate user score fluctuations.

        This method calculates the fluctuation of each user's score by subtracting
        their `yesterday_score` from their `total_score`, and updates the `fluctuation`
        field in the `UserScore` model.

        Returns:
            JsonResponse: A success message if the operation was successful,
                          or an error message if an exception occurred.
        """
        try:
            UserScore.objects.update(fluctuation=F('total_score') - F('yesterday_score'))
            return self.success("User score fluctuations have been calculated successfully")
        except DatabaseError as e:
            return self.error(f"Database error: {str(e)}")
        except Exception as e:
            return self.error(f"An error occurred while calculating user score fluctuations: {str(e)}")
