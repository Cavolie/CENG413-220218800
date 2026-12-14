"""Check persistence in the disposable CI database over HTTP."""
import os
import sys
from pathlib import Path
from http.client import HTTPConnection
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()
from django.db import transaction

from tracker.execution import record_run
from tracker.models import Project, TestCase
from tracker.status import FAILED


def main():
    if not os.environ.get("DATABASE_URL", "").split("?")[0].endswith("/tracker_ci"):
        sys.exit("Use the disposable tracker_ci database for this check.")
    if sys.argv[1:] == ["record"]:
        with transaction.atomic():
            project = Project.objects.create(name="CI persistence check", public=True)
            epic = project.epics.create(title="Order history")
            req = epic.requirements.create(title="View an order", acceptance="The order is visible.")
            case = req.cases.create(title="Open an order")
            step = case.steps.create(position=1, action="Open order history", expected="Orders are listed")
            record_run(case, [step], [(FAILED, "restart marker")], "Restart check", uuid4())
    elif sys.argv[1:] == ["verify"]:
        case = TestCase.objects.filter(
            requirement__epic__project__name="CI persistence check", runs__tester="Restart check"
        ).select_related("requirement__epic__project").latest("pk")
        project = case.requirement.epic.project
        for path, marker in [(f"/projects/{project.pk}/cases/{case.pk}/", "restart marker"),
                             (f"/projects/{project.pk}/requirements/{case.requirement_id}/", "status failed")]:
            server = HTTPConnection("127.0.0.1", int(os.getenv("CHECK_PORT", "8080")), timeout=5)
            server.request("GET", path)
            reply = server.getresponse()
            body = reply.read().decode()
            server.close()
            if reply.status != 200 or marker not in body:
                sys.exit("The recorded result was missing after restart.")
        print("Run history and failed requirement survived restart.")
    else:
        sys.exit("Choose record or verify.")


if __name__ == "__main__":
    main()
