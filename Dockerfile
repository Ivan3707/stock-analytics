FROM python:3.12-slim-bookworm AS python-base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

FROM python-base AS dependencies

WORKDIR /build
COPY pyproject.toml requirements.lock ./
# Select the runtime requirements and constrain the complete install to the existing lock.
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']))" > /tmp/runtime-requirements.txt \
    && python -m pip --disable-pip-version-check install --no-cache-dir --only-binary=:all: \
        --prefix=/install --constraint requirements.lock --requirement /tmp/runtime-requirements.txt

FROM python-base AS runtime

RUN groupadd --gid 10001 stockanalytics \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin stockanalytics

WORKDIR /app
COPY --from=dependencies /install/ /usr/local/
COPY app/ ./app/
COPY migrations/ ./migrations/
COPY alembic.ini ./

USER 10001:10001
EXPOSE 8000
CMD ["/bin/sh", "-ec", "python -m alembic upgrade head && exec python -m app"]
