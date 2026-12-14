FROM python:3.12.16-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 DJANGO_STATIC_MANIFEST=1
# Apply the security fixes released since the pinned base image was built.
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=3 -o APT::Update::Error-Mode=any update \
    && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
# Install and verify the dependencies, then remove pip and its bundled build tools.
RUN python -m pip install --disable-pip-version-check --no-cache-dir --upgrade pip==26.3.1 \
    && python -m pip install --disable-pip-version-check --no-cache-dir -r requirements.txt \
    && python -m pip check \
    && python -m pip uninstall --yes pip
COPY . .
RUN DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')" python manage.py collectstatic --noinput \
    && addgroup --system --gid 10001 tracker \
    && adduser --system --uid 10001 --ingroup tracker --no-create-home tracker
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/readyz', timeout=3)"
CMD ["sh", "start.sh"]
