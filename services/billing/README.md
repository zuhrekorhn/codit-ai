# billing servisi

Durum: veritabanı tasarımı [SCHEMA.md](SCHEMA.md) dosyasında, HTTP sözleşmesi `contracts/openapi/billing.yaml` dosyasında. Defter tabloları ve kredi uçları hazır (#316): bakiye, hareket listesi, elle kredi verme, geri alma ve denetim kaydı. Servisler mesajdan önce krediden yer ayırabiliyor (#467) ve modele gidilmediyse onu geri verebiliyor (#468). `billing-worker` süresi dolan rezervleri ve kredileri her saat kapatıyor (#469). Biten cevabın maliyetini krediden düşen kod hazır (#472), `billing-worker` de `billing.events` kuyruğunu dinliyor (#473). Hesap silinince çalışma alanını kapatıyor ve kredi notlarını siliyor. `chat` modele gitmeden önce buradan kredi ayırıyor (#479). Her işin tutarı günün harcama sayacına da yazılıyor (#486). Sınır dolunca yeni işe yer ayırmıyor (#487). Defteri saatte bir kontrol ediyor (#524). Yönetici sınırları ve bugünün durumunu `/v1/admin/billing/spending-limits` ucundan okuyor ve değiştiriyor (#488). Hoş geldin kredisini `/v1/admin/billing/welcome-credit` ucundan açıp kapatıyor ve miktarını değiştiriyor (#953). 1 doların ekranda kaç kredi göründüğünü `/v1/admin/billing/credit-rate` ucundan değiştiriyor (#958). Aylık planları `/v1/admin/billing/plans` ucundan, ek paketleri `/v1/admin/billing/credit-packs` ucundan yönetiyor (#963, #964). Satış ve abonelik henüz yok. Kredi oranı deftere ve hesaplara dokunmaz, yalnızca ekrandaki sayıyı değiştirir. Kredi kapatıldıktan sonra servis bu ayarı bilmeyen eski bir sürüme döndürülürse yeni üyeler yeniden 500 kredi alır. media-jobs görselin yaklaşık kredisini göstermek için bir tutarı `/internal/quotes` ucuyla krediye çeviriyor (#633). Uç hiçbir şey yazmıyor ve kesinleştirmedeki gibi yukarı yuvarlıyor.

## Sorumluluk
Kredi defteri, rezerv ve kesinleştirme, günlük harcama freni, abonelik ve paketler, ödeme, e-Arşiv fatura.

## Sahip olduğu veri
defter kayıtları, rezervler, günlük harcama sayaçları ve sınırları, abonelikler, ödemeler, faturalar

## Yayınladığı olaylar
şimdilik yok (planlanan: credit.settled, payment.succeeded)

## Dinlediği olaylar
message.completed, message.failed, media.completed, media.failed, model.tried, user.deleted

## Fren ne zaman erken dolar

`billing-worker` kapalıyken biten cevapların gerçek tutarı gelmez. O cevaplar günlük sayaçta tahminleriyle durur, tahmin de gerçek tutardan çok büyüktür. Bu yüzden fren erken dolar, ama sınır aşılmaz. Worker açılınca bekleyen olayları işler ve sayaç kendiliğinden düzelir. Bunu sahte modelle denedim (#490).

LiteLLM'in kendi sahte modelleri (`fake-chat`, `fake-detailed`) kullanım sayısı göndermez. Onların cevapları da frende tahminleriyle sayılır. Bu yüzden sahte modelle yapılan denemelerde sayaç hızlı dolar.

## Defter kontrolü

Krediler olaylarla kesinleşiyor. Bir olay kaybolursa defter sessizce kayar. `billing-worker` bu yüzden saatte bir defteri okur ve dört şey arar. Hiçbir şeyi kendisi düzeltmez. Bulduğunu `billing.ledger_finding` olayıyla log'a, sayısını da `codit_billing_ledger_findings` ölçümüne yazar. Log'da en çok 20 kaydın kimliği ve tutarı olur. İlk kontrol worker açıldıktan 15 dakika sonra çalışır, çünkü önce bekleyen olaylar işlenmeli.

| Bulgu | Anlamı | Ne yaparım |
|---|---|---|
| `negative_grant` | Bir kredi girişinden, içindekinden fazla kredi düşmüş. | Kodda hata var demektir. Girişin hareketlerine bakarım. |
| `reservation_mismatch` | Rezervde yazan tutar, krediden düşen toplamla aynı değil. | Kodda hata var demektir. Rezervin hareketlerine bakarım. |
| `missing_result` | Süresi dolalı 2 saati geçen bir işin sonucu hiç gelmemiş. | Aşağıdaki adımlarla elle kapatırım. |
| `counter_drift` | Günün sayacı, o günün işlerinin toplamından farklı. | [Sayacı yeniden kurarım](#günün-sayacını-yeniden-kurma). |

`missing_result` her zaman hata değildir. `chat` cevabı kaydetmeden çökerse ya da iptali bana iletemezse iş açık kalır. İş 7 gün sonra silinene kadar her saat yeniden yazılır.

### Sonucu gelmeyen işi kapatma

Log'da `source` ile kimlik yazar. `chat`'te kimlik cevabın mesaj kimliğidir, `media`'da görsel işinin kimliğidir. Gerçek harcamayı yanlışlıkla silmemek için önce işi yapan servise bakarım. Aşağıdaki adımlar `chat` içindir. `usage`'da kayıt olmaması yeterli değildir, çünkü aynı olay ona da gitmemiş olabilir.

```sql
-- chat veritabanında
SELECT status FROM tbl_messages WHERE id = 'KIMLIK';
SELECT event_type, published_at FROM tbl_outbox WHERE payload->>'message_id' = 'KIMLIK';
```

1. Olay `billing.events.dlq` kuyruğunda duruyorsa onu geri taşırım (`infra/README.md`).
2. Olay kuyrukta yok ama `tbl_outbox`'ta duruyorsa yeniden göndertirim: `UPDATE tbl_outbox SET published_at = NULL, next_attempt_at = now() WHERE payload->>'message_id' = 'KIMLIK';`. Aynı kimlikle gittiği için onu daha önce işleyen servis ikinci kez saymaz. Gönderilmiş olay 7 gün saklanır.
3. Mesaj hâlâ `pending` ya da `streaming` ise dokunmam. `chat`'in bekçisi onu kapatır.
4. `chat`'te ne mesaj ne olay varsa modele gidilmemiştir. O zaman işi iptal ederim:

```
docker compose exec billing-worker python -c "import asyncio, uuid; from codit_platform.db import create_engine; from billing_service.adapters.reservations import SqlReservations; from billing_service.config import BillingWorkerSettings; asyncio.run(SqlReservations(create_engine(BillingWorkerSettings().database_url.get_secret_value())).cancel('chat', uuid.UUID('KIMLIK')))"
```

`media` işinde `media-jobs` veritabanına bakarım. İşin durumu `completed` ya da `failed` ise olayı yukarıdaki gibi geri taşırım ya da `tbl_outbox`'tan yeniden göndertirim (`payload->>'job_id'`). İş hâlâ `running` ise dokunmam, media-jobs'un süpürgesi onu kapatır. İş hiç yoksa aynı komutu `'chat'` yerine `'media'` ile çalıştırırım.

```sql
-- media-jobs veritabanında
SELECT status, error_code FROM tbl_media_jobs WHERE id = 'KIMLIK';
SELECT event_type, published_at FROM tbl_outbox WHERE payload->>'job_id' = 'KIMLIK';
```

İptali SQL ile yazmam. Bu komut alanın kilidini alır, yalnızca açık işi kapatır ve sayacı aynı anda düzeltir. İki kez çalışması zarar vermez.

### Kontrolün göremedikleri

- `chat`'in yanlış ya da eksik hesapladığı tutarı göremez. İki servis de aynı sayıyı alır. Bunu ancak sağlayıcının faturası gösterir.
- Modele gidildiği halde yanlışlıkla iptal edilen ve olayı da çıkmayan iş hiçbir kontrole girmez.
- Hiç yazılmamış ya da yanlış yazılmış bir kredi girişini göremez. Kontrol yalnızca düşüşlere bakar.
- Kaybolan `user.deleted` ve `model.tried` olaylarının tek izi ölü mektup kuyruğunun boyudur.

## Günün sayacını yeniden kurma

`tbl_daily_spending`, `tbl_spendings`'teki işlerin toplamıdır. Log'da `billing.spending_counter_drifted` ya da `counter_drift` bulgusunu görürsem ya da servisi sayacı bilmeyen eski bir sürüme döndürüp geri aldıysam sayaç kaymış demektir. Önce servisi durduruyorum, yoksa sayım sürerken yeni iş yazılır:

```
docker compose --profile apps stop billing billing-worker
```

Sonra sayacı işlerden yeniden hesaplıyorum. Sorgu yalnızca son altı günü ve bugünü yazar. Daha eski günlerin işleri silinmeye başladığı için onların toplamı eksik çıkardı.

```sql
INSERT INTO tbl_daily_spending AS d
    (day, total_spent_cost, total_reserved_cost, free_spent_cost, free_reserved_cost, free_guest_spent_cost)
SELECT day,
       coalesce(sum(counted_cost) FILTER (WHERE status = 'reported'), 0),
       coalesce(sum(estimated_cost) FILTER (WHERE status = 'open'), 0),
       coalesce(sum(counted_cost) FILTER (WHERE status = 'reported' AND is_free), 0),
       coalesce(sum(estimated_cost) FILTER (WHERE status = 'open' AND is_free), 0),
       coalesce(sum(counted_cost) FILTER (WHERE status = 'reported' AND trial_session_id IS NOT NULL), 0)
FROM tbl_spendings
WHERE day >= (now() AT TIME ZONE 'Europe/Istanbul')::date - 6
GROUP BY day
ON CONFLICT (day) DO UPDATE SET
    total_spent_cost = excluded.total_spent_cost,
    total_reserved_cost = excluded.total_reserved_cost,
    free_spent_cost = excluded.free_spent_cost,
    free_reserved_cost = excluded.free_reserved_cost,
    free_guest_spent_cost = excluded.free_guest_spent_cost;
```

Bitince `docker compose --profile apps up -d --wait billing billing-worker` ile açıyorum.

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.
