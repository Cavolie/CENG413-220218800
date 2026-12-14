from django.contrib import messages
from django.core.signing import Signer
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .models import Requirement, TestCase, TestRun
from .views import page, project_for


def removal_details(project, kind, pk):
    if kind == "sprint":
        sprint = get_object_or_404(project.sprints, pk=pk)
        counts = {"Requirements to unlink": sprint.requirements.count()}
        note = "Only this sprint is deleted. All requirements, tests and results stay in the project."
        return sprint, sprint.name, counts, note

    if kind == "epic":
        epic = get_object_or_404(project.epics, pk=pk)
        counts = {
            "Requirements to delete": epic.requirements.count(),
            "Test cases to delete": TestCase.objects.filter(requirement__epic=epic).count(),
            "Test runs to delete": TestRun.objects.filter(case__requirement__epic=epic).count(),
        }
        note = "This removes the epic, its requirements and their entire test history. Sprints stay in the project."
        return epic, epic.title, counts, note

    if kind == "requirement":
        req = get_object_or_404(Requirement, pk=pk, epic__project=project)
        counts = {
            "Test cases to delete": req.cases.count(),
            "Test runs to delete": TestRun.objects.filter(case__requirement=req).count(),
            "Sprints to unlink": req.sprints.count(),
        }
        note = "This removes the requirement and all its tests and results. The epic and sprints are kept."
        return req, req.title, counts, note

    if kind == "case":
        case = get_object_or_404(TestCase, pk=pk, requirement__epic__project=project)
        counts = {"Steps to delete": case.steps.count(), "Test runs to delete": case.runs.count()}
        note = "This removes the test case and its history. The requirement stays and its status is recalculated."
        return case, case.title, counts, note

    if kind == "run":
        run = get_object_or_404(TestRun, pk=pk, case__requirement__epic__project=project)
        counts = {"Step results to delete": run.results.count()}
        note = ("The case and other runs stay. The latest remaining run of the current revision determines "
                "the result. Without one, the case returns to Not run.")
        return run, f"{run.case_title} · {run.result}", counts, note

    raise Http404


def return_paths(request, project, kind, item):
    origin = request.GET.get("origin")
    if kind == "run":
        if origin == "history":
            filters = {k: request.GET[k] for k in ("q", "req", "status", "page") if request.GET.get(k)}
            listing = reverse("run_history", args=[project.pk], query=filters)
            return listing + f"#run-{item.pk}", listing
        history = reverse("case", args=[project.pk, item.case_id]) + "#history"
        return history, history
    if kind == "case":
        after = reverse("requirement", args=[project.pk, item.requirement_id])
    elif kind == "sprint":
        after = reverse("sprints", args=[project.pk])
        if origin == "board":
            board = reverse("board", args=[project.pk])
            return f"{board}?sprint={item.pk}", board
    else:
        filters = {k: request.GET[k] for k in ("q", "epic", "status") if request.GET.get(k)}
        before = reverse("backlog", args=[project.pk], query=filters)
        if kind == "epic" and filters.get("epic") == str(item.pk):
            filters.pop("epic")
        after = reverse("backlog", args=[project.pk], query=filters)
        if origin == "list":
            return before, after
    if origin == "edit":
        return reverse(kind + "_edit", args=[project.pk, item.pk]), after
    if origin == "detail" and kind in ("case", "requirement"):
        return reverse(kind, args=[project.pk, item.pk]), after
    return after, after


@never_cache
@require_http_methods(["GET", "POST"])
def record_delete(request, project_id, pk, kind):
    project = project_for(request, project_id, editing=True)
    item, name, counts, note = removal_details(project, kind, pk)
    cancel, after = return_paths(request, project, kind, item)
    label = {"case": "test case", "run": "test run"}.get(kind, kind)
    # Ask again if another user changed the name or linked record counts.
    preview = Signer(salt="tracker.delete").signature(str((project.pk, kind, pk, name, counts)))
    if request.method == "POST":
        if request.POST.get("confirm") != "delete" or not request.POST.get("preview"):
            return HttpResponseBadRequest("Review and confirm the deletion first.")
        if request.POST["preview"] == preview:
            item.delete()
            messages.success(request, f'{label.capitalize()} #{pk} “{name}” deleted.', extra_tags="board-updated")
            return redirect(after)
    return page(request, "record_delete.html", project, label=label, item=item, name=name, counts=counts,
                note=note, cancel=cancel, preview=preview, changed=request.method == "POST")
