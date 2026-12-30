# account servisi

Durum: `POST /v1/me` ve `GET /v1/me` çalışıyor (#102). İlk girişte profil ve kişisel çalışma alanı açılıyor. Kullanıcının `uid` ve `wids` kimlikleri Keycloak'a yazılıyor, kullanıcı token'ını yenileyince diğer servisler onu bu kimliklerle tanıyor. Keycloak'a yazılamazsa profil açık kalır, uç `503` döner ve sonraki çağrı yeniden dener. `/v1/me/consents` uçları onayları okuyor ve kaydediyor, `DELETE /v1/me` hesabı siliyor. `claimed_trial_session_id` şimdilik hep `null` döner, çünkü misafir oturumu Faz 5'te eklenecek.

`GET` ve `POST /v1/me/consents` onayları okuyor ve kaydediyor (#193). Her karar `tbl_consents`'e yeni bir satır yazıyor. Zorunlu onayı eksik olan kullanıcının profilindeki `consents_required` dolu geliyor. Verilen zorunlu onaylar Keycloak'ta kullanıcının `consents` özelliğine de yazılıyor ve token'la taşınıyor (#195). Kullanıcı üye olurken işaretlediği onayları ilk girişte `POST /v1/me` Keycloak'tan okuyup kaydediyor (#286). Keycloak'a yazılamazsa onay kayıtlı kalır, uç `503` döner ve `POST /v1/me` yeniden dener.

`DELETE /v1/me` hesabı siliyor (#199). Kullanıcı son 5 dakika içinde parolasını girmemişse `401 reauth_required` alıyor. Silme zamanı ve `user.deleted` olayı aynı transaction'da yazılıyor. Sonra Keycloak'taki kayıt kapatılıyor ve açık oturumlar sonlanıyor. Keycloak cevap vermezse hesap yine silinmiş sayılır, girişi `account-worker` kapatır. Girişin ne zaman yapıldığını token'daki `auth_time` söylüyor. Keycloak onu yalnızca tarayıcıdan girişte yazdığı için `scripts/keycloak_token.py` ile alınan token'la hesap silinemez.

`/v1/admin/users` uçları paneldeki üye listesini veriyor (#497). Yalnızca yönetici okuyabiliyor. Listede kimliği silinmiş hesaplar yok. O hesaplar kimlikleriyle sorulunca "Silinmiş kullanıcı" adıyla dönüyor, çünkü kredi kayıtları duruyor ve panel onların sahibini göstermeli.

Üyenin e-postasını her istekte Keycloak'tan okuyorum, kopyasını tutmuyorum (#498). Sayfadaki bütün üyeler tek istekte geliyor. Arama ada, e-postaya, kullanıcı kimliğine ve çalışma alanı kimliğine bakıyor. Adlar veritabanında aranıyor ve `İ`, `I`, `ı`, `i` aynı harf sayılıyor. Keycloak 2,5 saniyede cevap vermezse liste e-postasız dönüyor ve arama yalnızca ada bakıyor. Hesabını silen kişinin e-postası gösterilmiyor. `GET /v1/admin/account/workspaces` çalışma alanlarının sahiplerini veriyor (#499). Panel kredi işlemlerinin yanına üyenin adını bununla yazacak. Misafirin yazma ayarı ve günlük sınırları `tbl_trial_settings` tablosunda duruyor, `GET` ve `PUT /v1/admin/account/trial-settings` onları okuyup değiştiriyor (#1034). Üyeliğin kime açık olduğu `tbl_signup_settings` tablosunda. `POST /v1/me` yeni bir profil açmadan önce bu kurala bakıyor, kişi üye olamıyorsa `403 signup_not_allowed` dönüyor (#1037).

`GET /v1/admin/account/admins` panelin yöneticilerini listeliyor (#1073). Rol yalnızca Keycloak'ta durduğu için liste her istekte oradan okunuyor, bunun için `account-service` istemcisinin `view-realm` yetkisi var. Keycloak cevap vermezse eksik bir liste yerine `503` dönüyor.

`POST /v1/admin/account/admins` bir üyeyi e-postasıyla yönetici yapıyor (#1076). Kişi siteye girmiş, e-postasını doğrulamış ve engelsiz olmalı. Rol verilmeden önce parolasını siliyor, oturumlarını kapatıyor ve telefonlarını siliyorum, sıranın nedeni ADR 0012'de. Zaten yönetici olan kişide hiçbir şey değişmiyor. `POST /v1/admin/account/admins/{user_id}/phone-reset` telefonunu kaybeden yöneticide aynı üç adımı yapıyor, kişi yönetici kalıyor.

`DELETE /v1/admin/account/admins/{user_id}` bir yöneticinin yetkisini kaldırıyor ve oturumlarını kapatıyor, site üyeliği sürüyor (#1075). Kimse kendi yetkisini kaldıramıyor. Aynı anda yalnızca bir yönetici işlemi yürüyor, ikincisi beklemeden `409 admin_change_in_progress` alıyor. İşlem geçmişine Keycloak'a yazmadan önce kaydediyorum (ADR 0008). Keycloak hata verirse sonucu yeniden okuyorum. Yetki alınamadıysa ya da sonuç okunamadıysa ikinci bir satır (`user.admin_change_failed`) bunu söylüyor.

`PUT /v1/admin/users/{user_id}/block` üyeyi engelliyor, `DELETE` engelini kaldırıyor (#974). Engellenen üye giriş yapamıyor ve açık oturumları kapanıyor, verileri ve kredisi yerinde kalıyor. Keycloak o an cevap vermezse engel kayıtlı kalıyor ve `account-worker` onu sonra işliyor. Yönetici engellenemiyor, önce yetkisinin kaldırılması gerekiyor. İsteği yapanın hâlâ yönetici olduğuna da token'dan değil Keycloak'tan bakıyorum (#1074). Keycloak cevap vermezse ikisine de bakamıyorum ve engel yine kaydediliyor. Kim, kimi, ne zaman ve hangi nedenle engelledi `GET /v1/admin/account/audit-logs` ucunda görünüyor.

## Sorumluluk
Profil, çalışma alanları ve üyelikleri, KVKK onay kayıtları, ücretsiz deneme hakkı, anonim sohbetin kayıt sonrası hesaba bağlanması.

## Sahip olduğu veri
profiller, çalışma alanları, üyelikler, onaylar, deneme oturumları. Ayrıntılar: [SCHEMA.md](SCHEMA.md)

E-posta, parola ve roller Keycloak'ta durur. Bu servis e-postanın kopyasını tutmaz; gerektiğinde token'dan ya da Keycloak'tan okur.

## Yayınladığı olaylar
user.registered, user.deleted (planlanan: consent.changed)

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.

## Çalıştırma

Kökte bir kez `uv sync --all-packages` çalıştırılır. Servis şu komutla açılır:

```
uv run uvicorn --factory account_service.main:app_from_env --reload
```

`.env`'de `ACCOUNT_DATABASE_URL`, `KEYCLOAK_URL`, `KEYCLOAK_ISSUER`, `KEYCLOAK_ACCOUNT_CLIENT_SECRET`, `REQUIRED_CONSENTS`, `OPTIONAL_CONSENTS`, `TRIAL_SIGNING_KEYS`, `TRIAL_HASH_KEY` ve `TURNSTILE_SECRET_KEY` olmalı, örnekleri `.env.example`'da. Son üçü ücretsiz deneme içindir, aşağıda anlattım. Onay ayarları kullanıcıya sorulan metinleri ve güncel sürümlerini söyler, ör. `terms:v1,privacy_notice:v1`. Zorunlu liste boşsa ya da yanlış yazılmışsa servis açılmaz. Docker'da bu iki değer `compose.yaml`'dan gelir. Windows'ta `--reload` gerekli. O olmadan uvicorn, psycopg'nin desteklemediği bir olay döngüsü açıyor ve veritabanı isteyen uçlar `500` dönüyor.

Sonra `http://127.0.0.1:8000/health` adresi `{"status": "ok"}` döner. `/ready` adresi veritabanına ulaşılıp ulaşılmadığını söyler, ulaşılamıyorsa `503` döner. Testler kökte `uv run pytest` ile çalışır.

## Veritabanı ve migration

account kendi `account` veritabanına `ACCOUNT_DATABASE_URL` adresiyle bağlanır. Örneği kökteki `.env.example` dosyasında. Ayar `account_service/config.py` içindeki `AccountSettings` sınıfında.

Tablolar `account_service/adapters/tables.py` dosyasında tanımlanır, migration dosyaları `migrations/versions/` klasöründe durur. Komutlar ve kurallar chat'tekiyle aynı ([services/chat/README.md](../chat/README.md), "Veritabanı ve migration"), yalnızca yol değişir:

```
uv run alembic -c services/account/pyproject.toml upgrade head
```

Servisi `docker compose` ile açınca bu komutu elle çalıştırmam gerekmez. Compose'daki `account-migrate` adımı aynı komutu servisin imajıyla çalıştırır ve servis bu adım bitince açılır (`infra/README.md`, "Traefik" bölümü).

`tests/test_migrations.py` migration'ları boş bir veritabanına uygular, geri alır, yeniden uygular ve sonucu `tables.py` ile karşılaştırır. `tests/test_tables.py` veritabanının bozuk kaydı reddettiğini dener, ör. aynı kişiye ikinci profil ya da ikinci kişisel alan, ya da bilinmeyen bir onay türü.

## Üye olmadan ücretsiz mesaj

Ziyaretçi `POST /v1/trial-sessions` ile bir deneme oturumu açar ve imzalı bir misafir token'ı alır. Kararların gerekçesi [ADR 0014](../../docs/adr/0014-misafir-denemesi.md)'te. Denemenin açık olup olmadığı ve günlük sınırlar veritabanında duruyor, yönetici ucundan değişiyor. Yeni bir veritabanında deneme kapalı başlıyor. Aşağıdakiler sır olduğu için ortam değişkeninde kalıyor.

| Ayar | Ne işe yarar |
| --- | --- |
| `TRIAL_SIGNING_KEYS` | Misafir token'ını imzalayan anahtar. Değiştirirken yenisini başa yazarım, eskisini 7 gün sonda bırakırım. Yoksa açık misafir sohbetleri okunamaz. |
| `TRIAL_HASH_KEY` | IP'yi ve cihaz kimliğini hash'leyen anahtar. Değişirse o günkü sayaçlar sıfırlanır. |
| `TURNSTILE_SECRET_KEY` | Cloudflare'in bot kontrolünün gizli anahtarı. `.env.example`'daki test anahtarı herkesi geçirir. |

Cloudflare'e ulaşılamazsa ya da anahtarımız yanlışsa uç `503` döner. Bu durumda ziyaretçiyi bot saymıyorum.

## Worker

account'un bir de arka plan süreci var: `account-worker`. Yedi iş yapıyor. Giden kutusundaki (`tbl_outbox`) olayları RabbitMQ'ya taşıyor. Silinmiş ama girişi kapatılamamış hesapları dakikada bir Keycloak'ta yeniden kapatmayı deniyor, kişi yöneticiyse yetkisini de alıyor. Keycloak'a işlenememiş üye engellerini de aynı sıklıkta deniyor. Silineli 25 gün olan hesabın Keycloak'taki kaydını siliyor ve buradaki adın yerine kişiyi göstermeyen bir değer yazıyor. Kayıt formunu doldurup e-postasını 7 gün içinde doğrulamayan kişinin Keycloak kaydını siliyor (#993). Üyeliğe kabul edilmeyen kişinin Keycloak kaydını da son denemesinden 7 gün sonra siliyor (#1039). Son olarak silineli 3 yıl olan hesabın bütün satırlarını ve gönderileli 7 gün olan olayları siliyor. Son dört iş saatte bir çalışıyor. Süreler [docs/DATA_RETENTION.md](../../docs/DATA_RETENTION.md) dosyasında. Gönderilmemiş olay ne kadar eski olursa olsun silinmez. Kod `account_service/worker.py` dosyasında, ayarları `config.py` içindeki `AccountWorkerSettings` sınıfında. Relay'in nasıl çalıştığı [libs/platform/README.md](../../libs/platform/README.md) dosyasının "Outbox relay" bölümünde.

Worker'ın `ACCOUNT_DATABASE_URL`, `RABBITMQ_URL`, `KEYCLOAK_URL` ve `KEYCLOAK_ACCOUNT_CLIENT_SECRET` ayarlarına ihtiyacı var. Docker'da API'yle aynı imajı kullanır, yalnızca komutu farklıdır. Yerelde şu komutla açılır:

```
uv run python -m account_service.worker
```

Açılışı, kapanışı ve hata alınca yeniden başlaması chat'in worker'ıyla aynı ([services/chat/README.md](../chat/README.md), "Worker").

## Docker

İmaj repo kökünden derlenir:

```
docker build -f services/account/Dockerfile -t codit-account .
```

İmaja yalnızca account'un ve `codit_platform`'un bağımlılıkları girer. Servis `app` kullanıcısıyla çalışır, Docker sağlığı `/health`'ten kontrol eder. CI her PR'da imajı derleyip `/health`'i dener. Compose'da `apps` profiliyle açılır. Traefik `/v1/me` ve `/v1/trial-sessions` isteklerini bu servise gönderir.

## Import kuralları

Bu klasördeki `ruff.toml` dosyası diğer servislerin paketlerini yasaklar. Katmanların kuralları `account_service/<katman>/ruff.toml` dosyalarındadır. Alt klasördeki `ruff.toml` üstteki yasak listesini devralmadığı için diğer servislerin yasağı her katman dosyasında tekrar yazılıdır.
