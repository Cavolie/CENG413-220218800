"""Create a local-only Compose environment without overwriting an existing one."""
import os
import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sample = (root / ".env.example").read_text(encoding="utf-8")
sample = sample.replace("COMPOSE_PROJECT_NAME=\n", "COMPOSE_PROJECT_NAME=ceng413-" + secrets.token_hex(5) + "\n")
for key in ("POSTGRES_PASSWORD", "DJANGO_SECRET_KEY"):
    sample = sample.replace(key + "=\n", key + "=" + secrets.token_urlsafe(48) + "\n")
try:
    fd = os.open(root / ".env", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
except FileExistsError:
    print("Keeping your existing .env")
else:
    with os.fdopen(fd, "w") as output:
        output.write(sample)
    print("Local .env is ready.")
