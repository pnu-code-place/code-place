import re
from datetime import timedelta

from django import forms
from django.utils import timezone

from options.options import SysOptions
from utils.api import UsernameSerializer, serializers
from utils.constants import Difficulty
from utils.serializers import LanguageNameMultiChoiceField, SPJLanguageNameChoiceField, LanguageNameChoiceField

from .models import (Problem, ProblemRuleType, ProblemTag, ProblemIOMode, ProblemDifficulty, ProblemAIHintLog,
                     ProblemSet)
from .utils import parse_problem_template

# 등록 후 신규 문제(NEW 태그)로 표시할 기간 (일 단위)
NEW_PROBLEM_DAYS = 7


class AIHintLogSerializer(serializers.ModelSerializer):

    class Meta:
        model = ProblemAIHintLog
        fields = ["id", "mode", "student_question", "hint_content", "created_at"]


class TestCaseUploadForm(forms.Form):
    spj = forms.CharField(max_length=12)
    file = forms.FileField()


class CreateSampleSerializer(serializers.Serializer):
    input = serializers.CharField(trim_whitespace=False)
    output = serializers.CharField(trim_whitespace=False)


class CreateTestCaseScoreSerializer(serializers.Serializer):
    input_name = serializers.CharField(max_length=32)
    output_name = serializers.CharField(max_length=32)
    score = serializers.IntegerField(min_value=0)


class CreateProblemCodeTemplateSerializer(serializers.Serializer):
    pass


class ProblemIOModeSerializer(serializers.Serializer):
    io_mode = serializers.ChoiceField(choices=ProblemIOMode.choices())
    input = serializers.CharField()
    output = serializers.CharField()

    def validate(self, attrs):
        if attrs["input"] == attrs["output"]:
            raise serializers.ValidationError("Invalid io mode")
        for item in (attrs["input"], attrs["output"]):
            if not re.match("^[a-zA-Z0-9.]+$", item):
                raise serializers.ValidationError("Invalid io file name format")
        return attrs


class CreateOrEditProblemSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=1024)
    description = serializers.CharField()
    input_description = serializers.CharField()
    output_description = serializers.CharField()
    samples = serializers.ListField(child=CreateSampleSerializer(), allow_empty=False)
    test_case_id = serializers.CharField(max_length=32)
    test_case_score = serializers.ListField(child=CreateTestCaseScoreSerializer(), allow_empty=True)
    time_limit = serializers.IntegerField(min_value=1, max_value=1000 * 60)
    memory_limit = serializers.IntegerField(min_value=1, max_value=1024)
    languages = LanguageNameMultiChoiceField()
    template = serializers.DictField(child=serializers.CharField(min_length=1))
    rule_type = serializers.ChoiceField(choices=[ProblemRuleType.ACM, ProblemRuleType.OI])
    io_mode = ProblemIOModeSerializer()
    spj = serializers.BooleanField()
    spj_language = SPJLanguageNameChoiceField(allow_blank=True, allow_null=True)
    spj_code = serializers.CharField(allow_blank=True, allow_null=True)
    spj_compile_ok = serializers.BooleanField(default=False)
    visible = serializers.BooleanField()
    difficulty = serializers.ChoiceField(choices=Difficulty.choices())
    tags = serializers.ListField(child=serializers.CharField(max_length=32), allow_empty=False)
    hint = serializers.CharField(allow_blank=True, allow_null=True)
    source = serializers.CharField(max_length=256, allow_blank=True, allow_null=True)
    share_submission = serializers.BooleanField()
    field = serializers.IntegerField(min_value=0, max_value=5)


class CreateProblemSerializer(CreateOrEditProblemSerializer):
    pass


class EditProblemSerializer(CreateOrEditProblemSerializer):
    id = serializers.IntegerField()


class CreateContestProblemSerializer(CreateOrEditProblemSerializer):
    contest_id = serializers.IntegerField()


class EditContestProblemSerializer(CreateOrEditProblemSerializer):
    id = serializers.IntegerField()
    contest_id = serializers.IntegerField()


class TagSerializer(serializers.ModelSerializer):

    class Meta:
        model = ProblemTag
        fields = "__all__"


class CompileSPJSerializer(serializers.Serializer):
    spj_language = SPJLanguageNameChoiceField()
    spj_code = serializers.CharField()


class BaseProblemSerializer(serializers.ModelSerializer):
    tags = serializers.SlugRelatedField(many=True, slug_field="name", read_only=True)
    created_by = UsernameSerializer()

    def get_public_template(self, obj):
        ret = {}
        for lang, code in obj.template.items():
            ret[lang] = parse_problem_template(code)["template"]
        return ret


class ProblemAdminSerializer(BaseProblemSerializer):

    class Meta:
        model = Problem
        fields = "__all__"


