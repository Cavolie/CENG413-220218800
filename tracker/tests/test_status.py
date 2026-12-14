from unittest import TestCase

from tracker.status import FAILED, NOT_RUN, PASSED, VERIFIED, WAITING, requirement_status, test_result


class StepRules(TestCase):
    def test_any_failed_step_fails_case(self):
        self.assertEqual(test_result([PASSED, FAILED, PASSED]), FAILED)

    def test_every_step_passed(self):
        self.assertEqual(test_result([PASSED, PASSED]), PASSED)

    def test_empty_or_unfinished_test_has_not_passed(self):
        self.assertEqual(test_result([]), NOT_RUN)
        self.assertEqual(test_result([PASSED, NOT_RUN]), NOT_RUN)


class RequirementRules(TestCase):
    def test_failure_precedes_unrun_cases(self):
        self.assertEqual(requirement_status([NOT_RUN, FAILED, PASSED]), FAILED)

    def test_every_case_passed(self):
        self.assertEqual(requirement_status([PASSED, PASSED]), VERIFIED)

    def test_one_missing_result_keeps_requirement_waiting(self):
        self.assertEqual(requirement_status([PASSED, NOT_RUN]), WAITING)

    def test_requirement_without_cases_waits(self):
        self.assertEqual(requirement_status([]), WAITING)
