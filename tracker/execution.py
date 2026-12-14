from .models import Step, StepResult, TestRun
from .status import test_result


def set_steps(case, rows):
    """Call inside the transaction that creates or revises the case."""
    case.steps.all().delete()
    Step.objects.bulk_create([
        Step(case=case, position=index, action=row["action"], expected=row["expected"])
        for index, row in enumerate(rows, start=1)
    ])


def record_run(case, steps, answers, tester, submission_id):
    """Store the result and a snapshot so later case edits cannot rewrite history."""
    run = TestRun.objects.create(
        case=case, revision=case.revision, case_title=case.title, tester=tester,
        result=test_result([result for result, _ in answers]), submission_id=submission_id,
    )
    StepResult.objects.bulk_create([
        StepResult(run=run, position=step.position, action=step.action, expected=step.expected,
                   result=result, note=note)
        for step, (result, note) in zip(steps, answers, strict=True)
    ])
    return run
