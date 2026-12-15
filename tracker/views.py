from uuid import UUID, uuid4

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .execution import record_run, set_steps
from .forms import CaseForm, EpicForm, ProjectForm, RequirementForm, SprintForm, StepForms
from .models import Epic, Requirement, Sprint, TestCase, TestRun
from .queries import can_manage_project, requirements_with_results, visible_projects
from .status import FAILED, PASSED, VERIFIED, WAITING


def project_for(request, project_id, *, editing=False, allow_archived=False):
    projects = visible_projects(request.user)
    if editing and request.method == "POST":
        # Mutations of one project serialize with archiving and with case revisions.
        projects = projects.select_for_update()
    project = get_object_or_404(projects, pk=project_id)
    if editing and (not can_manage_project(project, request.user) or (project.archived and not allow_archived)):
        raise PermissionDenied
    return project


def page(request, template, project=None, *, status=200, **context):
    can_manage = project is not None and can_manage_project(project, request.user)
    if project and not template.startswith("_"):
        recent = visible_projects(request.user).filter(archived=False).exclude(pk=project.pk)
        context["recent_projects"] = recent.only("name").order_by("-created_at")[:8]
    return render(request, "tracker/" + template, {
        "project": project, "can_manage": can_manage, "editable": can_manage and not project.archived,
        **context,
    }, status=status)


def form_page(request, title, form, cancel, project=None, **context):
    return page(request, "form.html", project, title=title, form=form, cancel=cancel, **context)


def projects(request):
    archived = request.GET.get("view") == "archived"
    visible = visible_projects(request.user)
    items = (visible.filter(archived=archived).select_related("owner")
             .annotate(req_count=Count("epics__requirements", distinct=True),
                       case_count=Count("epics__requirements__cases", distinct=True),
                       sprint_count=Count("sprints", distinct=True))
             .order_by("-created_at"))
    rows = [(item, can_manage_project(item, request.user)) for item in items]
    return page(request, "projects.html", rows=rows, archived=archived, tab="projects",
                active_count=visible.filter(archived=False).count() if archived else len(rows),
                archive_count=len(rows) if archived else visible.filter(archived=True).count())


@require_http_methods(["GET", "POST"])
def project_form(request, project_id=None):
    project = project_for(request, project_id, editing=True) if project_id else None
    form = ProjectForm(request.POST or None, instance=project)
    if request.method == "POST" and form.is_valid():
        saved = form.save(commit=False)
        if project is None:
            saved.public = True
        saved.save()
        return redirect("board", saved.pk)
    cancel = reverse("board", args=[project.pk]) if project else reverse("projects")
    return form_page(request, "Edit project" if project else "New project", form, cancel, project)


@require_POST
def archive(request, project_id):
    project = project_for(request, project_id, editing=True, allow_archived=True)
    action = request.POST.get("action")
    if action not in ("archive", "restore"):
        return HttpResponseBadRequest("Choose archive or restore.")
    project.archived = action == "archive"
    project.save(update_fields=["archived"])
    if request.POST.get("origin") == "projects":
        destination = "Archived" if project.archived else "Active"
        messages.success(request, f'Project "{project.name}" moved to {destination}.')
        return redirect(reverse("projects") + ("?view=archived" if project.archived else ""))
    return redirect("board", project.pk)


@require_http_methods(["GET", "POST"])
def project_delete(request, project_id):
    project = project_for(request, project_id, editing=True, allow_archived=True)
    list_url = reverse("projects") + ("?view=archived" if project.archived else "")
    if request.method == "POST":
        if request.POST.get("confirm") != "delete":
            return HttpResponseBadRequest("Confirm the deletion first.")
        project.delete()
        messages.success(request, f'Project "{project.name}" deleted.')
        return redirect(list_url)
    origin = request.GET.get("origin")
    cancel = list_url
    if origin == "board":
        cancel = reverse("board", args=[project.pk])
    elif origin == "edit" and not project.archived:
        cancel = reverse("project_edit", args=[project.pk])
    return page(
        request, "project_delete.html", project, cancel=cancel,
        requirements=Requirement.objects.filter(epic__project=project).count(),
        cases=TestCase.objects.filter(requirement__epic__project=project).count(),
        runs=TestRun.objects.filter(case__requirement__epic__project=project).count(),
    )


