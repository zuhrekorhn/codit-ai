# chat servisi

Durum: henüz kod yok (Faz 2–3).

## Sorumluluk
Sohbet ve mesajlar, kredi rezervi isteme, model servisine istek, streaming (SSE).

## Sahip olduğu veri
sohbetler, mesajlar, mesaj içerikleri (şifreli), outbox, işlenmiş olaylar. Ayrıntılar: [SCHEMA.md](SCHEMA.md)

## Yayınladığı olaylar
message.completed, message.failed

## Dinlediği olaylar
user.registered (anonim sohbeti yeni hesaba bağlamak için), media.completed ve media.failed (görsel ve video cevabını mesaja bağlamak için), user.deleted (sohbetleri silmek için)

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.
