# 0001 — Mikroservis mimarisi

Durum: Kabul edildi · Tarih: 2026-12-04

## Bağlam
Proje ileride Codit yazılım ekibinden başka geliştiricilerin de katılacağı büyük bir platform olacak. Başlangıçta ise tek geliştirici benim. Mikroservis servisler arası iletişim, dağıtım ve izleme gibi ek işler getiriyor, bu yüzden bu yükü baştan sınırlamam gerekiyor.

## Karar
Mikroservis mimarisini seçtim.

- İş alanına göre 6 servise böldüm: account, chat, model, billing, usage ve media-jobs.
- Bütün kod tek repoda (monorepo) duruyor, backend'de tek dil kullanıyorum.
- Hazır bileşenleri sıfırdan yazmıyorum. Model geçidi için LiteLLM, kimlik için Keycloak, gateway için Traefik kullanıyorum.
- Servisler veritabanı paylaşmaz. Cevabı beklenen işler HTTP ile, beklenmeyenler olaylarla gider. Olaylar için outbox ve idempotent tüketici kullanıyorum.
- Yeni bir servisi ancak bağımsız ölçeklenme, bağımsız yayın ya da ayrı ekip ihtiyacı doğarsa açacağım.

## Sonuçlar
- Artı: Ekip büyüdüğünde servisleri kişilere ya da ekiplere dağıtabilirim. Servisler bağımsız ölçeklenir ve yayınlanır.
- Eksi: Başlangıçta altyapı işi fazla. Servisler arası hata ayıklamak için OpenTelemetry ilk günden gerekiyor. Para akışında önce kredi ayırıp sonra kesinleştirmek gerekiyor.
