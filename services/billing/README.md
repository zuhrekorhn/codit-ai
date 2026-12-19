# billing servisi

Durum: veritabanı tasarımı [SCHEMA.md](SCHEMA.md) dosyasında, HTTP sözleşmesi `contracts/openapi/billing.yaml` dosyasında. Defter tabloları ve kredi uçları hazır (#316): bakiye, hareket listesi, elle kredi verme, geri alma ve denetim kaydı. Servisler mesajdan önce krediden yer ayırabiliyor (#467) ve modele gidilmediyse onu geri verebiliyor (#468). `billing-worker` süresi dolan rezervleri ve kredileri her saat kapatıyor (#469). Biten cevabın maliyetini krediden düşen kod hazır (#472), `billing-worker` de `billing.events` kuyruğunu dinliyor (#473). Hesap silinince çalışma alanını kapatıyor ve kredi notlarını siliyor. `chat` modele gitmeden önce buradan kredi ayırıyor (#479).

## Sorumluluk
Kredi defteri, rezerv ve kesinleştirme, günlük harcama freni, abonelik ve paketler, ödeme, e-Arşiv fatura.

## Sahip olduğu veri
defter kayıtları, rezervler, günlük harcama sayaçları ve sınırları, abonelikler, ödemeler, faturalar

## Yayınladığı olaylar
şimdilik yok (planlanan: credit.settled, payment.succeeded)

## Dinlediği olaylar
message.completed, message.failed, media.completed, media.failed, user.deleted

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.
