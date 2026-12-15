# 0007 — Python monorepo düzeni: tek uv workspace

Durum: Kabul edildi · Tarih: 2026-12-09

Not: Buradaki "workspace" uv'nin paket yönetimi özelliğidir, kullanıcıların çalışma alanıyla (`workspace_id`, ADR 0005) ilgisi yoktur.

## Bağlam
Kod tek repoda (monorepo) duruyor. Altı servis `services/` altında, ortak altyapı kodu `libs/platform` içinde. Her servisin kendi `pyproject.toml` dosyası olacak. Bağımlılık sürümlerini nasıl kilitleyeceğime karar vermem gerekiyordu, iki seçeneği karşılaştırdım:

- Tek uv workspace: bütün servisler ve `libs/platform` tek bir kilit dosyasını (`uv.lock`) paylaşır. Bir kütüphanenin her yerde aynı sürümü kullanılır.
- Servis başına ayrı ortam: her servisin kendi kilit dosyası olur, servisler farklı sürümler kullanabilir.

Projenin tek geliştiricisi benim. Mikroservislerin bağımsızlığı (ADR 0001) ayrı süreç, ayrı veritabanı ve ayrı deploy demek. Bu çalışma anıyla ilgili ve iki seçenekte de korunuyor.

## Karar
Tek uv workspace'i seçtim.

- Workspace repo kökünde duruyor, üyeleri `services/*` ve `libs/platform`.
- `libs/platform`'u servislere workspace bağımlılığı olarak ekliyorum.
- Tek bir `uv.lock` dosyası var ve repoya giriyor.

Kararı koruyan kurallar:

- Bir servis başka bir servisin kodunu içe aktarmaz (`import`), yalnızca `libs/platform` ve dış kütüphaneleri kullanır. Bu kuralı ruff denetliyor, CI'da da çalışıyor.
- Her servisin Docker imajına yalnızca o servisin bağımlılıkları kurulur (`uv sync --frozen --package <servis> --no-dev`).
- `libs/platform`'a iş kuralı girmez (bkz. `docs/CONTRIBUTING.md`).

## Sonuçlar
- Artı: Tek kurulum komutu, tek güncelleme ve tek Dependabot akışı yetiyor. `libs/platform`'u servisler arasında sürüm uyumsuzluğu olmadan paylaşıyorum.
- Artı: Kararı geri almak ucuz. Bir servisi workspace'ten çıkarıp kendi ortamına alabilirim.
- Eksi: Bir kütüphane güncellemesi bütün servisleri birlikte etkiliyor, servisler farklı sürüm kullanamıyor.
- Eksi: Kod yan yana durduğu için bir servisin diğerini içe aktarması kolaylaşıyor. Yukarıdaki lint kuralı bunu engelliyor.

## Ne zaman yeniden değerlendirilir
Şu durumlardan biri olursa karara yeniden bakacağım:

- Ekibe geliştirici katılır ve servisler farklı kişilere dağılır.
- Bir servis, diğerleriyle çakışan bir kütüphane sürümüne gerçekten ihtiyaç duyar (olası adaylar `model` ve `media-jobs`).
- CI süresi iş akışını yavaşlatacak kadar uzar.
