# usage servisi

Durum: tablolar kuruldu (#110). Olayları dinleyen worker aynı issue'nun ikinci parçasında gelecek. Şimdilik yalnızca `GET /health` ucu var, rapor uçları sonraki fazlarda yazılacak.

## Sorumluluk
Kullanım olaylarını toplar, maliyet ve analiz özetlerini üretir, admin raporlarını sunar. Mesaj içeriği görmez.

## Sahip olduğu veri
ham kullanım kayıtları, günlük özetler, işlenmiş olaylar. Ayrıntılar: [SCHEMA.md](SCHEMA.md)

## Yayınladığı olaylar
yok, sadece dinler

## Dinlediği olaylar
message.completed, message.failed, media.completed, media.failed, user.deleted

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.

## Çalıştırma

Kökte bir kez `uv sync --all-packages` çalıştırılır. Servis şu komutla açılır:

```
uv run uvicorn usage_service.main:app --reload
```

Sonra `http://127.0.0.1:8000/health` adresi `{"status": "ok"}` döner. Testler kökte `uv run pytest` ile çalışır.

## Veritabanı ve migration

usage kendi `usage` veritabanına `USAGE_DATABASE_URL` adresiyle bağlanır. Örneği kökteki `.env.example` dosyasında. Ayar `usage_service/config.py` içindeki `UsageSettings` sınıfında.

Tablolar `usage_service/adapters/tables.py` dosyasında tanımlanır, migration dosyaları `migrations/versions/` klasöründe durur. Üç tablo var: ham kayıtlar, günlük özet ve işlenmiş olaylar. Kuralları [SCHEMA.md](SCHEMA.md)'de yazıyor, `tests/test_tables.py` onları gerçek PostgreSQL'de deniyor. Komutlar ve kurallar chat'tekiyle aynı ([services/chat/README.md](../chat/README.md), "Veritabanı ve migration"), yalnızca yol değişir:

```
uv run alembic -c services/usage/pyproject.toml upgrade head
```

Servisi `docker compose` ile açınca bu komutu elle çalıştırmam gerekmez. Compose'daki `usage-migrate` adımı aynı komutu servisin imajıyla çalıştırır ve servis bu adım bitince açılır (`infra/README.md`, "Traefik" bölümü).

`tests/test_migrations.py` migration'ları boş bir veritabanına uygular, geri alır, yeniden uygular ve sonucu `tables.py` ile karşılaştırır.

## Docker

İmaj repo kökünden derlenir:

```
docker build -f services/usage/Dockerfile -t codit-usage .
```

İmaja yalnızca usage'ın ve `codit_platform`'un bağımlılıkları girer. Servis `app` kullanıcısıyla çalışır, Docker sağlığı `/health`'ten kontrol eder. CI her PR'da imajı derleyip `/health`'i dener. Compose'da `apps` profiliyle açılır. Traefik'te yolu yok, servis dışarıdan çağrılmıyor. Admin raporlarının uçları yazılınca yolu da eklenecek.

## Import kuralları

Bu klasördeki `ruff.toml` dosyası diğer servislerin paketlerini yasaklar. Katmanların kuralları `usage_service/<katman>/ruff.toml` dosyalarındadır. Alt klasördeki `ruff.toml` üstteki yasak listesini devralmadığı için diğer servislerin yasağı her katman dosyasında tekrar yazılıdır.
