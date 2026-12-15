# CENG413 · Requirements, Sprints and Tests

A shared workspace for tracking requirements, planning sprints and recording manual test results.

## Order Management

Open **Order Management → Sprint board** to see Sprint 1. One of three requirements is verified (33%).

| Test case | Latest result | Requirement status |
| --- | --- | --- |
| Two items at 100 TL | Passed | Verified |
| Save a valid address | Not run | Waiting for tests |
| Apply a 10% discount | Failed | Failed |

**Run history** contains three records. The cart first showed 100 TL instead of 200 TL, then passed on the next attempt. The discount left the total at 200 TL instead of 180 TL. The address test is ready to run.

The database migration loads these records once if the workspace has no projects. It leaves existing projects untouched. Restarting the app preserves edits and deletions. Use **New project** to start a separate project.

## Run on Windows

1. Extract the entire ZIP into a new folder.
2. Start Docker Desktop in Linux container mode. Python 3 and Docker Compose v2 are needed.
3. Double-click **BASLAT.cmd** in the folder containing `manage.py`. It prepares local settings, builds the service, waits for the database and opens the application.

The default local address is **http://localhost:8081**. The web server listens on port 8080 inside its container. To pick a different local port, set `WEB_PORT` in `.env` and start again.

## Run from a terminal

Run these commands in the folder containing `compose.yaml`.

```sh
python scripts/local_env.py
docker compose up -d --build --wait
```

To stop the app, run `docker compose stop`. To resume, run `docker compose up -d --wait`. Keep the generated `.env` file with this installation. It identifies the local Compose project and holds its database credentials. The named database volume keeps the data between starts.

To see startup errors, use `docker compose ps -a` and `docker compose logs --tail=50 web db`.

## Project workflow

- In **All projects**, choose **Archive** next to **Delete** on a project card. The **Archived** tab opens with the project and its history intact. Choose **Restore** on the card to move it back to **Active**. Archived projects are read-only. To rename an active project, open it and choose **⋯ → Edit project**.
- **Requirements** contains prioritized epics, functional requirements, acceptance criteria and linked test cases. Use the title, epic and result filters to find a requirement.
- **Test cases** lists all cases in the project. Search by title or filter by requirement and the current result. Choose **New test case** and select its requirement. You can edit steps, change their order and copy a case. Editing the case starts a new revision and keeps earlier run records.
- **Sprints** contains the sprint dates, state and selected requirements. **Manage sprint** changes its state and adds or removes requirements.
- **Run test** records each step result and optional observation. One failed step fails the case. A failed case fails the requirement. Every linked case must pass for a requirement to be verified. Otherwise the requirement waits for tests.
- **Sprint board** lists requirements with failed ones first. Use the status filter to show only failed, waiting or verified requirements. The header shows the number of passing tests and the percentage of verified requirements. **Recent runs** shows the last three runs of linked tests. Click a run to open its saved steps.
- **Run history** in the top menu lists runs across the project, newest first. Search by test, requirement or tester. Filter by requirement or result and expand a row to read the recorded steps, expected results and observations. A test case also has its own history.

### Deleting records

In an active project, choose **Delete** next to a record or open its **⋯** menu on the sprint board or test case page. Review the name and related counts. **Cancel** keeps the data. Confirming deletion is permanent.

| Record | Effect |
| --- | --- |
| Sprint | Removes the sprint and its links. All requirements, tests and results remain. |
| Epic | Removes its requirements, their test cases and all related runs. Other epics and sprints remain. |
| Requirement | Removes it from every sprint and deletes its test cases and runs. The epic and sprints remain. |
| Test case | Deletes its steps and runs. The requirement status is recalculated. |
| Test run | Expand the run in **Run history** to remove just that run. The latest remaining run of the current revision determines the result. |

To remove a requirement from just one sprint, open **Manage sprint**, clear its checkbox and choose **Save**.

### Project deletion and access

Use **Delete** in the Active or Archived list, or **Delete project** on the board or edit page. Check the project name, number and record counts. **Cancel** keeps the data. Confirming **Delete project** permanently removes the project and its related records.

Anyone with access to the workspace can modify and delete shared projects. Limit access at the hosting platform when using real data.

## Tests and deployment

With the local services running, run the automated tests against PostgreSQL.

```sh
docker compose exec web python manage.py test
```

For a local Python-only session, use Python 3.12 in an activated virtual environment. Install dependencies with `python -m pip install -r requirements.txt`, run `python manage.py migrate`, then start `python manage.py runserver 127.0.0.1:8081`. This development mode uses SQLite when DATABASE_URL is unset.

For VibeHub, build the root `Dockerfile`, link a persistent PostgreSQL component through `DATABASE_URL` and set a stable `DJANGO_SECRET_KEY` as a service secret. Set `DJANGO_ALLOWED_HOSTS` to the deployment hostname and `HTTPS_ONLY=1` for HTTPS. When a proxy changes the origin, set `CSRF_TRUSTED_ORIGINS` to the public HTTPS origin. Set the service port to **8080**, the CPU limit to **0.30 cores**, and the memory limit to **350 MiB**. Use `/healthz` for liveness and `/readyz` for database readiness.

The CI workflow runs the test suite on PostgreSQL, checks migrations, checks Python code and pinned dependencies, builds the container and verifies that a recorded result survives a restart.
