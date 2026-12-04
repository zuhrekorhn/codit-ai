# 0001 — Mikroservis mimarisi

Durum: Kabul edildi · Tarih: 2026-12-04

## Bağlam
Proje ileride Codit yazılım ekibinden başka geliştiricilerin de katılacağı büyük bir platform olacak. Ekipten Recep Bey mikroservis mimarisini önerdi. Başlangıçta tek geliştirici var; bu yüzden mikroservisin ek yükü (servisler arası iletişim, dağıtım, izleme) bilinçli olarak sınırlanmalı.

## Karar
- Mikroservis mimarisi, iş alanına göre bölünmüş 6 servis: account, chat, model, billing, usage, media-jobs.
- Tek repo (monorepo), tek backend dili.
- Hazır bileşenler sıfırdan yazılmaz: LiteLLM (model geçidi), Keycloak (kimlik), Traefik (gateway).
- Veritabanı paylaşılmaz; senkron HTTP, asenkron olaylar; outbox ve idempotent tüketici.
- Yeni servis ancak bağımsız ölçeklenme, bağımsız yayın ya da ayrı ekip ihtiyacı olduğunda açılır.

## Sonuçlar
- Artı: ekip büyüdüğünde servisler kişilere/ekiplere dağıtılabilir; servisler bağımsız ölçeklenir ve yayınlanır.
- Eksi: başlangıçta altyapı işi fazla; servisler arası hata ayıklama için OpenTelemetry ilk günden gerekli; para akışında rezerv/kesinleştir deseni gerekiyor.
