# 0007 — Python monorepo düzeni: tek uv workspace

Durum: Kabul edildi · Tarih: 2026-12-09

Not: Buradaki "workspace" uv'nin paket yönetimi özelliğidir; kullanıcıların çalışma alanıyla (`workspace_id`, ADR 0005) ilgisi yoktur.

## Bağlam
Kod tek repoda (monorepo) duruyor: altı servis `services/` altında, ortak altyapı kodu `libs/platform` içinde. Her servisin kendi `pyproject.toml` dosyası olacak. Karar verilmesi gereken şey bağımlılık sürümlerinin nasıl kilitleneceği:

- Tek uv workspace: bütün servisler ve `libs/platform` tek bir kilit dosyasını (`uv.lock`) paylaşır. Bir kütüphanenin her yerde aynı sürümü kullanılır.
- Servis başına ayrı ortam: her servisin kendi kilit dosyası olur, servisler farklı sürümler kullanabilir.

Projenin tek geliştiricisi var. Mikroservis bağımsızlığı (ayrı süreç, ayrı veritabanı, ayrı deploy; ADR 0001) çalışma anıyla ilgilidir ve iki seçenekte de korunur.

## Karar
- Repo kökünde tek bir uv workspace kurulur. Üyeleri: `services/*` ve `libs/platform`.
- `libs/platform` servislere workspace bağımlılığı olarak eklenir.
- Tek `uv.lock` dosyası vardır ve repoya girer.

Kararı koruyan kurallar:

- Bir servis başka bir servisin kodunu içe aktarmaz (`import`), yalnızca `libs/platform` ve dış kütüphaneleri kullanır. Bu kural lint ile denetlenir ve CI'da çalışır. Yöntem Faz 2'deki kurulum işinde seçilir.
- Her servisin Docker imajına yalnızca o servisin bağımlılıkları kurulur (`uv sync --frozen --package <servis> --no-dev`).
- `libs/platform`'a iş kuralı girmez (bkz. `docs/CONTRIBUTING.md`).

## Sonuçlar
- Artı: tek kurulum komutu, tek güncelleme, tek Dependabot akışı; `libs/platform` servisler arasında sürüm uyumsuzluğu olmadan paylaşılır.
- Artı: geri dönüş ucuzdur; bir servis workspace'ten çıkarılıp kendi ortamına alınabilir.
- Eksi: bir kütüphane güncellemesi bütün servisleri birlikte etkiler; servisler farklı sürüm kullanamaz.
- Eksi: kod yan yana durduğu için servisler arası içe aktarma kolaylaşır; yukarıdaki lint kuralı bunu engeller.

## Ne zaman yeniden değerlendirilir
- Ekibe geliştirici katılır ve servisler farklı kişilere dağılır.
- Bir servis, diğerleriyle çakışan bir kütüphane sürümüne gerçekten ihtiyaç duyar (olası adaylar `model` ve `media-jobs`).
- CI süresi iş akışını yavaşlatacak kadar uzar.
