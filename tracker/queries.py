from django.db.models import Prefetch, Q

from .models import Project, Requirement, TestCase


def can_manage_project(project, user):
    if project.owner_id is None:
        return project.public
    return user.is_authenticated and user.pk == project.owner_id


def visible_projects(user):
    allowed = Q(public=True)
    if user.is_authenticated:
        allowed |= Q(owner=user)
    return Project.objects.filter(allowed)


def requirements_with_results(project):
    return (
        Requirement.objects.filter(epic__project=project)
        .select_related("epic")
        .prefetch_related(Prefetch("cases", queryset=TestCase.objects.with_result().order_by("pk")))
        .order_by("pk")
    )
