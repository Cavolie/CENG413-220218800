from django.urls import path, re_path
from django.views.generic import RedirectView

from tracker import reports, views
from tracker.deletions import record_delete

urlpatterns = [
    path("", views.projects, name="projects"),
    re_path(r"^accounts/(?:sign-in|sign-out|register)/$", RedirectView.as_view(pattern_name="projects")),
    path("projects/new/", views.project_form, name="project_new"),
    path("projects/<int:project_id>/", views.board, name="board"),
    path("projects/<int:project_id>/edit/", views.project_form, name="project_edit"),
    path("projects/<int:project_id>/archive/", views.archive, name="archive"),
    path("projects/<int:project_id>/delete/", views.project_delete, name="project_delete"),
    path("projects/<int:project_id>/board-fragment/", views.board_fragment, name="board_fragment"),
    path("projects/<int:project_id>/cases/", reports.cases, name="cases"),
    path("projects/<int:project_id>/history/", reports.run_history, name="run_history"),
    path("projects/<int:project_id>/requirements/", views.backlog, name="backlog"),
    path("projects/<int:project_id>/epics/new/", views.epic_form, name="epic_new"),
    path("projects/<int:project_id>/epics/<int:epic_id>/edit/", views.epic_form, name="epic_edit"),
    path("projects/<int:project_id>/epics/<int:pk>/delete/", record_delete, {"kind": "epic"}, name="epic_delete"),
    path("projects/<int:project_id>/requirements/new/", views.requirement_form, name="requirement_new"),
    path("projects/<int:project_id>/requirements/<int:req_id>/", views.requirement_detail, name="requirement"),
    path("projects/<int:project_id>/requirements/<int:req_id>/edit/", views.requirement_form, name="requirement_edit"),
    path("projects/<int:project_id>/requirements/<int:pk>/delete/", record_delete,
         {"kind": "requirement"}, name="requirement_delete"),
    path("projects/<int:project_id>/sprints/", views.sprints, name="sprints"),
    path("projects/<int:project_id>/sprints/new/", views.sprint_form, name="sprint_new"),
    path("projects/<int:project_id>/sprints/<int:sprint_id>/edit/", views.sprint_form, name="sprint_edit"),
    path("projects/<int:project_id>/sprints/<int:pk>/delete/", record_delete,
         {"kind": "sprint"}, name="sprint_delete"),
    path("projects/<int:project_id>/requirements/<int:req_id>/cases/new/", views.case_form, name="case_new"),
    path("projects/<int:project_id>/cases/<int:case_id>/", views.case_detail, name="case"),
    path("projects/<int:project_id>/cases/<int:case_id>/edit/", views.case_form, name="case_edit"),
    path("projects/<int:project_id>/cases/<int:case_id>/copy/", views.copy_case, name="case_copy"),
    path("projects/<int:project_id>/cases/<int:case_id>/run/", views.run_case, name="run_case"),
    path("projects/<int:project_id>/cases/<int:pk>/delete/", record_delete, {"kind": "case"}, name="case_delete"),
    path("projects/<int:project_id>/runs/<int:pk>/delete/", record_delete, {"kind": "run"}, name="run_delete"),
]
