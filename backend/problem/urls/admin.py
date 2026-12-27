from django.urls import re_path

from ..views.admin import (ContestProblemAPI, ProblemAPI, TestCaseAPI, MakeContestProblemPublicAPIView, CompileSPJAPI,
                           AddContestProblemAPI, ExportProblemAPI, ImportProblemAPI, FPSProblemImport,
                           ImportContestProblemAPI, ProblemVisibilityAPI, ContestProblemOrderAPI,
                           BOJProblemHideAPI, ProblemNextDisplayIdAPI)
from ..views.ai_hint_stats import AIHintStatsAPI
from ..views.problem_set import ProblemSetAdminAPI, ProblemSetVisibleAdminAPI

urlpatterns = [
    re_path(r"^ai_hint_stats/?$", AIHintStatsAPI.as_view(), name="ai_hint_stats_api"),
    re_path(r"^problem_set/?$", ProblemSetAdminAPI.as_view(), name="problem_set_admin_api"),
    re_path(r"^problem_set/visible/?$", ProblemSetVisibleAdminAPI.as_view(), name="problem_set_visible_admin_api"),
    re_path(r"^test_case/?$", TestCaseAPI.as_view(), name="test_case_api"),
    re_path(r"^compile_spj/?$", CompileSPJAPI.as_view(), name="compile_spj"),
    re_path(r"^problem/?$", ProblemAPI.as_view(), name="problem_admin_api"),
    re_path(r"^problem/next_display_id/?$", ProblemNextDisplayIdAPI.as_view(), name="problem_next_display_id_api"),
    re_path(r"^problem/visibility/?$", ProblemVisibilityAPI.as_view(), name="problem_visibility_admin_api"),
    re_path(r"^problem/boj/hide/?$", BOJProblemHideAPI.as_view(), name="boj_problem_hide_admin_api"),
    re_path(r"^contest/problem/?$", ContestProblemAPI.as_view(), name="contest_problem_admin_api"),
    re_path(r"^contest/problem/order/?$", ContestProblemOrderAPI.as_view(), name="contest_problem_order_admin_api"),
    re_path(r"^contest_problem/make_public/?$", MakeContestProblemPublicAPIView.as_view(), name="make_public_api"),
    re_path(r"^contest/add_problem_from_public/?$",
        AddContestProblemAPI.as_view(),
        name="add_contest_problem_from_public_api"),
    re_path(r"^contest/import_problem/?$", ImportContestProblemAPI.as_view(), name="import_contest_problem_api"),
    re_path(r"^export_problem/?$", ExportProblemAPI.as_view(), name="export_problem_api"),
    re_path(r"^import_problem/?$", ImportProblemAPI.as_view(), name="import_problem_api"),
    re_path(r"^import_fps/?$", FPSProblemImport.as_view(), name="fps_problem_api"),
]
