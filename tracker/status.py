"""Status rules shared by the run recorder, requirement page and sprint board."""

PASSED = "Passed"
FAILED = "Failed"
NOT_RUN = "Not run"
WAITING = "Waiting for tests"
VERIFIED = "Verified"


def test_result(step_results):
    if FAILED in step_results:
        return FAILED
    if step_results and all(result == PASSED for result in step_results):
        return PASSED
    return NOT_RUN


def requirement_status(case_results):
    if FAILED in case_results:
        return FAILED
    if case_results and all(result == PASSED for result in case_results):
        return VERIFIED
    return WAITING
