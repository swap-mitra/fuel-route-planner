FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
# Bake the imported stations into the image: the import is offline and takes seconds.
RUN python manage.py migrate --noinput \
    && python manage.py load_cities \
    && python manage.py load_fuel_stations

ENV DJANGO_DEBUG=0 DJANGO_ALLOWED_HOSTS=*
EXPOSE 8000
# One process with threads, so all requests share the in-memory route cache. A key is
# generated per start unless DJANGO_SECRET_KEY is given; the API keeps no sessions.
CMD ["sh", "-c", "export DJANGO_SECRET_KEY=${DJANGO_SECRET_KEY:-$(python -c 'import secrets; print(secrets.token_urlsafe(50))')} && exec gunicorn config.wsgi --bind 0.0.0.0:8000 --workers 1 --threads 8"]
