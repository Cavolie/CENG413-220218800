"""Load the Order Management sprint once, only into an empty workspace."""
from datetime import date, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.db import migrations


def load_orders(apps, schema_editor):
    db = schema_editor.connection.alias
    projects = apps.get_model("tracker", "Project").objects.using(db)
    if projects.exists():
        return

    project = projects.create(
        name="Order Management", public=True,
        description="Track cart calculations, checkout and order confirmation.",
    )
    cart = project.epics.db_manager(db).create(
        title="Shopping Cart", priority="High",
        description="Calculate totals as items are added, updated or removed.",
    )
    checkout = project.epics.db_manager(db).create(
        title="Checkout", priority="Medium",
        description="Review delivery options and confirm a purchase.",
    )
    sprint = project.sprints.db_manager(db).create(
        name="Sprint 1", state="Active",
        start_date=date(2026, 12, 8), end_date=date(2026, 12, 15),
    )

    def add_case(epic, title, acceptance, priority, case_title, steps, preconditions=""):
        req = epic.requirements.db_manager(db).create(
            title=title, acceptance=acceptance, priority=priority,
        )
        sprint.requirements.add(req)
        case = req.cases.db_manager(db).create(title=case_title, preconditions=preconditions)
        for position, (action, expected) in enumerate(steps, start=1):
            case.steps.db_manager(db).create(position=position, action=action, expected=expected)
        return case

    total = add_case(
        cart, "Calculate the cart total", "Two items at 100 TL each must total 200 TL.",
        "High", "Two items at 100 TL",
        [
            ("Add one item.", "The total is 100 TL."),
            ("Set quantity to 2.", "Quantity shows 2."),
            ("Check the total.", "The total is 200 TL."),
        ],
        preconditions="The cart is empty. Each item costs 100 TL.",
    )
    add_case(
        checkout, "Save the delivery address", "The saved address is visible at checkout.",
        "Medium", "Save a valid address",
        [
            ("Enter a street and city.", "Both fields show the new values."),
            ("Save the address.", "The address appears at checkout."),
        ],
    )
    discount = add_case(
        checkout, "Apply a discount code", "A 10% discount reduces a 200 TL order to 180 TL.",
        "High", "Apply a 10% discount",
        [
            ("Enter a valid discount code.", "The code is accepted."),
            ("Check the total.", "The total is 180 TL."),
        ],
    )

    def add_run(case, tester, minute, result, note):
        runs = apps.get_model("tracker", "TestRun").objects.using(db)
        run = runs.create(
            case=case, revision=case.revision, case_title=case.title,
            tester=tester, result=result, submission_id=uuid4(),
        )
        # Preserve the original observation time instead of the installation time.
        recorded = datetime(2026, 12, 14, 14, minute, tzinfo=ZoneInfo("Europe/Istanbul"))
        runs.filter(pk=run.pk).update(recorded_at=recorded)
        steps = list(case.steps.using(db).order_by("position"))
        for step in steps:
            last = step == steps[-1]
            run.results.db_manager(db).create(
                position=step.position, action=step.action, expected=step.expected,
                result=result if last else "Passed", note=note if last else "",
            )

    add_run(total, "Tester 1", 45, "Failed", "Expected 200 TL, displayed 100 TL.")
    add_run(discount, "Tester 2", 46, "Failed", "The total stayed at 200 TL after applying the discount.")
    add_run(total, "Tester 1", 46, "Passed", "Displayed 200 TL.")


class Migration(migrations.Migration):
    dependencies = [("tracker", "0002_project_fields")]
    operations = [migrations.RunPython(load_orders, migrations.RunPython.noop)]
