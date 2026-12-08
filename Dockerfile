FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.9.11 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY . ./
COPY selfhost/ ./selfhost/
COPY categories/ ./categories/
COPY posttags/ ./posttags/
COPY build_patch.py category_patch.py tags_patch.py ./
RUN python build_patch.py && python category_patch.py && python tags_patch.py && useradd --uid 10001 --no-create-home app && mkdir -p /app/media /app/static /app/private-cache && chmod 700 /app/private-cache && chown -R app:app /app/media /app/static /app/private-cache
RUN DJANGO_SETTINGS_MODULE=selfhost.settings SECRET_KEY=build-placeholder DATABASE_URL=postgres://unused:unused@localhost/unused uv run --no-sync python manage.py collectstatic --noinput
USER app
