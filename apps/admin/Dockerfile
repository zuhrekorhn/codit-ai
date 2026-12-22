# Yönetim panelinin imajı. Bağlam (context) repo köküdür, çünkü package-lock.json ve packages/ kökte duruyor:
#   docker build -f apps/admin/Dockerfile -t codit-admin .
#
# İki aşama var. builder paketleri kurar ve uygulamayı derler. Son imaja yalnızca Next'in
# "standalone" çıktısı, yani uygulamanın çalışmak için ihtiyaç duyduğu dosyalar kopyalanır.
# Derleme hiçbir ayar ya da sır istemez, hepsi konteyner açılırken okunur.
# Node sürümü tam yazılır, yeni sürümleri Dependabot takip eder.

FROM node:26.15.1-slim AS builder
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1 \
    NEXT_STANDALONE=1

# Önce yalnızca paketler kurulur. Kod değişip paketler değişmediğinde Docker bu katmanı
# önbellekten alır. Yeni bir workspace eklenince onun satırı buraya da yazılır.
COPY package.json package-lock.json .npmrc ./
COPY apps/web/package.json apps/web/
COPY apps/admin/package.json apps/admin/
COPY packages/api-client/package.json packages/api-client/
COPY packages/bff/package.json packages/bff/
COPY packages/markdown/package.json packages/markdown/
COPY packages/ui/package.json packages/ui/
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund

COPY tsconfig.base.json ./
COPY packages packages
COPY apps/admin apps/admin
RUN npm run build -w @codit/admin


FROM node:26.15.1-slim

# Debian'ın güvenlik düzeltmeleri, imaj yeniden yayımlanmadan önce de alınsın.
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*

# Çalışan uygulama paket kurmaz. Kurulum araçları saldırganın işini kolaylaştırır ve kendi
# açıklarını getirir.
RUN rm -rf /usr/local/lib/node_modules /usr/local/bin/npm /usr/local/bin/npx \
    /usr/local/bin/corepack /usr/local/bin/yarn* /opt/yarn*

# Uygulama root olarak çalışmaz ve kendi dosyalarını değiştiremez.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home app

COPY --from=builder /app/apps/admin/.next/standalone /app
# Next bu klasörü standalone çıktısına koymaz. Eksik kalırsa sayfalar açılır ama biçimsiz gelir.
COPY --from=builder /app/apps/admin/.next/static /app/apps/admin/.next/static

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3002
WORKDIR /app/apps/admin
USER app
EXPOSE 3002

# İmajda curl yok, node ile soruyorum.
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD ["node", "-e", "fetch(`http://127.0.0.1:${process.env.PORT}/health`).then((r) => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]

CMD ["node", "server.js"]
