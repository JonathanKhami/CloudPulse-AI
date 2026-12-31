# Build apps/web/dist first with npm ci && npm run build in apps/web.
FROM python:3.13-slim-bookworm@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    CLOUDPULSE_OBSERVABILITY=1
RUN --mount=type=bind,target=/src,ro --mount=type=secret,id=pip_ca \
    set -eu; test -s /src/apps/web/dist/index.html; \
    if [ -s /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    python -m pip install --no-cache-dir --no-compile --only-binary=:all: -r /src/apps/api/requirements.txt; \
    mkdir -p /app/apps/api /app/apps/web; cp -R /src/apps/api/app /src/apps/api/alembic.ini /src/apps/api/migrations /app/apps/api/; \
    cp -R /src/apps/web/dist /app/apps/web/; chmod -R a+rX /app; \
    install -d -m 0700 -o 10001 -g 10001 /app/apps/api/.data
USER 10001:10001
EXPOSE 8100
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8100/health', timeout=3).close()"]
CMD ["sh", "-c", "export CLOUDPULSE_AUTH=required; cd /app/apps/api && python -m alembic upgrade head && exec python -m uvicorn app.serve:app --host 0.0.0.0 --port 8100 --no-proxy-headers --no-access-log --log-level warning"]
