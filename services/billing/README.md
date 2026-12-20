# billing servisi

Durum: veritabanı tasarımı [SCHEMA.md](SCHEMA.md) dosyasında, HTTP sözleşmesi `contracts/openapi/billing.yaml` dosyasında. Defter tabloları ve kredi uçları hazır (#316): bakiye, hareket listesi, elle kredi verme, geri alma ve denetim kaydı. Servisler mesajdan önce krediden yer ayırabiliyor (#467) ve modele gidilmediyse onu geri verebiliyor (#468). `billing-worker` süresi dolan rezervleri ve kredileri her saat kapatıyor (#469). Biten cevabın maliyetini krediden düşen kod hazır (#472), `billing-worker` de `billing.events` kuyruğunu dinliyor (#473). Hesap silinince çalışma alanını kapatıyor ve kredi notlarını siliyor. `chat` modele gitmeden önce buradan kredi ayırıyor (#479). Her işin tutarı günün harcama sayacına da yazılıyor (#486). Sınır dolunca yeni işe yer ayırmıyor (#487). Yönetici sınırları ve bugünün durumunu `/v1/admin/billing/spending-limits` ucundan okuyor ve değiştiriyor (#488).

## Sorumluluk
Kredi defteri, rezerv ve kesinleştirme, günlük harcama freni, abonelik ve paketler, ödeme, e-Arşiv fatura.

## Sahip olduğu veri
defter kayıtları, rezervler, günlük harcama sayaçları ve sınırları, abonelikler, ödemeler, faturalar

## Yayınladığı olaylar
şimdilik yok (planlanan: credit.settled, payment.succeeded)

## Dinlediği olaylar
message.completed, message.failed, media.completed, media.failed, user.deleted

## Fren ne zaman erken dolar

`billing-worker` kapalıyken biten cevapların gerçek tutarı gelmez. O cevaplar günlük sayaçta tahminleriyle durur, tahmin de gerçek tutardan çok büyüktür. Bu yüzden fren erken dolar, ama sınır aşılmaz. Worker açılınca bekleyen olayları işler ve sayaç kendiliğinden düzelir. Bunu sahte modelle denedim (#490).

LiteLLM'in kendi sahte modelleri (`fake-chat`, `fake-detailed`) kullanım sayısı göndermez. Onların cevapları da frende tahminleriyle sayılır. Bu yüzden sahte modelle yapılan denemelerde sayaç hızlı dolar.

## Günün sayacını yeniden kurma

`tbl_daily_spending`, `tbl_spendings`'teki işlerin toplamıdır. Log'da `billing.spending_counter_drifted` görürsem ya da servisi sayacı bilmeyen eski bir sürüme döndürüp geri aldıysam sayaç kaymış demektir. Önce servisi durduruyorum, yoksa sayım sürerken yeni iş yazılır:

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
WHERE status <> 'cancelled' AND day >= (now() AT TIME ZONE 'Europe/Istanbul')::date - 6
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
