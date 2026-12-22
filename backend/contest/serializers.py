from account.models import User
from submission.models import Submission
from utils.api import UsernameSerializer, serializers
from utils.constants import AIHintMode, CONTEST_CHAT_LIMIT_MAX

from .models import Contest, ContestAnnouncement, ContestRuleType
from .models import ACMContestRank, OIContestRank


class ContestUserSubmissionSummarySerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    username = serializers.CharField(allow_blank=True)
    email = serializers.EmailField(allow_blank=True, required=False)
    avatar = serializers.CharField(allow_blank=True)
    school = serializers.CharField(allow_blank=True)
    major = serializers.CharField(allow_blank=True)
    submission_count = serializers.IntegerField()
    last_submission_ip = serializers.CharField(allow_blank=True)


class CreateConetestSeriaizer(serializers.Serializer):
    title = serializers.CharField(max_length=128)
    description = serializers.CharField()
    start_time = serializers.DateTimeField()
    end_time = serializers.DateTimeField()
    rule_type = serializers.ChoiceField(choices=[ContestRuleType.ACM, ContestRuleType.OI])
    password = serializers.CharField(allow_blank=True, max_length=32)
    visible = serializers.BooleanField()
    real_time_rank = serializers.BooleanField()
    allow_paste = serializers.BooleanField()
    allowed_ip_ranges = serializers.ListField(child=serializers.CharField(max_length=32), allow_empty=True)
    ai_assistant_enabled = serializers.BooleanField(default=False)
    ai_assistant_mode = serializers.ChoiceField(choices=AIHintMode.choices(), required=False)
    ai_assistant_chat_limit = serializers.IntegerField(min_value=1, max_value=CONTEST_CHAT_LIMIT_MAX, required=False)
    sample_run_enabled = serializers.BooleanField(default=False)


class EditConetestSeriaizer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField(max_length=128)
    description = serializers.CharField()
    start_time = serializers.DateTimeField()
    end_time = serializers.DateTimeField()
    password = serializers.CharField(allow_blank=True, allow_null=True, max_length=32)
    visible = serializers.BooleanField()
    real_time_rank = serializers.BooleanField()
    allow_paste = serializers.BooleanField()
    allowed_ip_ranges = serializers.ListField(child=serializers.CharField(max_length=32))
    ai_assistant_enabled = serializers.BooleanField(required=False)
    ai_assistant_mode = serializers.ChoiceField(choices=AIHintMode.choices(), required=False)
    ai_assistant_chat_limit = serializers.IntegerField(min_value=1, max_value=CONTEST_CHAT_LIMIT_MAX, required=False)
    sample_run_enabled = serializers.BooleanField(required=False)


class ContestAdminSerializer(serializers.ModelSerializer):
    created_by = UsernameSerializer()
    status = serializers.CharField()
    contest_type = serializers.CharField()
    # OI 대회는 저장된 값과 상관없이 꺼진 값으로 내려감
    ai_assistant_enabled = serializers.BooleanField(source="ai_assistant_available")

    class Meta:
        model = Contest
        fields = "__all__"


class ContestSerializer(ContestAdminSerializer):

    class Meta:
        model = Contest
        exclude = ("password", "visible", "allowed_ip_ranges")


class ContestAnnouncementSerializer(serializers.ModelSerializer):
    created_by = UsernameSerializer()

    class Meta:
        model = ContestAnnouncement
        fields = "__all__"


class CreateContestAnnouncementSerializer(serializers.Serializer):
    contest_id = serializers.IntegerField()
    title = serializers.CharField(max_length=128)
    content = serializers.CharField()
    visible = serializers.BooleanField()


class EditContestAnnouncementSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField(max_length=128, required=False)
    content = serializers.CharField(required=False, allow_blank=True)
    visible = serializers.BooleanField(required=False)


class ContestPasswordVerifySerializer(serializers.Serializer):
    contest_id = serializers.IntegerField()
    password = serializers.CharField(max_length=30, required=True)


class ContestRankUserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    avatar = serializers.CharField(source="userprofile.avatar")


class ContestRankAdminUserSerializer(ContestRankUserSerializer):
    real_name = serializers.CharField(source="userprofile.real_name", allow_null=True)
    email = serializers.EmailField(allow_null=True)
    school = serializers.CharField(source="userprofile.school", allow_null=True)
    major = serializers.CharField(source="userprofile.major", allow_null=True)
    student_id = serializers.CharField(source="userprofile.student_id", allow_null=True)


def serialize_contest_rank_user(user, is_contest_admin):
    serializer = ContestRankAdminUserSerializer if is_contest_admin else ContestRankUserSerializer
    return serializer(user).data


class ACMContestRankSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()

    class Meta:
        model = ACMContestRank
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        self.is_contest_admin = kwargs.pop("is_contest_admin", False)
        super().__init__(*args, **kwargs)

    def get_user(self, obj):
        return serialize_contest_rank_user(obj.user, self.is_contest_admin)


class OIContestRankSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()

    class Meta:
        model = OIContestRank
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        self.is_contest_admin = kwargs.pop("is_contest_admin", False)
        super().__init__(*args, **kwargs)

    def get_user(self, obj):
        return serialize_contest_rank_user(obj.user, self.is_contest_admin)


class ACMContesHelperSerializer(serializers.Serializer):
    contest_id = serializers.IntegerField()
    problem_id = serializers.CharField()
    rank_id = serializers.IntegerField()
    checked = serializers.BooleanField()