def board_data(project, selected):
    choices = list(project.sprints.order_by("-pk"))
    if selected:
        sprint = next((s for s in choices if str(s.pk) == selected), None)
        if sprint is None:
            raise Http404
    else:
        sprint = next((s for s in choices if s.state == Sprint.State.ACTIVE), choices[0] if choices else None)
    groups = {FAILED: [], WAITING: [], VERIFIED: []}
    tests = 0
    passed = 0
    recent_runs = []
    if sprint:
        for req in requirements_with_results(project).filter(sprints=sprint):
            groups[req.status].append(req)
            tests += len(req.cases.all())
            passed += req.passed_count
        recent_runs = (TestRun.objects.filter(case__requirement__epic__project=project,
                                             case__requirement__sprints=sprint)
                       .select_related("case").order_by("-pk")[:3])
    total = sum(len(rows) for rows in groups.values())
    verified = len(groups[VERIFIED])
    # Add half a percentage point before integer division so 12.5% rounds to 13%.
    percent = (200 * verified + total) // (2 * total) if total else 0
    return {
        "sprint": sprint, "sprint_choices": choices, "groups": groups,
        "tests": tests, "passed": passed, "recent_runs": recent_runs,
        "total": total, "verified": verified, "percent": percent,
    }


def board(request, project_id):
    project = project_for(request, project_id)
    return page(request, "board.html", project, tab="board", **board_data(project, request.GET.get("sprint")))


@never_cache
def board_fragment(request, project_id):
    project = project_for(request, project_id)
    return page(request, "_board_cards.html", project, **board_data(project, request.GET.get("sprint")))


@never_cache
def backlog(request, project_id):
    project = project_for(request, project_id)
    reqs = requirements_with_results(project)
    search = request.GET.get("q", "").strip()
    epic = request.GET.get("epic", "")
    status = request.GET.get("status", "")
    if search:
        reqs = reqs.filter(title__icontains=search)
    if epic:
        reqs = reqs.filter(epic_id=epic) if epic.isascii() and epic.isdigit() and len(epic) <= 18 else reqs.none()
    rows = [(req, req.status) for req in reqs]
    if status:
        rows = [(req, value) for req, value in rows if value == status]
    if request.GET.get("fragment") == "1":
        return page(request, "_backlog_rows.html", project, rows=rows)
    return page(request, "backlog.html", project, tab="backlog", rows=rows,
                search=search, epic_filter=epic, status_filter=status,
                statuses=[WAITING, FAILED, VERIFIED], epics=project.epics.order_by("pk"))


@require_http_methods(["GET", "POST"])
def epic_form(request, project_id, epic_id=None):
    project = project_for(request, project_id, editing=True)
    epic = get_object_or_404(Epic, pk=epic_id, project=project) if epic_id else Epic(project=project)
    form = EpicForm(request.POST or None, instance=epic)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("backlog", project.pk)
    return form_page(request, "Edit epic" if epic_id else "New epic", form,
                     reverse("backlog", args=[project.pk]), project, tab="backlog", delete_kind="epic")


@require_http_methods(["GET", "POST"])
def requirement_form(request, project_id, req_id=None):
    project = project_for(request, project_id, editing=True)
    req = get_object_or_404(Requirement, pk=req_id, epic__project=project) if req_id else None
    if not project.epics.exists():
        messages.info(request, "Create an epic first. Each requirement belongs to an epic.")
        return redirect("epic_new", project.pk)
    form = RequirementForm(project, request.POST or None, instance=req, initial={"epic": request.GET["epic"]} if "epic" in request.GET and not req else {})
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        return redirect("requirement", project.pk, saved.pk)
    cancel = reverse("requirement", args=[project.pk, req.pk]) if req else reverse("backlog", args=[project.pk])
    return form_page(request, "Edit requirement" if req else "New requirement", form, cancel, project,
                     tab="backlog", delete_kind="requirement")


@never_cache
def requirement_detail(request, project_id, req_id):
    project = project_for(request, project_id)
    req = get_object_or_404(requirements_with_results(project), pk=req_id)
    template = "_requirement_panel.html" if request.GET.get("fragment") == "1" else "requirement.html"
    return page(request, template, project, tab="backlog", req=req)


def sprints(request, project_id):
    project = project_for(request, project_id)
    items = project.sprints.annotate(size=Count("requirements")).order_by("-pk")
    return page(request, "sprints.html", project, tab="sprints", items=items)


