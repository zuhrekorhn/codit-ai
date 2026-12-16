# Çalışma kuralları

Bu belge projede nasıl çalışıldığını anlatır: mimari kurallar, servis yapısı, kod kalitesi ve git düzeni. Koda katkı veren herkes için geçerlidir.

## Proje

Codit Teknoloji için çok modelli bir AI platformu.

- Kullanıcı tek bir arayüzden konuşur. Arkada Claude, GPT, Gemini, DeepSeek (LiteLLM üzerinden) ve fal.ai (görsel/video) bulunur.
- Router her isteği iyi sonuç veren ve ucuz olan modele yönlendirir. Kullanıcı isterse modeli elle seçer.
- İlk mesaj ücretsiz, ikincisinde üyelik istenir.
- Gelir modeli: aylık abonelik (içinde aylık kredi) + ek kredi paketi.
- Tüm kullanım loglanır. Admin panelde model yönetimi, kullanım ve maliyet analizi vardır.

Ayrıntılar:

- Mimari: [ARCHITECTURE.md](ARCHITECTURE.md)
- Kararlar ve gerekçeleri: [adr/](adr/)
- Yol haritası: [ROADMAP.md](ROADMAP.md)
- Güncel durum: [STATUS.md](STATUS.md)

## Bir işe başlarken

1. `docs/STATUS.md` dosyasını oku.
2. İş bir servisi ilgilendiriyorsa o servisin `README.md` dosyasını ve ilgili `contracts/` dosyalarını oku.

## Mimari kurallar

Bu kuralları değiştirmek bir ADR gerektirir.

- Mikroservis mimarisi, 6 iş servisi: `account`, `chat`, `model`, `billing`, `usage`, `media-jobs`. Yeni servis açılmaz, servisler birleştirilmez.
- Monorepo. Backend: Python 3.12 + FastAPI, paket yönetimi `uv`. Arayüzler: Next.js + TypeScript + Tailwind + shadcn/ui.
- Her servis yalnızca kendi veritabanına erişir. Başka bir servisin tablosu okunmaz, yazılmaz.
- Senkron iletişim HTTP ile (gateway: Traefik, kimlik: Keycloak JWT). Asenkron iletişim RabbitMQ olaylarıyla.
- Olay yayınlayan servis outbox desenini kullanır: olay, iş verisiyle aynı transaction'da `outbox` tablosuna yazılır, ayrı bir süreç kuyruğa gönderir.
- Olay tüketicileri idempotent olur: işlenen `event_id`'ler saklanır, tekrar gelen olay yok sayılır.
- Sözleşme önce gelir: HTTP uçları `contracts/openapi/`, olaylar `contracts/events/` (JSON Schema) altında. Kod değişmeden önce sözleşme güncellenir.
- Sağlayıcı API key'leri yalnızca LiteLLM'de durur. Servis kodunda, repoda ve frontend'de key olmaz. Sırlar `.env` dosyasında (repoya girmez), örnekleri `.env.example` içinde.
- Para ve maliyet tam sayı (integer) tutulur, float kullanılmaz. Sütun adı birimi söyler:
  - Bize maliyet (sağlayıcıya ödenen): USD mikro-cent (`cost`).
  - Satış fiyatı (plan, paket): USD cent (`price_usd_cents`). Kullanıcıya dolar gösterilir.
  - Tahsilat ve fatura: TL kuruş, ödeme anındaki kurla. Ayrıntı ADR 0006'da (yasal teyit bekliyor).
- Kredi bir bakiye alanı değil, hareket defteridir (ledger): her hareket ayrı satır, satırlar silinmez.
- Kredi mesajdan önce rezerve edilir (HTTP, senkron), cevap bitince gerçek maliyetle kesinleştirilir ya da iptal edilir (olayla).
- Model silinmez, pasifleştirilir (`status = inactive`). Plan ve paket de silinmez (`is_active = false`). Kullanım kayıtları o anki model fiyatını kopyalar.
- Mesaj içerikleri `chat` servisinde ayrı tabloda ve şifreli tutulur. `usage` servisi içerik görmez, sadece sayıları alır.
- Kullanıcıya ait her veri bir çalışma alanına (`workspace_id`) bağlıdır. İlk sürümde her kullanıcının tek, kişisel bir çalışma alanı vardır.
- Her senkron çağrıda zaman aşımı, en fazla 2 tekrar deneme ve devre kesici (circuit breaker) olur.
- Her istek ve olay bir `trace_id` taşır (OpenTelemetry).

