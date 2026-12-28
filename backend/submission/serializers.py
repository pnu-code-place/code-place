from .models import Submission
from utils.api import serializers
from utils.serializers import LanguageNameChoiceField


class CreateSubmissionSerializer(serializers.Serializer):
    problem_id = serializers.IntegerField()
    language = LanguageNameChoiceField()
    code = serializers.CharField(max_length=1024 * 1024)
    contest_id = serializers.IntegerField(required=False)
    captcha = serializers.CharField(required=False)


class SampleRunSerializer(serializers.Serializer):
    problem_id = serializers.IntegerField(min_value=1)
    language = LanguageNameChoiceField()
    code = serializers.CharField(max_length=1024 * 1024, trim_whitespace=False)
    contest_id = serializers.IntegerField(required=False, min_value=1)

    def validate_code(self, value):
        if not value.strip():
            raise serializers.ValidationError("실행할 코드를 입력해주세요.")
        return value


class ShareSubmissionSerializer(serializers.Serializer):
    id = serializers.CharField()
    shared = serializers.BooleanField()


class SubmissionModelSerializer(serializers.ModelSerializer):

    class Meta:
        model = Submission
        fields = "__all__"


# 不显示submission info的serializer, 用于ACM rule_type
class SubmissionSafeModelSerializer(serializers.ModelSerializer):
    problem = serializers.SlugRelatedField(read_only=True, slug_field="_id")

    class Meta:
        model = Submission
        exclude = ("info", "contest", "ip")


class SubmissionListSerializer(serializers.ModelSerializer):
    problem = serializers.SlugRelatedField(read_only=True, slug_field="_id")
    problem_id = serializers.SerializerMethodField()
    show_link = serializers.SerializerMethodField()
    user_avatar = serializers.SerializerMethodField()

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)

    class Meta:
        model = Submission
        exclude = ("info", "contest", "code", "ip")

    def to_representation(self, obj):
        data = super().to_representation(obj)
        # 컴파일 에러에는 코드 일부가 들어 있어 볼 권한이 없는 제출이면 뺀다
        if not data["show_link"] and isinstance(data.get("statistic_info"), dict):
            data["statistic_info"] = {k: v for k, v in data["statistic_info"].items() if k != "err_info"}
        return data

    def get_show_link(self, obj):
        # 没传user或为匿名user
        if self.user is None or not self.user.is_authenticated:
            return False
        return obj.check_user_permission(self.user)

    def get_user_avatar(self, obj):
        return obj.user_avatar

    def get_problem_id(self, obj):
        return obj.problem._id
