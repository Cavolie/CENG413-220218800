from django.conf import settings
from django.db import models
from django.db.models import OuterRef, Subquery

from .status import NOT_RUN, PASSED, requirement_status


class Priority(models.TextChoices):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


class Project(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    description = models.TextField(max_length=1200, blank=True)
    public = models.BooleanField(default=False)
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Epic(models.Model):
    project = models.ForeignKey(Project, related_name="epics", on_delete=models.CASCADE)
    title = models.CharField(max_length=100)
    priority = models.CharField(max_length=8, choices=Priority, default=Priority.MEDIUM)
    description = models.CharField(max_length=600, blank=True)

    def __str__(self):
        return self.title


class Requirement(models.Model):
    epic = models.ForeignKey(Epic, related_name="requirements", on_delete=models.CASCADE)
    title = models.CharField(max_length=140)
    description = models.TextField(max_length=2500, blank=True)
    acceptance = models.TextField("Acceptance criteria", max_length=2500)
    priority = models.CharField(max_length=8, choices=Priority, default=Priority.MEDIUM)

    @property
    def status(self):
        return requirement_status([case.current_result for case in self.cases.all()])

    @property
    def passed_count(self):
        return sum(case.current_result == PASSED for case in self.cases.all())

    def __str__(self):
        return self.title


class Sprint(models.Model):
    class State(models.TextChoices):
        PLANNED = "Planned"
        ACTIVE = "Active"
        COMPLETED = "Completed"

    project = models.ForeignKey(Project, related_name="sprints", on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    state = models.CharField(max_length=10, choices=State, default=State.PLANNED)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    requirements = models.ManyToManyField(Requirement, related_name="sprints", blank=True)

    def __str__(self):
        return self.name


class CaseQuerySet(models.QuerySet):
    def with_result(self):
        current = TestRun.objects.filter(case_id=OuterRef("pk"), revision=OuterRef("revision"))
        return self.annotate(latest_result=Subquery(current.order_by("-pk").values("result")[:1]))


class TestCase(models.Model):
    requirement = models.ForeignKey(Requirement, related_name="cases", on_delete=models.CASCADE)
    title = models.CharField(max_length=140)
    preconditions = models.TextField(max_length=1500, blank=True)
    revision = models.PositiveIntegerField(default=1)

    objects = CaseQuerySet.as_manager()

    @property
    def current_result(self):
        if hasattr(self, "latest_result"):
            return self.latest_result or NOT_RUN
        return self.runs.filter(revision=self.revision).order_by("-pk").values_list("result", flat=True).first() or NOT_RUN

    def __str__(self):
        return self.title


class Step(models.Model):
    case = models.ForeignKey(TestCase, related_name="steps", on_delete=models.CASCADE)
    position = models.PositiveIntegerField()
    action = models.CharField(max_length=500)
    expected = models.CharField(max_length=500)

    class Meta:
        ordering = ["position"]
        constraints = [models.UniqueConstraint(fields=["case", "position"], name="step_position_per_case")]


class TestRun(models.Model):
    case = models.ForeignKey(TestCase, related_name="runs", on_delete=models.CASCADE)
    revision = models.PositiveIntegerField()
    case_title = models.CharField(max_length=140)
    tester = models.CharField(max_length=150)
    result = models.CharField(max_length=12)
    recorded_at = models.DateTimeField(auto_now_add=True)
    # A repeated submission of the same run form must not add a second run.
    submission_id = models.UUIDField(unique=True)

    class Meta:
        ordering = ["-pk"]


class StepResult(models.Model):
    run = models.ForeignKey(TestRun, related_name="results", on_delete=models.CASCADE)
    position = models.PositiveIntegerField()
    action = models.CharField(max_length=500)
    expected = models.CharField(max_length=500)
    result = models.CharField(max_length=12)
    note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["position"]
