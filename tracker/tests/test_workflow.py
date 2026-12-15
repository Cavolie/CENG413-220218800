from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import Client, TestCase as DjangoTestCase
from django.urls import reverse

from tracker.execution import record_run
from tracker.models import Epic, Project, Requirement, Sprint, Step, StepResult, TestCase, TestRun
from tracker.queries import requirements_with_results
from tracker.status import FAILED, NOT_RUN, PASSED, VERIFIED, WAITING


def step_form(actions, **fields):
    data = {"steps-TOTAL_FORMS": str(len(actions)), "steps-INITIAL_FORMS": "0", **fields}
    for index, (action, expected) in enumerate(actions):
        data[f"steps-{index}-action"] = action
        data[f"steps-{index}-expected"] = expected
    return data


class WorkflowTests(DjangoTestCase):
    @classmethod
    def setUpTestData(cls):
        # These workflows build their own isolated project and check global record counts.
        Project.objects.filter(name="Order Management").delete()
        cls.project = Project.objects.create(name="Order Management", public=True)
        epic = cls.project.epics.create(title="Orders", priority="High")
        cls.req = epic.requirements.create(title="Calculate the order total",
                                           acceptance="Two items at ₺100 must cost ₺200.")
        cls.case = cls.req.cases.create(title="Two items at ₺100 each")
        cls.case.steps.create(position=1, action="Add one item", expected="One item appears")
        cls.case.steps.create(position=2, action="Set the quantity to 2", expected="Two items appear")
        cls.case.steps.create(position=3, action="Check the total", expected="The total is ₺200")
        cls.sprint = cls.project.sprints.create(name="Sprint 1", state=Sprint.State.ACTIVE)
        cls.sprint.requirements.add(cls.req)

    def url(self, route, *ids):
        return reverse(route, args=[self.project.pk, *ids])

    def payload(self, results):
        data = {"submission": str(uuid4()), "revision": self.case.revision}
        for step, result in zip(self.case.steps.all(), results):
            data[f"result-{step.pk}"] = result
            data[f"note-{step.pk}"] = "Saw ₺100" if result == FAILED else ""
        return data

    def status(self):
        return requirements_with_results(self.project).get(pk=self.req.pk).status

    def test_fail_then_pass_updates_board_and_preserves_history(self):
        endpoint = self.url("run_case", self.case.pk)
        self.assertEqual(self.status(), WAITING)
        self.assertEqual(self.client.post(endpoint, self.payload([PASSED, PASSED, FAILED])).status_code, 302)
        self.assertEqual(self.status(), FAILED)
        board = self.client.get(self.url("board_fragment"), {"sprint": self.sprint.pk})
        self.assertEqual([r.pk for r in board.context["groups"][FAILED]], [self.req.pk])
        self.client.post(endpoint, self.payload([PASSED] * 3))
        self.assertEqual(self.status(), VERIFIED)
        self.assertIn(self.req, self.client.get(self.url("board")).context["groups"][VERIFIED])
        self.assertEqual(list(self.case.runs.values_list("result", flat=True)), [PASSED, FAILED])
        self.assertContains(self.client.get(self.url("case", self.case.pk)), "Saw ₺100")

    def test_missing_or_invalid_step_does_not_save_partial_run(self):
        for invalid in ([PASSED], [PASSED, "other", FAILED]):
            response = self.client.post(self.url("run_case", self.case.pk), self.payload(invalid))
            self.assertContains(response, "Choose Passed or Failed for every step")
        self.assertFalse(self.case.runs.exists())

    def test_live_views_and_filtered_list_follow_the_latest_run(self):
        detail = self.url("requirement", self.req.pk)
        search = {"q": "order total", "epic": self.req.epic_id, "status": FAILED}
        self.assertContains(self.client.get(detail), "requirement-live")
        self.assertContains(self.client.get(self.url("backlog"), search), "backlog-live")
        for results, expected in [([PASSED, FAILED, PASSED], FAILED), ([PASSED] * 3, VERIFIED)]:
            self.client.post(self.url("run_case", self.case.pk), self.payload(results))
            fragment = self.client.get(detail, {"fragment": "1"})
            self.assertContains(fragment, expected)
            self.assertContains(fragment, self.case.title)
            self.assertNotContains(fragment, "<html")
            self.assertIn("no-store", fragment["Cache-Control"])
            rows = self.client.get(self.url("backlog"), {**search, "fragment": "1"})
            self.assertEqual([req for req, value in rows.context["rows"]],
                             [self.req] if expected == FAILED else [])
            self.assertNotContains(rows, "Filter by epic")

    def test_blank_step_must_be_completed_or_removed(self):
        actions = [("Open cart", "Cart appears"), ("", "")]
        data = step_form(actions, title="Check cart")
        response = self.client.post(self.url("case_new", self.req.pk), data)
        self.assertContains(response, "This field is required.", count=2)
        self.assertFalse(self.req.cases.filter(title="Check cart").exists())

    def test_edit_steps_preserves_order_and_does_not_revise_an_unchanged_case(self):
        rows = list(self.case.steps.values_list("action", "expected"))
        fields = {"steps-INITIAL_FORMS": str(len(rows)), "revision": self.case.revision,
                  "title": self.case.title, "preconditions": self.case.preconditions}
        url = self.url("case_edit", self.case.pk)
        self.client.post(url, step_form(rows, **fields))
        self.case.refresh_from_db()
        self.assertEqual(self.case.revision, 1)
        self.client.post(url, step_form([rows[2], rows[0]], **fields))
        self.case.refresh_from_db()
        self.assertEqual(self.case.revision, 2)
        self.assertEqual(list(self.case.steps.values_list("position", "action")),
                         [(1, rows[2][0]), (2, rows[0][0])])

    def test_all_linked_cases_must_pass_for_the_sprint_to_show_verified(self):
        self.client.post(self.url("case_copy", self.case.pk))
        copied = self.req.cases.exclude(pk=self.case.pk).get()
        self.client.post(self.url("run_case", self.case.pk), self.payload([PASSED] * 3))
        self.assertEqual(self.status(), WAITING)
        self.assertContains(self.client.get(self.url("board_fragment")), "1 of 2 tests passed")
        endpoint = self.url("run_case", copied.pk)
        for last, expected in [(FAILED, FAILED), (PASSED, VERIFIED)]:
            data = {"submission": str(uuid4()), "revision": copied.revision}
            for step in copied.steps.all():
                data[f"result-{step.pk}"] = last if step.position == 3 else PASSED
            self.client.post(endpoint, data)
            self.assertEqual(self.status(), expected)
            self.assertIn(self.req, self.client.get(self.url("board_fragment")).context["groups"][expected])
        self.assertEqual(copied.runs.count(), 2)
        self.assertEqual(self.case.runs.count(), 1)

    def test_board_rounds_half_percentages_up(self):
        # Eight requirements give exact half-percent ties at 1, 3, 5 and 7 verified.
        cases = [self.case]
        for number in range(2, 9):
            req = self.req.epic.requirements.create(title=f"Check {number}", acceptance="OK")
            self.sprint.requirements.add(req)
            case = req.cases.create(title=req.title)
            case.steps.create(position=1, action="Check the result", expected="OK")
            cases.append(case)

        expected = [13, 25, 38, 50, 63, 75, 88, 100]
        for case, percent in zip(cases, expected, strict=True):
            steps = list(case.steps.all())
            record_run(case, steps, [(PASSED, "")] * len(steps), "QA", uuid4())
            with self.subTest(expected_percent=percent):
                board = self.client.get(self.url("board_fragment"))
                self.assertEqual(board.context["percent"], percent)
                self.assertContains(board, f"{percent}%")

    def test_resubmission_is_idempotent(self):
        data = self.payload([PASSED] * 3)
        endpoint = self.url("run_case", self.case.pk)
        self.client.post(endpoint, data)
        self.client.post(endpoint, data)
        self.assertEqual(self.case.runs.count(), 1)

    def test_case_revision_invalidates_result_without_changing_snapshots(self):
        data = self.payload([PASSED] * 3)
        self.client.post(self.url("run_case", self.case.pk), data)
        edit = step_form([("Changed action", "Changed expectation")], title="Revised total", revision=1)
        self.assertEqual(self.client.post(self.url("case_edit", self.case.pk), edit).status_code, 302)
        self.assertEqual(self.status(), WAITING)
        self.assertEqual(self.case.runs.get().results.count(), 3)
        self.assertEqual(self.case.runs.get().case_title, "Two items at ₺100 each")
        data["submission"] = str(uuid4())
        self.assertEqual(self.client.post(self.url("run_case", self.case.pk), data).status_code, 409)
        self.assertEqual(self.client.post(self.url("case_edit", self.case.pk), edit).status_code, 409)
        self.assertEqual(self.case.runs.count(), 1)

    def test_copy_has_independent_ordered_steps_and_no_history(self):
        self.client.post(self.url("run_case", self.case.pk), self.payload([PASSED] * 3))
        self.client.post(self.url("case_copy", self.case.pk))
        copied = self.req.cases.exclude(pk=self.case.pk).get()
        self.assertEqual(list(copied.steps.values_list("action", "expected")),
                         list(self.case.steps.values_list("action", "expected")))
        self.assertFalse(copied.runs.exists())
        self.assertEqual(copied.current_result, NOT_RUN)
        self.assertEqual(self.status(), WAITING)

    def test_new_project_to_linked_test_from_forms(self):
        self.client.post(reverse("project_new"), {"name": "Lab portal", "description": "Student access"})
        project = Project.objects.get(name="Lab portal", owner__isnull=True, public=True)
        self.client.post(reverse("project_edit", args=[project.pk]), {"name": "Lab booking"})
        self.client.post(reverse("epic_new", args=[project.pk]), {"title": "Timetable", "priority": "High"})
        epic = project.epics.get()
        self.client.post(reverse("epic_edit", args=[project.pk, epic.pk]), {"title": "Booking", "priority": "Medium"})
        req_data = {"epic": epic.pk, "title": "Book a slot", "acceptance": "Booking is confirmed.", "priority": "High"}
        self.client.post(reverse("requirement_new", args=[project.pk]), req_data)
        req = Requirement.objects.get(epic=epic)
        update = self.client.get(reverse("requirement_edit", args=[project.pk, req.pk]))
        self.assertEqual(update.context["form"]["epic"].value(), epic.pk)
        self.client.post(reverse("requirement_edit", args=[project.pk, req.pk]), {**req_data, "title": "Book a lab slot"})
        response = self.client.post(reverse("case_new", args=[project.pk, req.pk]),
                                    step_form([("Open calendar", "Dates appear"), ("Pick a slot", "It is reserved")],
                                              title="One booking"))
        self.assertEqual(response.status_code, 302)
        case = req.cases.get()
        self.assertEqual(list(case.steps.values_list("position", "action")), [(1, "Open calendar"), (2, "Pick a slot")])
        self.assertContains(self.client.get(reverse("requirement", args=[project.pk, req.pk])), "One booking")
        backlog = self.client.get(reverse("backlog", args=[project.pk]), {"q": "lab", "epic": epic.pk, "status": WAITING})
        self.assertContains(backlog, "Book a lab slot")
        no_match = self.client.get(reverse("backlog", args=[project.pk]), {"q": "lab", "status": FAILED})
        self.assertNotContains(no_match, "Book a lab slot")

    def test_sprint_creation_state_membership_and_date_validation(self):
        data = {"name": "Week two", "state": "Planned", "start_date": "2026-12-04", "end_date": "2026-12-03"}
        self.assertContains(self.client.post(self.url("sprint_new"), data), "on or after")
        data.update(end_date="2026-12-10", requirements=[self.req.pk])
        self.client.post(self.url("sprint_new"), data)
        created = Sprint.objects.get(project=self.project, name="Week two")
        self.assertEqual(list(created.requirements.all()), [self.req])
        self.client.post(self.url("sprint_edit", created.pk), {**data, "state": "Completed", "requirements": []})
        created.refresh_from_db()
        self.assertEqual(created.state, "Completed")
        board = self.client.get(self.url("board"), {"sprint": created.pk})
        self.assertEqual(board.context["total"], 0)

    def test_another_projects_links_cannot_be_submitted(self):
        other_project = Project.objects.create(name="Other project", public=True)
        other_epic = Epic.objects.create(project=other_project, title="Calendar")
        other_req = Requirement.objects.create(epic=other_epic, title="List slots", acceptance="All slots shown.")
        other_sprint = Sprint.objects.create(project=other_project, name="Week 1")
        self.assertEqual(self.client.get(self.url("requirement", other_req.pk)).status_code, 404)
        self.client.post(self.url("sprint_edit", self.sprint.pk), {
            "name": "Ignore this", "state": "Active", "requirements": [other_req.pk]})
        self.assertFalse(self.sprint.requirements.filter(pk=other_req.pk).exists())
        self.sprint.refresh_from_db()
        self.assertEqual(self.sprint.name, "Sprint 1")
        self.assertEqual(self.client.get(self.url("board"), {"sprint": other_sprint.pk}).status_code, 404)

    def test_existing_private_projects_are_not_made_public(self):
        self.project.owner = get_user_model().objects.create_user("previous-owner")
        self.project.public = False
        self.project.save()
        self.assertEqual(self.client.get(self.url("board")).status_code, 404)
        self.assertNotContains(self.client.get(reverse("projects")), self.project.name)
        self.project.public = True
        self.project.save()
        self.assertNotContains(self.client.get(reverse("projects")), self.url("archive"))
        self.assertEqual(self.client.post(self.url("archive"), {"origin": "projects", "action": "archive"}).status_code, 403)
        self.assertNotContains(self.client.get(self.url("board")), self.url("project_delete"))
        self.assertEqual(self.client.post(self.url("project_delete"), {"confirm": "delete"}).status_code, 403)
        self.assertEqual(self.client.post(self.url("case_copy", self.case.pk)).status_code, 403)
        self.assertEqual(self.client.post(self.url("run_case", self.case.pk), self.payload([PASSED] * 3)).status_code, 403)
        self.client.force_login(self.project.owner)
        self.assertEqual(self.client.get(self.url("project_edit")).status_code, 200)

    def test_archive_and_restore_from_project_cards(self):
        active = reverse("projects")
        archived = active + "?view=archived"
        endpoint = self.url("archive")
        other = Project.objects.create(name="Another project", public=True)
        self.client.post(self.url("run_case", self.case.pk), self.payload([PASSED] * 3))
        home = self.client.get(active)
        self.assertContains(home, f'aria-label="Archive {self.project.name}"')
        self.assertContains(home, f'action="{endpoint}"')
        self.assertContains(home, 'name="origin" value="projects"')
        self.assertEqual(Client(enforce_csrf_checks=True).post(
            endpoint, {"origin": "projects", "action": "archive"}).status_code, 403)
        moved = self.client.post(endpoint, {"origin": "projects", "action": "archive"}, follow=True)
        self.assertRedirects(moved, archived)
        self.assertContains(moved, f'aria-label="Restore {self.project.name}"')
        self.assertNotContains(moved, other.name)
        self.assertNotContains(self.client.get(active), self.project.name)
        restored = self.client.post(endpoint, {"origin": "projects", "action": "restore"}, follow=True)
        self.assertRedirects(restored, active)
        self.assertContains(restored, f'aria-label="Archive {self.project.name}"')
        self.assertContains(restored, other.name)
        self.assertNotContains(self.client.get(archived), self.project.name)
        self.assertEqual(self.case.runs.get().result, PASSED)

    def test_archive_and_restore_gate_even_direct_urls(self):
        self.assertRedirects(self.client.post(self.url("archive"), {"action": "archive"}), self.url("board"))
        self.assertEqual(self.client.post(self.url("run_case", self.case.pk), self.payload([PASSED] * 3)).status_code, 403)
        self.assertContains(self.client.get(reverse("projects") + "?view=archived"), self.project.name)
        self.assertRedirects(self.client.post(self.url("archive"), {"action": "restore"}), self.url("board"))
        self.assertEqual(self.client.get(self.url("run_case", self.case.pk)).status_code, 200)

    def test_confirmed_delete_only_removes_the_selected_project(self):
        other = Project.objects.create(name="Keep this project", public=True)
        other_epic = other.epics.create(title="Bookings")
        self.client.post(self.url("run_case", self.case.pk), self.payload([PASSED] * 3))
        endpoint = self.url("project_delete")
        self.assertContains(self.client.get(reverse("projects")), endpoint)
        confirm = self.client.get(endpoint)
        self.assertContains(confirm, "Delete Order Management?")
        self.assertEqual(confirm.context["cases"], 1)
        self.assertEqual(confirm.context["runs"], 1)
        self.assertEqual(confirm.context["cancel"], reverse("projects"))
        for origin, route in (("board", "board"), ("edit", "project_edit")):
            self.assertContains(self.client.get(self.url(route)), endpoint + "?origin=" + origin)
            self.assertEqual(self.client.get(endpoint, {"origin": origin}).context["cancel"], self.url(route))
        self.assertEqual(self.client.post(endpoint).status_code, 400)
        self.assertEqual(Client(enforce_csrf_checks=True).post(endpoint, {"confirm": "delete"}).status_code, 403)
        self.assertTrue(self.project.sprints.exists())
        self.assertTrue(StepResult.objects.exists())

        self.assertRedirects(self.client.post(endpoint, {"confirm": "delete"}), reverse("projects"))
        self.assertEqual(list(Project.objects.values_list("pk", flat=True)), [other.pk])
        self.assertEqual(list(Epic.objects.values_list("pk", flat=True)), [other_epic.pk])
        for model in (Requirement, Sprint, TestCase, Step, TestRun, StepResult):
            with self.subTest(model=model):
                self.assertFalse(model.objects.exists())
        self.assertEqual(self.client.get(endpoint).status_code, 404)

    def test_archived_project_can_be_deleted_by_its_manager(self):
        owner = get_user_model().objects.create_user("archive-owner")
        self.project.owner = owner
        self.project.archived = True
        self.project.save()
        endpoint = self.url("project_delete")
        archived = reverse("projects") + "?view=archived"
        self.assertNotContains(self.client.get(archived), endpoint)
        self.assertEqual(self.client.get(endpoint).status_code, 403)
        self.assertEqual(self.client.post(endpoint, {"confirm": "delete"}).status_code, 403)
        self.client.force_login(owner)
        self.assertContains(self.client.get(archived), endpoint)
        self.assertContains(self.client.get(self.url("board")), endpoint)
        self.assertEqual(self.client.get(endpoint).context["cancel"], archived)
        self.assertRedirects(self.client.post(endpoint, {"confirm": "delete"}), archived)
        self.assertFalse(Project.objects.filter(pk=self.project.pk).exists())

    def test_landing_page_and_all_main_pages_open_in_a_new_browser(self):
        home = self.client.get(reverse("projects"))
        self.assertContains(home, "Requirements, Sprints and Tests")
        self.assertContains(home, self.project.name)
        self.assertNotContains(home, 'href="/accounts/')
        for url in [reverse("project_new"), self.url("project_edit"), self.url("board"),
                    self.url("backlog"), self.url("sprints"), self.url("case", self.case.pk),
                    self.url("run_case", self.case.pk), self.url("requirement", self.req.pk)]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_old_account_bookmarks_open_the_workspace(self):
        for path in ("sign-in", "sign-out", "register"):
            with self.subTest(path=path):
                self.assertRedirects(self.client.get(f"/accounts/{path}/"), reverse("projects"))

    def test_recorded_name_is_optional_and_runs_are_shared(self):
        url = self.url("run_case", self.case.pk)
        data = dict(self.payload([PASSED] * 3), tester="A" * 151)
        self.assertContains(self.client.post(url, data), "150 characters")
        self.assertFalse(self.case.runs.exists())
        data["tester"] = "QA student"
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertContains(Client().get(self.url("case", self.case.pk)), "QA student")
        self.client.post(url, self.payload([PASSED] * 3))
        self.assertEqual(self.case.runs.first().tester, "Manual run")

    def test_probes_and_csrf(self):
        self.assertEqual(self.client.get("/healthz").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/readyz").json(), {"status": "ready"})
        csrf_client = Client(enforce_csrf_checks=True)
        self.assertEqual(csrf_client.post(self.url("case_copy", self.case.pk)).status_code, 403)

    def confirm_delete(self, endpoint):
        review = self.client.get(endpoint)
        self.assertContains(review, "This action cannot be undone.")
        return self.client.post(endpoint, {"confirm": "delete", "preview": review.context["preview"]})

    def test_delete_sprint_only_unlinks_requirements(self):
        self.client.post(self.url("run_case", self.case.pk), self.payload([PASSED] * 3))
        second = self.project.sprints.create(name="Next")
        second.requirements.add(self.req)
        endpoint = self.url("sprint_delete", self.sprint.pk) + "?origin=board"
        review = self.client.get(endpoint)
        self.assertEqual(review.context["cancel"], self.url("board") + f"?sprint={self.sprint.pk}")
        self.assertEqual(review.context["counts"]["Requirements to unlink"], 1)
        self.assertRedirects(self.confirm_delete(endpoint), self.url("board"))
        self.assertFalse(self.project.sprints.filter(pk=self.sprint.pk).exists())
        self.assertTrue(second.requirements.filter(pk=self.req.pk).exists())
        self.assertEqual(self.status(), VERIFIED)
        self.assertEqual(self.case.runs.get().results.count(), 3)

    def test_delete_requirement_keeps_epic_sprints_and_siblings(self):
        other = self.req.epic.requirements.create(title="Keep", acceptance="Valid")
        self.sprint.requirements.add(other)
        self.client.post(self.url("run_case", self.case.pk), self.payload([FAILED] * 3))
        endpoint = self.url("requirement_delete", self.req.pk) + "?origin=list&q=order+total&status=Failed"
        expected = self.url("backlog") + "?q=order+total&status=Failed"
        review = self.client.get(endpoint)
        self.assertEqual(review.context["cancel"], expected)
        self.assertEqual(list(review.context["counts"].values()), [1, 1, 1])
        self.assertRedirects(self.confirm_delete(endpoint), expected)
        self.assertEqual(list(self.sprint.requirements.all()), [other])
        self.assertEqual(list(self.req.epic.requirements.all()), [other])
        for model in (TestCase, Step, TestRun, StepResult):
            self.assertFalse(model.objects.exists())

    def test_delete_epic_keeps_unrelated_records_and_clears_deleted_filter(self):
        keep = self.project.epics.create(title="Another epic")
        self.client.post(self.url("run_case", self.case.pk), self.payload([FAILED] * 3))
        endpoint = self.url("epic_delete", self.req.epic_id) + f"?origin=list&epic={self.req.epic_id}"
        self.assertEqual(list(self.client.get(endpoint).context["counts"].values()), [1, 1, 1])
        self.assertRedirects(self.confirm_delete(endpoint), self.url("backlog"))
        self.assertEqual(list(self.project.epics.all()), [keep])
        self.assertFalse(self.project.sprints.get().requirements.exists())
        self.assertFalse(TestRun.objects.exists())
        self.assertFalse(Requirement.objects.exists())

    def test_delete_case_recalculates_requirement_and_board(self):
        self.client.post(self.url("run_case", self.case.pk), self.payload([PASSED] * 3))
        self.client.post(self.url("case_copy", self.case.pk))
        other = self.req.cases.exclude(pk=self.case.pk).get()
        self.assertEqual(self.status(), WAITING)
        self.assertRedirects(self.confirm_delete(self.url("case_delete", other.pk)),
                             self.url("requirement", self.req.pk))
        self.assertEqual(self.status(), VERIFIED)
        self.confirm_delete(self.url("case_delete", self.case.pk))
        self.assertEqual(self.status(), WAITING)
        self.assertIn(self.req, self.client.get(self.url("board")).context["groups"][WAITING])
        self.assertFalse(TestRun.objects.exists())

    def test_delete_run_restores_previous_result_then_not_run(self):
        for status in (FAILED, PASSED):
            self.client.post(self.url("run_case", self.case.pk), self.payload([status] * 3))
        latest, first = self.case.runs.all()
        self.assertEqual(self.status(), VERIFIED)
        response = self.confirm_delete(self.url("run_delete", latest.pk))
        self.assertEqual(response.url, self.url("case", self.case.pk) + "#history")
        self.assertEqual(self.status(), FAILED)
        self.assertEqual(StepResult.objects.count(), 3)
        self.confirm_delete(self.url("run_delete", first.pk))
        self.assertEqual(self.status(), WAITING)
        self.assertEqual(self.case.current_result, NOT_RUN)
        self.assertEqual(self.case.steps.count(), 3)
        self.assertFalse(StepResult.objects.exists())

    def test_delete_links_and_cancel_from_edit_forms(self):
        for kind, pk in [("epic", self.req.epic_id), ("sprint", self.sprint.pk),
                         ("case", self.case.pk), ("requirement", self.req.pk)]:
            with self.subTest(kind=kind):
                edit = self.url(kind + "_edit", pk)
                endpoint = self.url(kind + "_delete", pk) + "?origin=edit"
                self.assertContains(self.client.get(edit), endpoint)
                self.assertEqual(self.client.get(endpoint).context["cancel"], edit)
                self.assertEqual(self.client.get(edit).status_code, 200)

    def test_delete_needs_post_csrf_confirmation_and_current_review(self):
        url = self.url("requirement_delete", self.req.pk)
        review = self.client.get(url)
        self.assertEqual(self.client.post(url).status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 405)
        data = {"preview": review.context["preview"], "confirm": "delete"}
        self.assertEqual(Client(enforce_csrf_checks=True).post(url, data).status_code, 403)
        self.client.post(self.url("run_case", self.case.pk), self.payload([PASSED] * 3))
        changed = self.client.post(url, data)
        self.assertContains(changed, "Nothing was deleted")
        self.assertEqual(self.status(), VERIFIED)
        self.assertRedirects(self.confirm_delete(url), self.url("backlog"))
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_delete_routes_enforce_project_scope_and_edit_access(self):
        self.client.post(self.url("run_case", self.case.pk), self.payload([PASSED] * 3))
        records = {"epic": self.req.epic_id, "sprint": self.sprint.pk, "requirement": self.req.pk,
                   "case": self.case.pk, "run": self.case.runs.get().pk}
        other = Project.objects.create(name="Other", public=True)
        for project, code in [(other, 404), (self.project, 403)]:
            if code == 403:
                self.client.post(self.url("archive"), {"action": "archive"})
            for kind, pk in records.items():
                endpoint = reverse(kind + "_delete", args=[project.pk, pk])
                self.assertEqual(self.client.get(endpoint).status_code, code)
                self.assertEqual(self.client.post(endpoint, {"confirm": "delete"}).status_code, code)
        self.assertNotContains(self.client.get(self.url("backlog")), "/delete/")
        self.assertNotContains(self.client.get(self.url("case", self.case.pk)), "/delete/")
        self.project.owner = get_user_model().objects.create_user("owner")
        self.project.archived = False
        self.project.save()
        for kind, pk in records.items():
            self.assertEqual(self.client.post(self.url(kind + "_delete", pk)).status_code, 403)
        self.assertEqual(self.status(), VERIFIED)


class WorkspaceTests(DjangoTestCase):
    def test_first_install_has_three_cases_and_one_verified_requirement(self):
        project = Project.objects.get()
        self.assertEqual(project.name, "Order Management")
        self.assertContains(self.client.get(reverse("projects")), project.name)
        sprint = project.sprints.get()
        self.assertEqual(sprint.state, Sprint.State.ACTIVE)
        self.assertEqual(sprint.requirements.count(), 3)
        cases = TestCase.objects.with_result().order_by("pk")
        self.assertEqual([(case.title, case.current_result) for case in cases], [
            ("Two items at 100 TL", PASSED),
            ("Save a valid address", NOT_RUN),
            ("Apply a 10% discount", FAILED),
        ])
        board = self.client.get(reverse("board", args=[project.pk]))
        self.assertEqual([board.context[k] for k in ("total", "tests", "passed", "percent")], [3, 3, 1, 33])
        self.assertEqual([req.status for req in requirements_with_results(project)], [VERIFIED, WAITING, FAILED])

    def test_order_history_includes_original_step_results_and_retry(self):
        history = self.client.get(reverse("run_history", args=[Project.objects.get().pk]))
        runs = list(history.context["items"])
        self.assertEqual([(run.case_title, run.result) for run in runs], [
            ("Two items at 100 TL", PASSED),
            ("Apply a 10% discount", FAILED),
            ("Two items at 100 TL", FAILED),
        ])
        self.assertEqual([run.results.count() for run in runs], [3, 2, 3])
        self.assertContains(history, "Expected 200 TL, displayed 100 TL.")
        self.assertContains(history, "Displayed 200 TL.")
        self.assertContains(history, "The total stayed at 200 TL after applying the discount.")

    def test_deleting_order_management_keeps_the_workspace_empty_on_reload(self):
        url = reverse("project_delete", args=[Project.objects.get().pk])
        self.assertRedirects(self.client.post(url, {"confirm": "delete"}), reverse("projects"))
        self.assertFalse(Project.objects.exists())
        for view in ("active", "archived"):
            response = self.client.get(reverse("projects"), {"view": view})
            self.assertContains(response, f"No {view} projects.")
            self.assertContains(response, reverse("project_new"))
        self.assertFalse(Project.objects.exists())
