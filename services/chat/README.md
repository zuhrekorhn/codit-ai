# chat servisi

Durum: kod iskeleti kuruldu (#30). Şimdilik yalnızca `GET /health` ucu var, sohbet ve mesaj uçları Faz 3'te gelecek.

## Sorumluluk
Sohbet ve mesajlar, kredi rezervi isteme, model servisine istek, streaming (SSE).

## Sahip olduğu veri
sohbetler, mesajlar, mesaj içerikleri (şifreli), outbox, işlenmiş olaylar. Ayrıntılar: [SCHEMA.md](SCHEMA.md)

## Yayınladığı olaylar
message.completed, message.failed

## Dinlediği olaylar
user.registered (anonim sohbeti yeni hesaba bağlamak için), media.completed ve media.failed (görsel ve video cevabını mesaja bağlamak için), user.deleted (sohbetleri silmek için)

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.

## Çalıştırma

Kökte bir kez `uv sync --all-packages` çalıştırılır. Servis şu komutla açılır:

```
uv run uvicorn chat_service.main:app --reload
```

Sonra `http://127.0.0.1:8000/health` adresi `{"status": "ok"}` döner. Testler kökte `uv run pytest` ile çalışır.

## Docker

İmaj repo kökünden derlenir, çünkü `uv.lock` ve `libs/platform` kökte duruyor:

```
docker build -f services/chat/Dockerfile -t codit-chat .
docker run --rm -p 8000:8000 codit-chat
```

İmaja yalnızca chat'in ve `codit_platform`'un bağımlılıkları girer. Testler, geliştirme araçları ve uv girmez. Servis root olarak değil, `app` kullanıcısıyla çalışır. Docker sağlığı `/health`'ten kontrol eder. CI her PR'da imajı derleyip `/health`'i dener.

## Import kuralları

Bu klasördeki `ruff.toml` dosyası diğer servislerin paketlerini yasaklar. Katmanların kuralları `chat_service/<katman>/ruff.toml` dosyalarındadır. Alt klasördeki `ruff.toml`, üstteki yasak listesini devralmaz, onun yerine geçer. Bu yüzden diğer servislerin yasağı her katman dosyasında tekrar yazılıdır. Yeni bir yasak eklerken bütün dosyalara eklenmesi gerekir.
