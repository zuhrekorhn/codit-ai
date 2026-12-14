# chat servisinin imajı. Bağlam (context) repo köküdür, çünkü uv.lock ve
# libs/platform kökte duruyor:
#   docker build -f services/chat/Dockerfile -t codit-chat .
#
# İki aşama var. builder bağımlılıkları ve servisi bir sanal ortama (.venv) kurar.
# Son imaja yalnızca bu .venv kopyalanır. uv, derleme araçları ve testler girmez.
# İmajlar sürümle sabit, yeni sürümleri Dependabot takip eder.

FROM ghcr.io/astral-sh/uv:0.13.12 AS uv

FROM python:3.12.16-slim AS builder
COPY --from=uv /uv /usr/local/bin/uv

# Python'u imajdan kullan, uv indirmesin. Kurulan kodu önceden derle, açılış hızlansın.
ENV UV_PYTHON_DOWNLOADS=0 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# --frozen: uv.lock'a olduğu gibi uyulur, güncel olup olmadığına bakılmaz. İmaja yalnızca
# bu servisin pyproject.toml'u girer, diğer servislerinkiler olmadan uv bu kontrolü yapamaz.
# uv.lock'un güncel olduğunu CI'daki "Kontroller" işi bütün repoyla denetler (--locked).
# Önce yalnızca dış bağımlılıklar kurulur. Kod değişip bağımlılıklar
# değişmediğinde Docker bu katmanı önbellekten alır.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=libs/platform/pyproject.toml,target=libs/platform/pyproject.toml \
    --mount=type=bind,source=services/chat/pyproject.toml,target=services/chat/pyproject.toml \
    uv sync --frozen --package chat-service --no-dev --no-install-workspace --no-editable

# Sonra servisin ve codit_platform'un kendisi. --package chat-service yalnızca
# chat'in bağımlılıklarını kurar, başka servislerin paketleri imaja girmez.
COPY pyproject.toml uv.lock ./
COPY libs/platform libs/platform
COPY services/chat services/chat
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --package chat-service --no-dev --no-editable


FROM python:3.12.16-slim

# Python imajı yayımlandıktan sonra çıkan Debian güvenlik düzeltmeleri. CI'daki imaj taraması
# bunlar eksikse kırmızı olur. Yereldeki derleme bu katmanı önbellekten alır, yeni düzeltmeler
# için imajı --no-cache ile derlemek gerekir.
RUN apt-get update \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*

# Servis root olarak çalışmaz.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home app

COPY --from=builder /app/.venv /app/.venv

# Migration'lar ve alembic ayarı. chat-migrate adımı (compose.yaml) bunları bu imajla çalıştırır:
#   alembic -c /app/services/chat/pyproject.toml upgrade head
# pyproject.toml'daki script_location dosyanın yanındaki migrations/ klasörünü gösterir.
COPY services/chat/pyproject.toml /app/services/chat/pyproject.toml
COPY services/chat/migrations /app/services/chat/migrations

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

USER app
EXPOSE 8000

# Docker, servisin ayakta olup olmadığını /health'ten anlar. slim imajda curl yok.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]

# --factory: uvicorn uygulamayı app_from_env fonksiyonunu çağırarak alır.
# --timeout-graceful-shutdown: kapanırken açık akışlar en fazla 30 saniye beklenir. Sonra süreç
# tarayıcısı gitmiş cevapları da bekler (ADR 0011). Toplam süre compose.yaml'daki
# stop_grace_period'dan kısa olmalı.
CMD ["uvicorn", "--factory", "chat_service.main:app_from_env", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "30"]
