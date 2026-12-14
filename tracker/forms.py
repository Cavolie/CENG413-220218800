from django import forms

from .models import Epic, Project, Requirement, Sprint, TestCase


class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ["name", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class EpicForm(forms.ModelForm):
    class Meta:
        model = Epic
        fields = ["title", "priority", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}


class RequirementForm(forms.ModelForm):
    class Meta:
        model = Requirement
        fields = ["epic", "title", "priority", "description", "acceptance"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 2}),
            "acceptance": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, project, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["epic"].queryset = project.epics.order_by("title")


class SprintForm(forms.ModelForm):
    class Meta:
        model = Sprint
        fields = ["name", "state", "start_date", "end_date", "requirements"]
        widgets = {
            "start_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "end_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "requirements": forms.CheckboxSelectMultiple(),
        }

    def __init__(self, project, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["requirements"].queryset = Requirement.objects.filter(epic__project=project).order_by("pk")
        self.fields["requirements"].label_from_instance = lambda req: f"REQ-{req.pk:03d} · {req.title}"

    def clean(self):
        data = super().clean()
        start, end = data.get("start_date"), data.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "The end date must be on or after the start date.")
        return data


class CaseForm(forms.ModelForm):
    class Meta:
        model = TestCase
        fields = ["title", "preconditions"]
        widgets = {"preconditions": forms.Textarea(attrs={"rows": 2})}


class StepForm(forms.Form):
    action = forms.CharField(max_length=500, label="Action")
    expected = forms.CharField(max_length=500, label="Expected result")


class StepFormSet(forms.BaseFormSet):
    def get_form_kwargs(self, index):
        # The editor only submits rows that the user chose to keep.
        return {**super().get_form_kwargs(index), "empty_permitted": False}


StepForms = forms.formset_factory(
    StepForm, formset=StepFormSet, extra=0, min_num=1, validate_min=True,
    max_num=40, validate_max=True, absolute_max=50,
)
