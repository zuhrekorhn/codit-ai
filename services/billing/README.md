# billing servisi

Durum: veritabanı tasarımı [SCHEMA.md](SCHEMA.md) dosyasında, HTTP sözleşmesi `contracts/openapi/billing.yaml` dosyasında. Servis açılıyor ve defter tabloları hazır (#457). Kredi uçlarını yazıyorum (#316).

## Sorumluluk
Kredi defteri, rezerv ve kesinleştirme, günlük harcama freni, abonelik ve paketler, ödeme, e-Arşiv fatura.

## Sahip olduğu veri
defter kayıtları, rezervler, günlük harcama sayaçları ve sınırları, abonelikler, ödemeler, faturalar

## Yayınladığı olaylar
şimdilik yok (planlanan: credit.settled, payment.succeeded)

## Dinlediği olaylar
message.completed, message.failed, media.completed, media.failed, user.deleted

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.