@require_http_methods(["GET", "POST"])
def sprint_form(request, project_id, sprint_id=None):
    project = project_for(request, project_id, editing=True)
    sprint = get_object_or_404(Sprint, pk=sprint_id, project=project) if sprint_id else Sprint(project=project)
    form = SprintForm(project, request.POST or None, instance=sprint)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        return redirect(reverse("board", args=[project.pk]) + f"?sprint={saved.pk}")
    return form_page(request, "Manage sprint" if sprint_id else "New sprint", form,
                     reverse("sprints", args=[project.pk]), project, tab="sprints", delete_kind="sprint")


def case_for(project, case_id):
    return get_object_or_404(TestCase.objects.select_related("requirement__epic").with_result(),
                             pk=case_id, requirement__epic__project=project)


@require_http_methods(["GET", "POST"])
def case_form(request, project_id, req_id=None, case_id=None):
    project = project_for(request, project_id, editing=True)
    if case_id:
        case = case_for(project, case_id)
        req = case.requirement
    else:
        req = get_object_or_404(Requirement, pk=req_id, epic__project=project)
        case = TestCase(requirement=req)
    original = list(case.steps.values("action", "expected")) if case_id else []
    data = request.POST if request.method == "POST" else None
    form = CaseForm(data, instance=case)
    steps = StepForms(data, initial=original, prefix="steps")
    stale = case_id and request.method == "POST" and request.POST.get("revision") != str(case.revision)
    if stale:
        form.add_error(None, "This test case changed while you were editing. Reopen it before saving.")
    if form.is_valid() and steps.is_valid() and not stale:
        rows = steps.cleaned_data
        if not case_id or form.has_changed() or rows != original:
            if case_id:
                case.revision += 1
            form.save()
            set_steps(case, rows)
            messages.success(request, "Test case saved.", extra_tags="board-updated")
        return redirect("case", project.pk, case.pk)
    return page(request, "case_form.html", project, tab="cases", form=form, steps=steps, req=req, case=case,
                status=409 if stale else 200, stale=stale, existing=bool(case_id))


def case_detail(request, project_id, case_id):
    project = project_for(request, project_id)
    case = case_for(project, case_id)
    req = get_object_or_404(requirements_with_results(project), pk=case.requirement_id)
    runs = case.runs.prefetch_related("results").all()
    return page(request, "case.html", project, tab="cases", case=case, req=req, runs=runs)


@require_POST
def copy_case(request, project_id, case_id):
    project = project_for(request, project_id, editing=True)
    source = case_for(project, case_id)
    copy = TestCase.objects.create(requirement=source.requirement, title=source.title[:133] + " (copy)",
                                   preconditions=source.preconditions)
    set_steps(copy, source.steps.values("action", "expected"))
    messages.success(request, "Test case copied with its ordered steps.", extra_tags="board-updated")
    return redirect("case", project.pk, copy.pk)


@require_http_methods(["GET", "POST"])
def run_case(request, project_id, case_id):
    project = project_for(request, project_id, editing=True)
    case = case_for(project, case_id)
    steps = list(case.steps.all())
    answers = [(request.POST.get(f"result-{step.pk}", ""), request.POST.get(f"note-{step.pk}", "").strip())
               for step in steps]
    tester = request.POST.get("tester", "").strip()
    error = ""
    code = 200
    submission = uuid4()
    if request.method == "POST":
        try:
            submission = UUID(request.POST.get("submission", ""))
        except ValueError:
            return HttpResponseBadRequest("Reopen the run form and try again.")
        previous = TestRun.objects.filter(submission_id=submission).first()
        if previous and previous.case_id == case.pk:
            return redirect("case", project.pk, case.pk)
        if previous:
            return HttpResponseBadRequest("Invalid run identifier.")
        if request.POST.get("revision") != str(case.revision):
            error, code = "This case was edited. Reopen the run form to test the current steps.", 409
        elif not steps or any(value not in (PASSED, FAILED) for value, _ in answers):
            error = "Choose Passed or Failed for every step before recording the run."
        elif len(tester) > 150:
            error = "Keep the tester name to 150 characters or fewer."
        elif any(len(note) > 500 for _, note in answers):
            error = "Keep each observation to 500 characters or fewer."
        else:
            record_run(case, steps, answers, tester or "Manual run", submission)
            messages.success(request, "Run recorded.", extra_tags="board-updated")
            return redirect(reverse("case", args=[project.pk, case.pk]) + "#history")
    return page(request, "run.html", project, tab="cases", case=case, rows=zip(steps, answers),
                error=error,
                status=code, stale=code == 409, submission=submission, tester=tester)
