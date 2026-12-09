# Olaylar (events)

Servisler arası asenkron iletişimin sözleşmeleri. Olaylar RabbitMQ ile taşınır (ADR 0003). Şemalar JSON Schema (2020-12) biçimindedir. Kod değişmeden önce burası güncellenir.

## Zarf ve içerik

Her olay iki kısımdan oluşur:

- **Zarf** ([envelope.schema.json](envelope.schema.json)): her olayda aynıdır. `event_id`, `event_type`, `event_version`, `occurred_at`, `producer`, `trace_id`.
- **İçerik** (`payload`): olaya özeldir. Her olayın kendi dosyasında tanımlıdır.

Örnek:

```json
{
  "event_id": "5b1e…",
  "event_type": "user.registered",
  "event_version": 1,
  "occurred_at": "2026-12-08T07:02:00Z",
  "producer": "account",
  "trace_id": "4bf92f…",
  "payload": {
    "user_id": "u-11…",
    "workspace_id": "w-A…",
    "trial_session_id": "t-1…"
  }
}
```

## Olay listesi

| Olay | Yayınlayan | Dinleyenler | Dosya |
| --- | --- | --- | --- |
| `user.registered` | account | chat | [user.registered.v1.json](user.registered.v1.json) |
| `user.deleted` | account | chat, billing, usage, media-jobs | [user.deleted.v1.json](user.deleted.v1.json) |
| `message.completed` | chat | billing, usage | [message.completed.v1.json](message.completed.v1.json) |
| `message.failed` | chat | billing, usage | [message.failed.v1.json](message.failed.v1.json) |
| `media.completed` | media-jobs | chat, billing, usage | [media.completed.v1.json](media.completed.v1.json) |
| `media.failed` | media-jobs | chat, billing, usage | [media.failed.v1.json](media.failed.v1.json) |

### Planlanan, henüz dinleyeni olmayanlar

Şu olaylar ilk mimaride yazılmıştı ama şu an hiçbir servis bunlara ihtiyaç duymuyor. Dinleyen bir servis çıktığında şemaları yazılır ve yukarıdaki listeye taşınır:

`consent.changed`, `model.added`, `model.deactivated`, `model.price_changed`, `credit.settled`, `payment.succeeded`.

## Kurallar

- Olay adı `<konu>.<geçmiş zaman fiili>` biçimindedir: `message.completed`, `user.deleted`.
- Olay bir **haberdir**, emir değildir. "Bu oldu" der; dinleyenin ne yapacağını söylemez. Örneğin `user.deleted` neyin silineceğini söylemez, her servis kendi kuralını uygular.
- Mesaj içeriği, sohbet başlığı ve istek metni hiçbir olaya yazılmaz.
- Para tam sayıdır: USD mikro-cent.
- Yayınlayan servis olayı outbox deseniyle gönderir. Dinleyen servis `event_id`'yi `tbl_processed_events` tablosuna yazar; tekrar gelen olayı yok sayar.
- İşlenemeyen olay ölü mektup kuyruğuna düşer (ADR 0003).

## Sürümler

- Dosya adı sürümü taşır: `message.completed.v1.json`.
- Alan **eklemek** geriye uyumludur: aynı sürümde yapılabilir. Dinleyenler bilmedikleri alanı yok sayar.
- Şemalar dinleyen tarafta esnektir: şemada olmayan bir alan olayı geçersiz yapmaz, dinleyen onu yok sayar. Bu yüzden şemalarda `additionalProperties: false` kullanılmaz.
- Sıkı kontrol yayınlayan taraftadır: yayınlayan servis, testinde ürettiği olayın şemada tanımlı olmayan bir alan içermediğini ayrıca kontrol eder. Yazım hataları (`modle_id` gibi) böylece yayınlanmadan yakalanır.
- Alan **silmek, adını ya da türünü değiştirmek** geriye uyumsuzdur: yeni sürüm dosyası açılır (`v2`). Yayınlayan bir süre iki sürümü birlikte gönderir, tüm dinleyenler geçince eski sürüm kaldırılır.