class ProblemSerializer(BaseProblemSerializer):
    template = serializers.SerializerMethodField("get_public_template")
    mine_submission_state = serializers.SerializerMethodField(default=None)
    is_new = serializers.SerializerMethodField()

    class Meta:
        model = Problem
        exclude = ("test_case_score", "test_case_id", "visible", "spj_code", "spj_version",
                   "spj_compile_ok", "origin_problem", "contest_order")

    def get_is_new(self, obj):
        # 생성 후 NEW_PROBLEM_DAYS(7일) 이내인 경우 신규 문제(True)로 판별
        if not obj.create_time:
            return False
        return (timezone.now() - obj.create_time) <= timedelta(days=NEW_PROBLEM_DAYS)

    def get_mine_submission_state(self, obj):
        if not self.context:
            return None
        if obj.id in self.context["accepted"]:
            return "Accepted"
        if obj.id in self.context["partially_accepted"]:
            return "Partially_Accepted"
        if obj.id in self.context["failed"]:
            return "Failed"

class ProblemPublicListSerializer(ProblemSerializer):
    # 비로그인 사용자용 목록 응답. 문제 본문(설명, 예제, 힌트 등)은 보내지 않는다.
    class Meta:
        model = Problem
        fields = ("id", "_id", "title", "difficulty", "field", "tags", "rule_type",
                  "accepted_number", "submission_number", "create_time", "is_new")

class ProblemSafeSerializer(BaseProblemSerializer):
    template = serializers.SerializerMethodField("get_public_template")
    mine_submission_state = serializers.SerializerMethodField(default=None)

    class Meta:
        model = Problem
        exclude = ("test_case_score", "test_case_id", "visible", "spj_code", "spj_version",
                   "spj_compile_ok", "difficulty", "submission_number", "accepted_number", "statistic_info",
                   "origin_problem", "contest_order")

    def get_mine_submission_state(self, obj):
        if not self.context:
            return None
        if obj.id in self.context["accepted"]:
            return "Accepted"
        if obj.id in self.context["partially_accepted"]:
            return "Partially_Accepted"
        if obj.id in self.context["failed"]:
            return "Failed"


class ContestProblemMakePublicSerializer(serializers.Serializer):
    id = serializers.IntegerField()


class ContestProblemOrderSerializer(serializers.Serializer):
    contest_id = serializers.IntegerField()
    problem_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)


class ProblemVisibilitySerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)
    visible = serializers.BooleanField()


class ExportProblemSerializer(serializers.ModelSerializer):
    display_id = serializers.SerializerMethodField()
    description = serializers.SerializerMethodField()
    input_description = serializers.SerializerMethodField()
    output_description = serializers.SerializerMethodField()
    test_case_score = serializers.SerializerMethodField()
    hint = serializers.SerializerMethodField()
    spj = serializers.SerializerMethodField()
    template = serializers.SerializerMethodField()
    source = serializers.SerializerMethodField()
    field = serializers.SerializerMethodField()
    difficulty = serializers.SerializerMethodField()
    tags = serializers.SlugRelatedField(many=True, slug_field="name", read_only=True)

    def get_display_id(self, obj):
        return obj._id

    def get_field(self, obj):
        return obj.field

    def get_difficulty(self, obj):
        return obj.difficulty

    def _html_format_value(self, value):
        return {"format": "html", "value": value}

    def get_description(self, obj):
        return self._html_format_value(obj.description)

    def get_input_description(self, obj):
        return self._html_format_value(obj.input_description)

    def get_output_description(self, obj):
        return self._html_format_value(obj.output_description)

    def get_hint(self, obj):
        return self._html_format_value(obj.hint)

    def get_test_case_score(self, obj):
        return [{
            "score": item["score"] if obj.rule_type == ProblemRuleType.OI else 100,
            "input_name": item["input_name"],
            "output_name": item["output_name"]
        } for item in obj.test_case_score]

    def get_spj(self, obj):
        return {"code": obj.spj_code, "language": obj.spj_language} if obj.spj else None

    def get_template(self, obj):
        ret = {}
        for k, v in obj.template.items():
            ret[k] = parse_problem_template(v)
        return ret

    def get_source(self, obj):
        return obj.source or f"{SysOptions.website_name} {SysOptions.website_base_url}"

    class Meta:
        model = Problem
        fields = ("display_id", "title", "description", "tags", "input_description", "output_description",
                  "test_case_score", "hint", "time_limit", "memory_limit", "samples", "template", "spj", "rule_type",
                  "source", "field", "difficulty", "template")


class AddContestProblemSerializer(serializers.Serializer):
    contest_id = serializers.IntegerField()
    problem_id = serializers.IntegerField()


class ExportProblemRequestSerialzier(serializers.Serializer):
    problem_id = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)


class UploadProblemForm(forms.Form):
    file = forms.FileField()


class FormatValueSerializer(serializers.Serializer):
    format = serializers.ChoiceField(choices=["html", "markdown"])
    value = serializers.CharField(allow_blank=True)


class TestCaseScoreSerializer(serializers.Serializer):
    score = serializers.IntegerField(min_value=1)
    input_name = serializers.CharField(max_length=32)
    output_name = serializers.CharField(max_length=32)


