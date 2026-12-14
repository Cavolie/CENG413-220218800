"""Read-only project lists shared by the board and the history views."""
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache

from .models import Requirement, TestCase, TestRun
from .status import FAILED, NOT_RUN, PASSED
from .views import page, project_for


def project_runs(project):
    return (TestRun.objects.filter(case__requirement__epic__project=project)
            .select_related("case__requirement").order_by("-pk"))


def filtered_list(request, project_id, *, history):
    project = project_for(request, project_id)
    search = request.GET.get("q", "").strip()
    statuses = [PASSED, FAILED] if history else [PASSED, FAILED, NOT_RUN]
    chosen = request.GET.get("status", "")
    selected = chosen if chosen in statuses else ""
    requirements = Requirement.objects.filter(epic__project=project).order_by("pk")
    req_id = request.GET.get("req", "")
    if req_id:
        if not (req_id.isascii() and req_id.isdigit() and len(req_id) <= 18):
            req_id = ""
        else:
            req_id = str(get_object_or_404(requirements, pk=req_id).pk)

    if history:
        items = project_runs(project).prefetch_related("results")
        if req_id:
            items = items.filter(case__requirement_id=req_id)
        if search:
            items = items.filter(Q(case_title__icontains=search) | Q(tester__icontains=search)
                                 | Q(case__requirement__title__icontains=search))
        if selected:
            items = items.filter(result=selected)
    else:
        items = (TestCase.objects.filter(requirement__epic__project=project)
                 .select_related("requirement").with_result()
                 .annotate(step_count=Count("steps")).order_by("-pk"))
        if req_id:
            items = items.filter(requirement_id=req_id)
        if search:
            items = items.filter(Q(title__icontains=search) | Q(requirement__title__icontains=search))
        if selected == NOT_RUN:
            items = items.filter(latest_result__isnull=True)
        elif selected:
            items = items.filter(latest_result=selected)

    results = Paginator(items, 15).get_page(request.GET.get("page"))
    template = "_results.html" if request.GET.get("fragment") == "1" else "results.html"
    return page(request, template, project, history=history, tab="history" if history else "cases",
                items=results, requirements=requirements, statuses=statuses, status_filter=selected,
                search=search, req_filter=req_id, filtering=bool(search or selected or req_id))


@never_cache
def run_history(request, project_id):
    return filtered_list(request, project_id, history=True)


@never_cache
def cases(request, project_id):
    return filtered_list(request, project_id, history=False)
