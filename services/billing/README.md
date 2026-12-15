# billing servisi

Durum: veritabanı tasarımı hazır ([SCHEMA.md](SCHEMA.md)), kodunu Faz 5'te yazacağım.

## Sorumluluk
Kredi defteri, rezerv ve kesinleştirme, abonelik ve paketler, ödeme, e-Arşiv fatura.

## Sahip olduğu veri
defter kayıtları, rezervler, abonelikler, ödemeler, faturalar

## Yayınladığı olaylar
şimdilik yok (planlanan: credit.settled, payment.succeeded)

## Dinlediği olaylar
message.completed, message.failed, media.completed, media.failed, user.deleted

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.