class TemplateSerializer(serializers.Serializer):
    prepend = serializers.CharField(allow_blank=True)
    template = serializers.CharField(allow_blank=True)
    append = serializers.CharField(allow_blank=True)


class SPJSerializer(serializers.Serializer):
    code = serializers.CharField()
    language = SPJLanguageNameChoiceField()


class AnswerSerializer(serializers.Serializer):
    code = serializers.CharField()
    language = LanguageNameChoiceField()


class ImportProblemSerializer(serializers.Serializer):
    display_id = serializers.CharField(max_length=128, required=False, allow_blank=True, allow_null=True)
    title = serializers.CharField(max_length=128)
    description = FormatValueSerializer()
    input_description = FormatValueSerializer()
    output_description = FormatValueSerializer()
    hint = FormatValueSerializer()
    test_case_score = serializers.ListField(child=TestCaseScoreSerializer(), allow_null=True)
    time_limit = serializers.IntegerField(min_value=1, max_value=60000)
    memory_limit = serializers.IntegerField(min_value=1, max_value=1024)
    samples = serializers.ListField(child=CreateSampleSerializer())
    template = serializers.DictField(child=TemplateSerializer())
    spj = SPJSerializer(allow_null=True)
    rule_type = serializers.ChoiceField(choices=ProblemRuleType.choices())
    source = serializers.CharField(max_length=200, allow_blank=True, allow_null=True)
    field = serializers.IntegerField(min_value=0, max_value=5)
    difficulty = serializers.ChoiceField(choices=Difficulty.choices())
    answers = serializers.ListField(child=AnswerSerializer())
    tags = serializers.ListField(child=serializers.CharField())


class FPSProblemSerializer(serializers.Serializer):

    class UnitSerializer(serializers.Serializer):
        unit = serializers.ChoiceField(choices=["MB", "s", "ms"])
        value = serializers.IntegerField(min_value=1, max_value=60000)

    title = serializers.CharField(max_length=128)
    description = serializers.CharField()
    input = serializers.CharField()
    output = serializers.CharField()
    hint = serializers.CharField(allow_blank=True, allow_null=True)
    time_limit = UnitSerializer()
    memory_limit = UnitSerializer()
    samples = serializers.ListField(child=CreateSampleSerializer())
    source = serializers.CharField(max_length=200, allow_blank=True, allow_null=True)
    spj = SPJSerializer(allow_null=True)
    template = serializers.ListField(child=serializers.DictField(), allow_empty=True, allow_null=True)
    append = serializers.ListField(child=serializers.DictField(), allow_empty=True, allow_null=True)
    prepend = serializers.ListField(child=serializers.DictField(), allow_empty=True, allow_null=True)


class RecommendBonusProblemSerializer(serializers.ModelSerializer):
    tags = serializers.SerializerMethodField()

    class Meta:
        model = Problem
        fields = ['_id', 'title', 'difficulty', 'field', 'tags']

    def get_tags(self, obj):
        return [tag.name for tag in obj.tags.all()]


class MostDifficultProblemSerializer(serializers.ModelSerializer):
    _id = serializers.IntegerField()
    tags = serializers.SerializerMethodField()
    title = serializers.CharField(max_length=128)
    field = serializers.IntegerField()
    difficulty = serializers.CharField(max_length=128)
    submission_number = serializers.IntegerField()
    accepted_number = serializers.IntegerField()

    class Meta:
        model = Problem
        fields = ['tags', '_id', 'title', 'field', 'difficulty', 'submission_number', 'accepted_number']

    def get_tags(self, obj):
        return [tag.name for tag in obj.tags.all()]


class ProblemSetSerializer(serializers.ModelSerializer):

    class Meta:
        model = ProblemSet
        fields = ("id", "title", "description")


class ProblemSetAdminSerializer(serializers.ModelSerializer):
    created_by = UsernameSerializer()
    problem_ids = serializers.SerializerMethodField()
    inactive_problem_ids = serializers.SerializerMethodField()

    class Meta:
        model = ProblemSet
        fields = ("id", "title", "description", "visible", "problem_ids", "inactive_problem_ids", "created_by",
                  "create_time", "last_update_time")

    def get_problem_ids(self, obj):
        return list(obj.items.order_by("item_order").values_list("problem___id", flat=True))

    def get_inactive_problem_ids(self, obj):
        return list(obj.items.filter(is_active=False).order_by("item_order").values_list("problem___id", flat=True))


class CreateProblemSetSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=128)
    description = serializers.CharField(max_length=1000, allow_blank=True, default="")
    visible = serializers.BooleanField(default=True)
    problem_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=500)
    inactive_problem_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=500,
                                                 default=list)


class EditProblemSetSerializer(CreateProblemSetSerializer):
    id = serializers.IntegerField()


class ProblemSetVisibleSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    visible = serializers.BooleanField()
