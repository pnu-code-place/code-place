from django.db import transaction
from django.db.models import Prefetch

from account.decorators import super_admin_required
from utils.api import APIView, validate_serializer

from ..models import Problem, ProblemSet, ProblemSetItem
from ..serializers import (CreateProblemSetSerializer, EditProblemSetSerializer, ProblemPublicListSerializer,
                           ProblemSetAdminSerializer, ProblemSetSerializer, ProblemSetVisibleSerializer)
from .oj import ProblemAPI


def _visible_items():
    return ProblemSetItem.objects.filter(is_active=True, problem__visible=True, problem__contest_id__isnull=True).order_by("item_order")


class ProblemSetAPI(APIView):

    def get(self, request):
        problem_sets = ProblemSet.objects.filter(visible=True)
        set_id = request.GET.get("id")
        if set_id:
            return self._detail(request, problem_sets, set_id)

        problem_sets = problem_sets.prefetch_related(
            Prefetch("items", queryset=_visible_items().select_related("problem"), to_attr="visible_items"))
        solved_ids = self._solved_problem_ids(request.user)
        data = []
        for problem_set in problem_sets:
            item = ProblemSetSerializer(problem_set).data
            item["problem_count"] = len(problem_set.visible_items)
            item["solved_count"] = sum(1 for i in problem_set.visible_items if str(i.problem_id) in solved_ids[
                i.problem.rule_type])
            data.append(item)
        return self.success(data)

    def _detail(self, request, problem_sets, set_id):
        if not set_id.isdecimal():
            return self.error("Problem set does not exist")
        problem_set = problem_sets.filter(id=set_id).first()
        if not problem_set:
            return self.error("Problem set does not exist")

        items = _visible_items().filter(problem_set=problem_set).select_related("problem").prefetch_related(
            "problem__tags")
        problems = ProblemPublicListSerializer([item.problem for item in items], many=True).data
        ProblemAPI._add_problem_status(request, {"results": problems})

        data = ProblemSetSerializer(problem_set).data
        data["problems"] = problems
        return self.success(data)

    @staticmethod
    def _solved_problem_ids(user):
        solved = {"ACM": set(), "OI": set()}
        if user.is_authenticated:
            profile = user.userprofile
            for rule_type, status in (("ACM", profile.acm_problems_status), ("OI", profile.oi_problems_status)):
                solved[rule_type] = {
                    problem_id for problem_id, info in status.get("problems", {}).items() if info.get("status") == 0
                }
        return solved


class ProblemSetAdminAPI(APIView):

    @super_admin_required
    def get(self, request):
        set_id = request.GET.get("id")
        if set_id:
            problem_set = self._find(set_id)
            if not problem_set:
                return self.error("Problem set does not exist")
            return self.success(ProblemSetAdminSerializer(problem_set).data)
        return self.success(ProblemSetAdminSerializer(ProblemSet.objects.all(), many=True).data)

    @validate_serializer(CreateProblemSetSerializer)
    @super_admin_required
    def post(self, request):
        data = request.data
        inactive_ids = set(data.pop("inactive_problem_ids"))
        problems, error = self._find_problems(data.pop("problem_ids"))
        if error:
            return self.error(error)
        with transaction.atomic():
            problem_set = ProblemSet.objects.create(created_by=request.user, **data)
            self._set_problems(problem_set, problems, inactive_ids)
        return self.success(ProblemSetAdminSerializer(problem_set).data)

    @validate_serializer(EditProblemSetSerializer)
    @super_admin_required
    def put(self, request):
        data = request.data
        problem_set = self._find(data.pop("id"))
        if not problem_set:
            return self.error("Problem set does not exist")
        inactive_ids = set(data.pop("inactive_problem_ids"))
        problems, error = self._find_problems(data.pop("problem_ids"))
        if error:
            return self.error(error)
        with transaction.atomic():
            for key, value in data.items():
                setattr(problem_set, key, value)
            problem_set.save()
            self._set_problems(problem_set, problems, inactive_ids)
        return self.success(ProblemSetAdminSerializer(problem_set).data)

    @super_admin_required
    def delete(self, request):
        problem_set = self._find(request.GET.get("id"))
        if not problem_set:
            return self.error("Problem set does not exist")
        problem_set.delete()
        return self.success()

    @staticmethod
    def _find(set_id):
        if not str(set_id).isdecimal():
            return None
        return ProblemSet.objects.filter(id=set_id).first()

    @staticmethod
    def _find_problems(display_ids):
        if len(display_ids) != len(set(display_ids)):
            return None, "Duplicate problem ids"
        found = {p._id: p for p in Problem.objects.filter(_id__in=display_ids, contest_id__isnull=True)}
        missing = [display_id for display_id in display_ids if display_id not in found]
        if missing:
            return None, f"Problem does not exist: {', '.join(map(str, missing))}"
        return [found[display_id] for display_id in display_ids], None

    @staticmethod
    def _set_problems(problem_set, problems, inactive_ids):
        problem_set.items.all().delete()
        ProblemSetItem.objects.bulk_create(
            ProblemSetItem(problem_set=problem_set, problem=problem, item_order=order,
                           is_active=problem._id not in inactive_ids)
            for order, problem in enumerate(problems))


class ProblemSetVisibleAdminAPI(APIView):
    """문제집의 공개 여부만 변경"""

    @validate_serializer(ProblemSetVisibleSerializer)
    @super_admin_required
    def put(self, request):
        problem_set = ProblemSetAdminAPI._find(request.data["id"])
        if not problem_set:
            return self.error("Problem set does not exist")
        problem_set.visible = request.data["visible"]
        problem_set.save(update_fields=["visible", "last_update_time"])
        return self.success(ProblemSetAdminSerializer(problem_set).data)