## Servis içi yapı

Her servis aynı düzende yazılır:

```
services/<ad>/
  <ad>_service/     # Python paketi, ör. chat_service, media_jobs_service
    api/            # sadece HTTP: isteği alır, application katmanını çağırır, cevap döner
    domain/         # iş kuralları ve varlıklar; dış dünyayı (DB, HTTP) bilmez
    application/    # kullanım senaryoları (ör. SendMessage)
    ports/          # arayüzler (typing.Protocol)
    adapters/       # arayüzlerin gerçek halleri: PostgreSQL, HTTP istemcileri, RabbitMQ
    main.py         # bağımlılıkları birbirine bağlar
  migrations/       # Alembic
  tests/
  Dockerfile
  README.md
```

- Her servisin Python paketi servisin adını taşır (`chat_service`, `account_service`). Bütün servisler tek uv workspace'te, yani tek sanal ortamda kurulu. Aynı adlı iki paket orada çakışırdı.
- mypy her workspace üyesi için ayrı çalışır (`uv run python scripts/mypy_all.py`). Her servisin aynı adlı dosyaları var (`tests/test_health.py`, `migrations/env.py`, `conftest.py`) ve tek çalıştırmada mypy bunları çakışma sayar. Betik üyeleri kökteki `pyproject.toml`'dan okur. Yeni bir servis workspace'e eklenince kendiliğinden kontrol edilir. Servis adındaki tire paket adında alt çizgi olur (`media-jobs` için `media_jobs_service`), çünkü Python paket adında tire kullanılamaz.
- Ortak altyapı kodu (log, tracing, outbox, kuyruk bağlantısı, config) `libs/platform` içindedir. Python paketinin adı `codit_platform`'dur. `platform` adı kullanılamaz, çünkü standart kütüphanedeki aynı adlı modülü gölgeler.
- Bir servis başka bir servisin paketini import edemez. Katmanlar arasında da yasak var: `domain` başka katmanı ve HTTP'yi bilmez, `application` ve `ports` `adapters`'ı import etmez, `api` `adapters`'ı doğrudan kullanmaz. `domain`, `application` ve `ports` altyapı paketlerini de (`sqlalchemy`, `httpx2`, `aio_pika`, `codit_platform` vb.) import etmez. `api` HTTP'yi bilir, ama veritabanına, kuyruğa ve başka servislere kendisi gitmez. Göreli import (`from ..adapters import x`) hiç yazılmaz. Bu kuralları ruff denetler (`TID251`, `TID252`). Yasak listeleri her servisin kendi klasöründeki `ruff.toml` dosyalarındadır. `tests/architecture/test_layer_imports.py` listeleri dener. Yeni bir bağımlılık yasak listelerine de yazılmazsa bu test kırmızı olur.
- İş kuralı `libs/platform`'a girmez ve servisler arasında paylaşılmaz.

## Arayüz yapısı

- Arayüzler `apps/` altında, ortak parçaları `packages/` altındadır. Hepsi tek npm workspace'tedir ve tek `package-lock.json` kullanır.
- Paket sürümleri `package.json`'da tam yazılır (`^` kullanılmaz). Yeni çıkan sürüm üç gün beklenir, bunu `.npmrc` uygular.
- `apps/` altındaki bir uygulama diğerinin kodunu import etmez. İkisine de gereken parça `packages/`'a taşınır.
- Arayüz servisleri `packages/api-client` ile çağırır. Türleri sözleşmeden üretilir, elle yazılmaz. Sözleşme değişince `npm run lint:openapi` ve `npm run generate:api` çalıştırılır, üretilen dosyalar aynı commit'e girer.

## Kod kalitesi

