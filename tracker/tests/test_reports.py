from uuid import uuid4

from django.test import TestCase
from django.urls import reverse

from tracker.execution import record_run
from tracker.models import Project
from tracker.status import FAILED, NOT_RUN, PASSED


def add_case(project, requirement, title):
    epic = project.epics.create(title="Checkout")
    req = epic.requirements.create(title=requirement, acceptance="Expected amount appears")
    case = req.cases.create(title=title)
    case.steps.create(position=1, action="Open the cart", expected="200 TL")
    return case


def record(case, result, tester="Aylin"):
    return record_run(case, case.steps.all(), [(result, "100 TL" if result == FAILED else "200 TL")],
                      tester, uuid4())


class ProjectReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.project = Project.objects.create(name="Orders", public=True)
        cls.cart = add_case(cls.project, "Order total", "Two items")
        cls.delivery = add_case(cls.project, "Shipping", "Free shipping")
        cls.failed = record(cls.cart, FAILED)
        cls.passed = record(cls.cart, PASSED, "Deniz")
        cls.history = reverse("run_history", args=[cls.project.pk])
        cls.cases = reverse("cases", args=[cls.project.pk])

    def test_filters_are_project_scoped_and_history_keeps_both_attempts(self):
        other = Project.objects.create(name="Other", public=True)
        foreign = add_case(other, "Other requirement", "Separate test")
        record(foreign, FAILED)
        self.assertEqual(list(self.client.get(self.history).context["items"]), [self.passed, self.failed])
        for url in (self.cases, self.history):
            self.assertNotContains(self.client.get(url), "Separate test")
            self.assertEqual(self.client.get(url, {"req": foreign.requirement_id}).status_code, 404)
        other.public = False
        other.save()
        for route in ("cases", "run_history"):
            self.assertEqual(self.client.get(reverse(route, args=[other.pk])).status_code, 404)

    def test_history_fragment_filters_and_keeps_the_original_step(self):
        args = {"req": self.cart.requirement_id, "status": FAILED, "fragment": "1"}
        for query in ("AYLIN", "total", "items"):
            page = self.client.get(self.history, {**args, "q": query})
            self.assertNotContains(page, "<html")
            self.assertIn("no-store", page["Cache-Control"])
            self.assertContains(page, "Observed · 100 TL")
            self.assertEqual(list(page.context["items"]), [self.failed])
        self.assertContains(self.client.get(self.history, {**args, "q": "Deniz"}), "No matching runs")

    def test_cases_use_only_latest_result_of_current_revision(self):
        def matching(status):
            return list(self.client.get(self.cases, {"status": status}).context["items"])

        self.assertEqual(matching(PASSED), [self.cart])
        self.assertEqual(matching(NOT_RUN), [self.delivery])
        self.assertEqual(matching(FAILED), [])
        self.cart.revision += 1
        self.cart.title = "Updated case"
        self.cart.save()
        self.assertEqual(matching(PASSED), [])
        self.assertEqual(matching(NOT_RUN), [self.delivery, self.cart])
        self.assertContains(self.client.get(self.history), "Two items", count=2)

    def test_sprint_metrics_and_latest_three_exclude_unlinked_requirements(self):
        sprint = self.project.sprints.create(name="Sprint 1")
        sprint.requirements.add(self.cart.requirement)
        third = record(self.cart, FAILED)
        fourth = record(self.cart, PASSED)
        record(self.delivery, FAILED)
        page = self.client.get(reverse("board_fragment", args=[self.project.pk]))
        self.assertEqual(list(page.context["recent_runs"]), [fourth, third, self.passed])
        self.assertEqual([page.context[k] for k in ("tests", "passed", "percent")], [1, 1, 100])
        self.assertContains(page, f"#run-{fourth.pk}")

    def test_archived_reports_are_read_only(self):
        self.project.archived = True
        self.project.save()
        history = self.client.get(self.history)
        self.assertContains(history, "Two items")
        self.assertNotContains(history, "Delete run")
        cases = self.client.get(self.cases)
        self.assertNotContains(cases, "Run test")
        self.assertNotContains(cases, "New test case")

    def test_history_page_links_keep_filters_and_drop_the_fragment_flag(self):
        for _ in range(15):
            record(self.cart, FAILED)
        params = {"q": "Aylin", "status": FAILED, "fragment": "1"}
        first = self.client.get(self.history, params)
        self.assertEqual(len(first.context["items"]), 15)
        self.assertContains(first, "?q=Aylin&amp;status=Failed&amp;page=2")
        second = self.client.get(self.history, {**params, "page": 2})
        self.assertEqual(list(second.context["items"]), [self.failed])

    def test_removing_a_run_returns_to_filtered_history(self):
        path = reverse("run_delete", args=[self.project.pk, self.failed.pk],
                       query={"origin": "history", "status": FAILED})
        preview = self.client.get(path)
        self.assertEqual(preview.context["cancel"], self.history + f"?status=Failed#run-{self.failed.pk}")
        response = self.client.post(path, {"confirm": "delete", "preview": preview.context["preview"]})
        self.assertRedirects(response, self.history + "?status=Failed")
        self.assertEqual(list(self.cart.runs.all()), [self.passed])
