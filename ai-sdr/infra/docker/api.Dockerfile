# Imagem da API (FastAPI). Build a partir da raiz de ai-sdr/:
#   docker build -f infra/docker/api.Dockerfile -t ai-sdr-api .
# Atrás de proxy corporativo com TLS próprio: passe --build-arg HTTPS_PROXY=...
# e --secret id=extra_ca,src=/caminho/ca.crt (opcional).
FROM python:3.13-slim AS build
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; \
    pip install --no-cache-dir "uv>=0.11,<0.12"
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Dependências primeiro (camada em cache enquanto o lockfile não mudar).
COPY pyproject.toml uv.lock ./
COPY services/api/pyproject.toml services/api/pyproject.toml
COPY services/voice/pyproject.toml services/voice/pyproject.toml
COPY packages/sdr_core/pyproject.toml packages/sdr_core/pyproject.toml
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca; fi; \
    uv sync --frozen --no-dev --no-install-workspace --package ai-sdr-api
COPY services/api services/api
COPY packages/sdr_core packages/sdr_core
RUN uv sync --frozen --no-dev --no-editable --package ai-sdr-api

FROM python:3.13-slim
RUN useradd --system --uid 10001 app
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=3 \
  CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" || exit 1
CMD ["uvicorn", "sdr_api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-access-log"]