- Arayüzde bir iş `npm run lint`, `format:check`, `typecheck`, `test` ve `build` geçmeden bitmiş sayılmaz.
- `ruff`, `mypy --strict` ve `pytest` geçmeden bir iş bitmiş sayılmaz.
- SOLID prensipleri: `application` katmanı somut sınıflara değil `ports` arayüzlerine bağımlıdır.
- Bir fonksiyonun karmaşıklığı 10'u geçmez, ruff denetler (`C901`). Geçerse fonksiyon bölünür.
- Kod içindeki isimler İngilizce. Dokümanlar Türkçe.
- Veritabanı tablo adları `tbl_` önekiyle, çoğul ve `snake_case` yazılır. Aynı konudaki tablolar ortak bir kelimeyle gruplanır: `tbl_credit_grants`, `tbl_credit_transactions`.
- Bir değişiklik yaklaşık 300 satırı geçmesin. Geçecekse iş bölünür.
- Gereksiz bağımlılık eklenmez. Eklenen bağımlılığın nedeni PR'da yazılır.
- Testler, geçsin diye silinmez ya da zayıflatılmaz.
- Servis imajında düzeltmesi çıkmış yüksek ya da kritik bir güvenlik açığı varsa CI kırmızı olur. İstisna, gerekçesi ve yeniden bakılacağı tarihle `.grype.yaml` dosyasına yazılır. Ayrıntısı [infra/README.md](../infra/README.md#imajların-güvenlik-taraması) dosyasında.

## Kişisel veri

- Bir servis kullanıcıya ait veri tutan bir tablo açtığında, o tablo için `user.deleted` işleyicisini de aynı fazda yazar. Hesap silme sona bırakılmaz.
- Saklama süreleri [DATA_RETENTION.md](DATA_RETENTION.md) belgesindedir. Bir süre eklenince ya da değişince belgedeki tablo da aynı PR'da güncellenir.
- Log'a mesaj içeriği ve kişisel veri yazılmaz.
- KVKK metinleri (aydınlatma, rıza, sözleşmeler) hazır olmadan dışarıdan kullanıcı alınmaz. Metinler hazır olana kadar onay ekranı taslak metinle çalışır.

## İş takibi

- Her iş GitHub'da bir issue'dur ve "Codit AI" panosunda durur: https://github.com/users/zuhrekorhn/projects/2
- Fazlar milestone'dur. Sprintler bir haftadır, panodaki "Sprint" alanıyla atanır.
- Her fazın bir üst issue'su vardır, işler ona bağlı alt issue'lardır. Uzak fazların alt issue'ları kısa tutulur, adıma başlarken yeniden gözden geçirilir. İşlerin hangi sırayla yapılacağı [ROADMAP.md](ROADMAP.md) içindeki "Çalışma sırası" bölümündedir.
- PR açıklamasına `Closes #<issue>` yazılır; PR birleşince issue kendiliğinden kapanır. Doğrudan `main`'e giren belge commit'lerinde issue elle kapatılır.

## Git

- Yalnızca belge içeren değişiklikler (`docs/`, `contracts/`, servislerin `README.md` ve `SCHEMA.md` dosyaları) doğrudan `main`'e commit'lenebilir.
- Kod, yapılandırma ya da test içeren her değişiklik bir dalda yapılır ve PR ile `main`'e alınır; böylece CI testleri `main`'e girmeden önce çalışır. Dal adları: `feat/...`, `fix/...`, `docs/...`, `chore/...`
- Ekibe yeni geliştirici katıldığında bu ayrım yeniden değerlendirilir.
- CI (GitHub Actions) her PR'da ve `main`'e her girişte çalışır. CI kırmızıyken PR birleştirilmez. `main` için GitHub'da branch koruması şimdilik yok (karar 2026-12-10): zorunlu kontroller belge commit'lerinin doğrudan `main`'e girmesini de engellerdi, ücretsiz planda özel repoda da çalışmaz. Ekibe yeni geliştirici katıldığında ya da GitHub Pro alındığında yeniden değerlendirilir.
- Commit mesajları Conventional Commits biçiminde: `feat(chat): health ucu eklendi`
- Commit mesajlarına ve PR açıklamalarına araç imzası ya da `Co-Authored-By` satırı eklenmez.
- PR açıklaması üç soruya cevap verir: ne değişti, neden, nasıl test edildi.
- `.env` dosyası ve gerçek anahtarlar commit'lenmez.

## Bir iş bitince

1. Testleri ve lint'i çalıştır.
2. `docs/STATUS.md` dosyasını güncelle: son yapılanlar, sıradaki adım, açık sorular.
3. Mimariyi etkileyen bir şey değiştiyse `docs/ARCHITECTURE.md` dosyasını güncelle, gerekiyorsa yeni bir ADR yaz. Kullanıcının gördüğü bir akış değiştiyse `docs/AKISLAR.md` dosyasını da güncelle.
4. İlgili issue'nun kapandığını ve panoda "Done" olduğunu kontrol et.
