# infra

Yerel geliştirme ortamının altyapı parçaları. Parçaların listesi repo kökündeki `compose.yaml` dosyasındadır. Bu klasörde onların ayar dosyaları durur (veritabanı başlangıç betikleri, kuyruk tanımları gibi).

## Profiller

Her parça bilgisayarda bellek kullanır, o yüzden yalnızca o an gerekenler açılır. Profil, bir parçanın hangi grupta olduğunu söyler.

| Profil | Parçalar | Ne zaman gerekir |
|---|---|---|
| (profilsiz) | PostgreSQL, Redis, RabbitMQ, dosya deposu (SeaweedFS) | Her zaman. Profili olmayan parça her `up` komutunda açılır. |
| `apps` | Traefik, account, account-worker, chat, chat-worker, model, model-worker, usage, usage-worker, billing, billing-worker ve migration adımları | Servisleri gateway üzerinden denerken |
| `llm` | LiteLLM ve fake-provider | Model isteği gereken işlerde. İmajı yaklaşık 4 GB. |
| `auth` | Keycloak ve Mailpit | Giriş ve token gereken işlerde |
| `obs` | otel-lgtm (Grafana, Loki, Tempo, Prometheus) | Log, ölçüm ve iz bakarken |

Şu an dosyada PostgreSQL, Redis, RabbitMQ, dosya deposu, Keycloak, LiteLLM, fake-provider, Traefik, account, account-worker, chat, chat-worker, model, model-worker, usage, usage-worker, billing ve billing-worker var.

## İlk kurulum

Parolalar repo kökündeki `.env` dosyasında durur. Bu dosya repoya girmez, her geliştirici kendisi oluşturur. Örneği `.env.example` dosyasındadır. Dosyayı `.env` adıyla kopyala ve her `degistir` değerinin yerine rastgele bir parola yaz. Parola üretmek için:

```
uv run python -c "import secrets; print(secrets.token_urlsafe(24))"
```

`.env` eksikse ya da içinde bir parola yoksa `docker compose` hangi değerin eksik olduğunu yazıp durur.

Dosya deposunun iki anahtarı (`MEDIA_JOBS_STORAGE_ACCESS_KEY`, `MEDIA_JOBS_STORAGE_SECRET_KEY`) 21 Aralık 2026'da eklendi. Daha önce oluşturulmuş bir `.env`'de bu satırlar yok. Onları `.env.example`'dan kopyala ve değerlerini aşağıdaki "Dosya deposu" bölümündeki komutla üret. Yoksa `docker compose up` eksik değeri yazıp durur.

Altı `*_APP_DB_PASSWORD` satırı da 30 Aralık 2026'da eklendi. Eski bir `.env`'e nasıl ekleneceği aşağıdaki "Az yetkili ikinci kullanıcı" bölümünde.

Altı `*_RABBITMQ_PASSWORD` satırını 31 Aralık 2026'da ekledim. Eski bir `.env`'e bu satırları `.env.example`'dan kopyala ve her birine yukarıdaki komutla ayrı bir parola üret. Kullanıcıları `docker compose up -d rabbitmq-setup` açar.

## Canlı ayarlar

Sunucuda kurulumun ve güncellemenin adımları [KURULUM.md](../docs/KURULUM.md)'de. Bu bölüm canlı ayarın yerelden neden ve nasıl farklı olduğunu anlatır.

Canlıda `compose.yaml`'ın üstüne `compose.prod.yaml` biner. İkinci dosyada yalnızca yerelden farklı olanlar yazıyor. Sunucuda `.env.production.example` dosyası `.env` adıyla kopyalanır ve boş yerleri doldurulur. Hangi dosyaların okunacağı ve hangi parçaların açılacağı da o dosyada yazdığı için komutlar yereldekiyle aynı:

```
docker compose pull      # IMAGE_TAG'deki sürümün imajlarını indirir
docker compose up -d
```

Boş bırakılan her ayar zorunludur. Biri eksikse compose adını söyler ve hiçbir şey açmaz.

| Konu | Yerelde | Canlıda |
|---|---|---|
| Servislerin imajı | Bilgisayarda derlenir | GHCR'dan hazır iner. Sürümü `IMAGE_TAG` seçer, commit'in tam numarasıdır |
| Sahte modeller, `fake-provider`, `model-seed` | Var | Yok. Modelleri ve kuralları yönetici panelden girer |
| Mailpit | Giden e-postaları yakalar | Yok, gerçek sağlayıcı kullanılır |
| Test kullanıcıları ve `codit-dev` istemcisi | Var | Yok |
| İzleme (`otel-lgtm`) | `obs` profilinde | Yok. Canlının izlemesini ayrıca kuracağım |
| Dosya deposu | SeaweedFS (`weed mini`) | Bu dosyalarda yok, adresi ve anahtarları ayardan gelir (ADR 0016). Hangi depo olacağını henüz seçmedim |
| Site ve panel | `npm run dev` ile ayrıca açılır | Hazır imajla açılır |
| Keycloak | Geliştirme modunda, `http` ile | Canlı modda, Traefik'in arkasında `https` ile |
| Açık portlar | Her parçanın portu bu bilgisayara açık | Dışarıya yalnızca Traefik'in 80 ve 443 portları. Keycloak'ın 8080 portu yalnızca sunucunun kendisine |
| Log'lar | Sınırı yok | Parça başına en fazla 50 MB |

### Dış erişim ve HTTPS

Dışarıya üç ad açılır: site, panel ve giriş sayfaları. Üçünü de Traefik karşılar ve kuralları `infra/traefik/prod/public.yml` dosyasında yazar. `http` ile gelen `https`'e yönlendirilir. Bu üçünün dışındaki her şey `404` alır:

- Servislerin `/v1/` adresleri Traefik'in iç girişinde durur, onları yalnızca site ve panel çağırır.
- Keycloak'ın yalnızca `codit` realm'indeki giriş adresleri ve sayfa dosyaları açık. Yönetim ekranı ve yöneticinin girdiği `master` realm'i kapalı. `scripts/keycloak_admin.py` sunucunun içinde, `127.0.0.1:8080`'den çalışır. Yönetim ekranı canlıda tarayıcıdan açılmaz, ayarları betikle değiştiriyorum.

Sertifika `infra/traefik/certs/` klasörüne `tls.crt` ve `tls.key` adıyla konur, repoya girmez. Üç adı da kapsamalı ve `tls.crt` ara sertifikaları da içermeli. Sertifika yoksa ya da adı kapsamıyorsa Traefik bağlantıyı kurmaz. Sertifikayı yenileyince Traefik'i yeniden başlatmak gerekir (`docker compose restart traefik`). Gerçek sertifikayı #326'da alacağım.

Site ve panel Keycloak'ı konteynerin içinden de dış adresiyle çağırır, çünkü token'ı veren adresin aynı olması gerekiyor. O ad Docker'ın içinde doğrudan Traefik'e gider. Denerken kendi ürettiğin bir sertifikayı kullanırsan onu imzalayan sertifikayı iki konteynere bağla ve yolunu `NODE_EXTRA_CA_CERTS` ayarına yaz, yoksa giriş çalışmaz.

Ziyaretçinin IP'si `X-Forwarded-For` başlığıyla taşınır. Dış giriş ziyaretçinin kendi yazdığı başlığı siler ve bağlandığı adresi yazar. İç giriş bu başlığı yalnızca siteden ve panelden, Keycloak da yalnızca Traefik'ten kabul eder. Üçünün adresi bu yüzden `172.30.0.0/24` ağında sabit. Bu ağ sunucunun başka bir ağıyla çakışırsa adresler `compose.prod.yaml`'da ve `infra/traefik/prod/traefik.yml`'da birlikte değişir. Traefik'in önüne Cloudflare gibi bir sunucu konursa dış girişte de onun adresleri güvenilir yazılmalı, yoksa bütün ziyaretçiler tek IP'den görünür.

Portlar yalnızca IPv4'te açık. Alan adına IPv6 (AAAA) kaydı eklenmez. Docker, IPv6 ile gelen ziyaretçinin adresini kendi adresiyle değiştirebiliyor.

`public.yml` bozulursa Traefik onu okumaz ama sağlık kontrolü yeşil kalır. Site açılmıyorsa önce `docker compose logs traefik` çıktısına bak.

Yeni bir ayar ya da parça eklenince `tests/infra/test_compose_prod.py` kırmızı olur. Birleşmiş sonuçta yalnızca izin verilen parçaların ve portların olduğuna, örnek dosyada bütün ayarların yazdığına bakar.

Birleşmiş sonucu sunucuya gitmeden görmek için (Windows'ta da çalışır). Ekrana sırları da yazar:

```
docker compose --env-file <dosya> config
```

## PostgreSQL

Her iş servisinin kendi veritabanı ve o veritabanının sahibi olan kendi kullanıcısı var. Veritabanı ile kullanıcının adı aynıdır: `account`, `chat`, `model`, `billing`, `usage` ve `media_jobs`. Veritabanı adında tire kullanılamadığı için `media-jobs` servisinin veritabanı `media_jobs` adını taşır. Keycloak ve LiteLLM de verisini aynı kuralla kendi `keycloak` ve `litellm` veritabanında tutar.

Bir servisin kullanıcısı başka bir servisin veritabanına bağlanamaz. Bu, "her servis yalnızca kendi veritabanına erişir" kuralını veritabanının kendisi de denetlesin diye böyle. Örneğin `chat` kullanıcısı `billing` veritabanına bağlanmak isterse PostgreSQL bağlantıyı reddeder.

Veritabanlarını ve kullanıcıları `infra/postgres/init/01-service-databases.sh` betiği açar. PostgreSQL bu betiği yalnızca ilk açılışta, verileri henüz boşken çalıştırır. Bu yüzden `.env`'deki bir parolayı sonradan değiştirmek tek başına yetmez, parolayı PostgreSQL'in içinde de değiştirmek gerekir. Veriler silinmez. Örneğin `chat` kullanıcısının parolasını değiştirmek için:

```
docker compose exec postgres psql -U postgres -c "ALTER ROLE chat PASSWORD 'yeni-parola'"
```

Sonra `.env`'deki `CHAT_DB_PASSWORD` değerini de aynı parolayla güncelle. Yönetici parolası için kullanıcı adı `postgres`, `.env`'deki satır `POSTGRES_PASSWORD` olur. Verilerin silinmesinde sakınca yoksa `docker compose down -v` ile her şeyi silip baştan açmak da olur. O zaman betik yeniden çalışır ve `.env`'deki yeni parolaları kullanır.

Redis parolasını `.env`'de değiştirip `docker compose up -d` çalıştırmak yeterli. Redis parolayı her açılışta yeniden okur.

### Az yetkili ikinci kullanıcı

Her iş servisinin bir de az yetkili kullanıcısı var. Adı veritabanının adına `_app` eklenerek oluşur, ör. `chat_app`. Bu kullanıcı satır okur, ekler, değiştirir ve siler. Tablo yapısını değiştiremez. Denetim kaydında (`tbl_audit_logs`) yalnızca okur ve ekler, kaydın tarihini de kendisi seçemez. Veritabanının sahibi ise tabloyu koruyan tetikleyicileri kapatabilir. Bu yüzden servisler, worker'lar ve `model-seed` az yetkili kullanıcıyla bağlanır. Sahip kullanıcıyı yalnızca `migrate` adımları kullanır.

Kullanıcıları `infra/postgres/init/02-app-roles.sh` betiği açar. Boş kurulumda kendiliğinden çalışır. Dolu bir veritabanında önce `.env`'e `*_APP_DB_PASSWORD` satırlarını ekle, sonra sırayla şunları çalıştır:

```
docker compose up -d --wait postgres
docker compose exec postgres bash /docker-entrypoint-initdb.d/02-app-roles.sh
docker compose --profile apps up -d
```

İlk komut PostgreSQL'i yeni ayarlarla yeniden açar, veriler durur. Son komut `migrate` adımlarını yeniden çalıştırır, izinleri onlar verir. Kullanıcı henüz yoksa `migrate` hata verip durur ve çalıştırılacak komutu yazar. Servisler o zaman açılmaz. Betiği tekrar çalıştırmak zararsızdır. Bu kullanıcıların parolasını değiştirmek için de `.env`'i güncelleyip aynı üç komutu çalıştırmak yeter.

Docker dışında elle açtığın bir servis `.env`'deki `*_DATABASE_URL` adresini kullanır. O adres sahip kullanıcınındır, çünkü `alembic` komutu da aynı ayarı okur ve tablo açabilmesi gerekir.

### Yedek ve geri yükleme

Sekiz veritabanının ve dosya deposundaki görsellerin yedeğini bu komut alır. Servisler çalışmaya devam eder:

```
uv run python scripts/db_backup.py backup
```

Yedek `backups/<tarih>` klasörüne yazılır, başka bir yer `--folder` ile verilir. Klasörde her veritabanı için bir dosya, görselleri taşıyan `files.tar` ve `manifest.json` var. O dosyada yedeğin tarihi, çalışan sürüm, PostgreSQL'in sürümü ve dosyaların özetleri yazar. `manifest.json` en son yazıldığı için onun olmadığı klasör yarım kalmış bir yedektir.

Yedekte kullanıcıların e-postaları ve adları açık durur, bu yüzden klasör sunucuda yalnızca yedeği alan kullanıcıya açık ve repoya girmez. Mesajlar, görseller ve sağlayıcı anahtarları şifreli. Onları açan `CHAT_MASTER_KEYS`, `MEDIA_JOBS_MASTER_KEYS` ve `LITELLM_SALT_KEY` yedeğin içinde yok ve yanında da durmamalı (ADR 0009). Yedeğin düzenli alınması ve başka bir yere kopyalanması #327'de.

Görselleri `media-jobs`'un kendi imajı S3 üzerinden kopyalar, bu yüzden canlıda hangi depo seçilirse seçilsin aynı komut çalışır. Önce veritabanları, sonra görseller kopyalanır. Ters sırada, arada oluşturulan görselin kaydı yedekte olur ama kendisi olmazdı. Her yedek bütün görselleri baştan kopyalar. Görseller çoğalınca yedek büyür ve uzar, o zaman yalnızca yenileri kopyalamak gerekecek (#327).

Geri yükleme yalnızca boş bir PostgreSQL'e yapılır. Depoda duran dosyalar silinmez, yedektekiler üstüne yazılır. Yeni bir sunucuda sırası şöyle:

1. `.env` dosyasını yedeğin alındığı sunucudaki sırlarla doldur. Ana anahtarlar ya da Keycloak'ın istemci sırları farklıysa mesajlar açılmaz ve giriş çalışmaz. `IMAGE_TAG`, `manifest.json`'daki sürüm ya da daha yenisi olmalı.
2. Yedeği yükle. Komut PostgreSQL'i kendisi açar, bir servis açıksa durur. Canlıda depo compose'da olmadığı için adresi ve anahtarları `.env`'de yazılı, bucket'ı da açılmış olmalı:
   ```
   uv run python scripts/db_backup.py restore backups/<tarih>
   ```
3. Bütün parçaları aç: `docker compose up -d`
4. Sitenin adresi yedeğin alındığı yerdekinden farklıysa Keycloak'a yeni adresleri yaz: `uv run python scripts/keycloak_admin.py update-settings`

Komut önce dosyaların bozulmadığına ve veritabanlarının boş olduğuna bakar. Sonra görselleri depoya yazar, kullanıcıları açar, veritabanlarını yükler ve `migrate` adımlarını çalıştırır. Yükleme yarıda kalırsa PostgreSQL'i yeniden boşaltıp baştan başlamak gerekir. Dolu bir sunucuda da önce o anki halin yedeğini al, sonra bütün parçaları `docker compose down` ile kapatıp PostgreSQL'in ve RabbitMQ'nun volume'larını sil (`docker volume rm codit-ai_postgres-data codit-ai_rabbitmq-data`). RabbitMQ'yu da siliyorum, çünkü kuyruklarında yedekten sonraki olaylar kalmış olabilir ve bunlar eski veritabanına işlenirdi. Yedekteki son 7 günün olayları zaten yeniden gönderiliyor. Bu silme geri alınamaz.

Veritabanlarının yedeği aynı anda alınmıyor. Arada gönderilen bir olay, gönderen serviste gönderilmiş görünür ama dinleyen servisin yedeğinde olmayabilir. Bu yüzden komut son olarak giden kutusundaki (`tbl_outbox`) olayları yeniden gönderilecek diye işaretler. Kutuda son 7 günün olayları durur. Dinleyen servis işlediği olayı kimliğinden tanıyıp atlar, kredi iki kez düşmez. O kimlikler 90 gün saklandığı için 80 günden eski olaylar yeniden gönderilmez.

Yedekten sonra silinmiş hesaplar ve sohbetler geri yüklemeyle geri gelir. Onları yeniden silmek gerekir ([DATA_RETENTION.md](../docs/DATA_RETENTION.md)). Elle bakılacakların listesi [KURULUM.md](../docs/KURULUM.md#döndükten-sonra-elle-bakılacaklar)'de.

31 Aralık 2026'da yerel verilerimi canlı ayarla boş bir ortama yükledim. Yedek 7 saniyede alındı ve 20 MB tuttu. Yükleme 33 saniye, bütün parçaların açılması 55 saniye sürdü. Siteye girip 14 sohbetteki 121 mesajı ve 3 görseli açtım. İmajları indirme süresi buna dahil değil.

### Bağlantı bilgileri

| | Değer |
|---|---|
| Adres | `127.0.0.1:5432` |
| Yönetici | `postgres`, parolası `POSTGRES_PASSWORD` |
| Sahip kullanıcı | servisin adı, parolası `<SERVİS>_DB_PASSWORD` |
| Az yetkili kullanıcı | `<servis>_app`, parolası `<SERVİS>_APP_DB_PASSWORD` |

Tabloları ve satırları görmek için VS Code'daki PostgreSQL eklentisini (`ms-ossdata.vscode-pgsql`) kullanıyorum. Eklenti, projenin önerilen eklentileri arasında. Yeni bağlantı açarken sunucu `127.0.0.1`, port `5432`, kullanıcı `postgres` ve parola `.env`'deki `POSTGRES_PASSWORD` olur. Bu bağlantıda bütün veritabanları görünür.

Veritabanına komut satırından bağlanmak için:

```
docker compose exec postgres psql -U postgres
```

## Redis

Adresi `127.0.0.1:6379`, parolası `REDIS_PASSWORD`. Parolasız gelen istekleri reddeder. Komut satırından denemek için:

```
docker compose exec redis redis-cli ping
```

## RabbitMQ

Servisler birbirine haberlerini (olayları) RabbitMQ üzerinden gönderir. Kuyrukların düzeni `infra/rabbitmq/definitions.json` dosyasında yazılı. Düzenin neden böyle olduğu `contracts/events/README.md` içindeki "RabbitMQ düzeni" bölümünde anlatılıyor.

RabbitMQ'nun adresi `127.0.0.1:5672`. Her servis kendi adını taşıyan, az yetkili bir kullanıcıyla bağlanır (ör. `chat`). Bu kullanıcı yalnızca kendi kuyruğunu okuyabilir ve yalnızca kendi olay türlerini gönderebilir. Yönetim ekranına giremez, kuyruk açamaz ve silemez. Parolaları `.env`'deki `*_RABBITMQ_PASSWORD` satırlarında, izinleri düzen dosyasında duruyor. Yetkilerin tablosu `contracts/events/README.md` içindeki "Kullanıcılar" bölümünde.

Her şeyi yapabilen yönetici kullanıcı `codit`, parolası `RABBITMQ_PASSWORD`. Servisler onu kullanmaz.

RabbitMQ'nun tarayıcıdan açılan bir yönetim ekranı var: http://127.0.0.1:15672. `codit` kullanıcısıyla girilir. Kuyrukları, içlerindeki olay sayısını ve ölü mektup kuyruklarını buradan görebilirsin.

Kullanıcıları ve düzeni RabbitMQ'ya `rabbitmq-setup` adlı küçük bir adım yüklüyor (`infra/rabbitmq/setup.sh`). Bu adım RabbitMQ açıldıktan sonra bir kez çalışıyor ve kapanıyor. Bu yüzden `docker compose ps -a` çıktısında onu "Exited (0)" olarak görmen normal. Düzen dosyasını ya da servislerin parolasını değiştirdikten sonra yeni hâlini yüklemek için:

```
docker compose up -d rabbitmq-setup
```

Yükleme var olan kuyrukları ve içlerindeki olayları silmez. Dosyaya yeni eklenen kuyrukları ve bağlantıları açar, policy'leri de dosyadaki haline getirir. Tekrar deneme sayısı, denemeler arasındaki bekleme ve ölü mektup kuralları policy'de durduğu için onları değiştirmek güvenli.

Dosyadan bir kuyruğu ya da bağlantıyı silmek onu RabbitMQ'dan silmez, yönetim ekranından elle silmek gerekir. Var olan bir kuyruğun türünü değiştirmek de yüklemeyi bozar. Bu durumda o kuyruğu önce yönetim ekranından silmek gerekir.

Yükleme adımı arka planda çalıştığı için hata verirse bunu kendiliğinden görmezsin. Düzeni değiştirdikten sonra sonucuna bak:

```
docker compose logs rabbitmq-setup
```

Düzeni RabbitMQ'nun kendisine açılırken yükletmedim. O yolu seçince RabbitMQ giriş kullanıcısını açmıyor, kullanıcı da parolasıyla birlikte düzen dosyasına yazılmak zorunda kalıyor. Parolanın repoya girmemesi için düzeni ayrı bir adımla yüklüyorum.

## Dosya deposu

Görselleri `media-jobs` şifreleyip S3 uyumlu bir depoya yazar. Yerelde depo SeaweedFS (`storage`). Neden SeaweedFS olduğu, kodun S3'ün hangi kısmını kullandığı ve dosyaların nasıl silindiği [ADR 0016](../docs/adr/0016-dosya-deposu.md)'da. Depo yalnızca şifreli bayt görür.

Adresi `http://127.0.0.1:8333`, bucket `media-files`, bölge `us-east-1`. Tek kimlik `media-jobs`. Anahtarları `.env`'deki `MEDIA_JOBS_STORAGE_ACCESS_KEY` ve `MEDIA_JOBS_STORAGE_SECRET_KEY`. İkisi de en az 20 karakter olmalı ve yalnızca harf ile rakam içermeli. `.env.example`'daki `degistir` bilerek geçersiz. Anahtar üretmek için (iki kez çalıştır):

```
uv run python -c "import secrets; print(secrets.token_hex(24))"
```

Anahtar kurala uymazsa depo açılmaz ve log nedenini yazar:

```
docker compose logs storage
```

Kimliğin yalnızca `media-files` bucket'ında okuma, yazma ve listeleme yetkisi var. Admin kimliği yok. Bucket'ı depo açılırken kendisi açıyor. Komut satırından denemek için AWS CLI gerekmez, imzalı bir istek yeter:

```
curl -I --aws-sigv4 "aws:amz:us-east-1:s3" --user "$MEDIA_JOBS_STORAGE_ACCESS_KEY:$MEDIA_JOBS_STORAGE_SECRET_KEY" http://127.0.0.1:8333/media-files
```

Depo kendi içinde başka parçalar da açıyor: filer, master, volume ve gRPC portları. Bunların kimlik denetimi yok. Makineye yalnızca S3 portu açık. Diğerlerine yalnızca `storage` ağındakiler ulaşabilir, o ağda yalnızca `media-jobs` ve `media-jobs-worker` var. Açılış betiği (`infra/storage/entrypoint.sh`) her açılışta filer ve volume için rastgele JWT anahtarları da yazıyor. Böylece aynı ağdaki biri de dosyaları filer'dan okuyamıyor. Telemetri, admin arayüzü ve kullanılmayan diğer parçalar kapalı. `tests/infra/test_storage_compose.py` bunların compose'da yerinde durduğunu denetliyor.

Deponun verisi `storage-data` volume'unda. Depoyu sıfırlarken `media-jobs`'un veritabanı da sıfırlanmalı. Yalnızca biri sıfırlanırsa ya kaydı olup dosyası olmayan görseller kalır, ya da anahtarı olmadığı için açılamayan dosyalar:

```
docker compose rm -sf storage
docker volume rm codit-ai_storage-data
```

İmaj yaklaşık 300 MB iniyor, açılmış hali 1,1 GB. Depo boşken yaklaşık 64 MB bellek kullanıyor. İmaj etiketle ve digest'le sabit. Docker Hub'dan kaldırılırsa (MinIO'nun imajlarına olduğu gibi) SeaweedFS kaynaktan derlenir ya da başka bir depo seçilir.

## Traefik

Traefik gateway'dir. Dışarıdan gelen her istek önce ona gelir, o da isteği yoluna göre doğru servise iletir. JWT'yi Traefik doğrulamaz, her servis kendisi doğrular (ADR 0004).

Açmak için:

```
docker compose --profile apps up -d --build
```

Bu komut Traefik'i, account'u, chat'i, model'i, usage'ı ve billing'i açar. usage'ın dışarıya açık uçlarını yalnızca admin çağırabilir. `--build` servislerin imajlarını koddaki son haliyle yeniden derler. Gateway'in adresi `127.0.0.1:8000`. Servislerin portları bilgisayara açık değil, onlara yalnızca Traefik'ten ulaşılır.

Aynı komut chat'in, account'un ve model'in worker süreçlerini (`chat-worker`, `account-worker`, `model-worker`) de açar. Bunlar kendi servislerinin giden kutusundaki olayları RabbitMQ'ya taşır, HTTP portları yoktur. `model-worker` ayrıca soru setlerini modellere sorar, bu yüzden LiteLLM'in adresi ve anahtarı ona da verilir. `chat-worker` ayrıca `chat.events` kuyruğunu dinler. `account-worker` silinen hesabın girişini Keycloak'ta kapatır ve kaydını 25 gün sonra siler, bu yüzden `KEYCLOAK_ACCOUNT_CLIENT_SECRET` ona da verilir. usage'ın worker'ı (`usage-worker`) da bu komutla açılır. O, kuyruktaki mesaj olaylarını dinler ve kullanım kaydını yazar. `billing-worker` `billing.events` kuyruğunu dinler, biten cevabın maliyetini krediden düşer. Süresi dolan rezervleri ve kredileri de her saat kapatır.

Her servisin bir de migration adımı var: `account-migrate`, `chat-migrate`, `model-migrate`, `usage-migrate` ve `billing-migrate`. Bu adımlar servisin kendi imajıyla açılır, veritabanına henüz uygulanmamış migration'ları uygular ve kapanır. Servis ve worker'ı bu adım bitmeden açılmaz. Bu yüzden `docker compose ps -a` çıktısında onları "Exited (0)" olarak görmen normal. Bir migration hata verirse adım "Exited (1)" ile kapanır ve servis açılmaz. Nedenini `docker compose logs chat-migrate` gösterir.

model'in bir de `model-seed` adımı var. Boş kataloğa sahte modeli, fiyatını ve yönlendirme kurallarını ekler ve kapanır. Var olan kayda dokunmaz, yani her açılışta çalışması zararsızdır.

Traefik'in yönetim ekranı http://127.0.0.1:8081/dashboard/ adresinde. Hangi yönlendiricinin hangi servise gittiğini ve servislerin çalışıp çalışmadığını orada görebilirsin.

### Yönlendirme tablosu

Tablo `infra/traefik/dynamic/routes.yml` dosyasında. Windows'ta Docker Desktop dosya değişikliğini konteynere iletmiyor, bu yüzden dosyayı değiştirdikten sonra Traefik'i yeniden başlatmak gerekir:

```
docker compose --profile apps restart traefik
```

| Yol | Servis |
|---|---|
| `/v1/me`, `/v1/signup-options`, `/v1/trial-sessions`, `/v1/admin/users/`, `/v1/admin/account/` | `account` |
| `/v1/workspaces/{id}/conversations`, `/v1/workspaces/{id}/messages`, `/v1/trial/`, `/v1/admin/chat/` | `chat` |
| `/v1/models`, `/v1/admin/models`, `/v1/admin/known-models`, `/v1/admin/providers`, `/v1/admin/price-changes`, `/v1/admin/routing-rules`, `/v1/admin/moderation-topics`, `/v1/admin/moderation-blocks`, `/v1/admin/system-prompts`, `/v1/admin/eval-sets`, `/v1/admin/eval-comparisons`, `/v1/admin/eval-readings`, `/v1/admin/eval-runs`, `/v1/admin/model/` | `model` |
| `/v1/admin/usage/` | `usage` |
| `/v1/workspaces/{id}/credits`, `/v1/admin/workspaces/{id}/credits`, `credit-entries` ve `credit-grants`, `/v1/admin/billing/` | `billing` |
| `/v1/workspaces/{id}/files`, `/v1/workspaces/{id}/files/{id}/content`, `/v1/workspaces/{id}/media/estimate`, `/v1/admin/media-jobs/` | `media-jobs` |

- Tabloda olmayan her yol `404` alır.
- `/internal/` uçları, `/health`, `/ready` ve `/status` dışarıya hiç açılmaz.
- Traefik account'un, chat'in, model'in, usage'ın, billing'in ve media-jobs'un `/health` ucuna bakar. Servis çalışmıyorsa ona istek göndermez, istek `503` alır. `/ready`'ye bilerek bakmaz. Baksaydı veritabanı kısa süre kapanınca istekler servise hiç ulaşmazdı ve arayüz ortak hata biçimi yerine Traefik'in düz metnini alırdı.

Tablo sözleşmelerdeki yollarla birebir eşleşmeli. `tests/infra/test_traefik_routes.py` her dış ucun kendi servisine gittiğini, iç uçların, `/health`'in, `/ready`'nin ve `/status`'ün hiçbir yere gitmediğini denetler. Sözleşmeye yeni bir dış uç eklersen bu dosyaya da eklemen gerekir, yoksa test kırmızı olur.

### Akan cevaplar

Sohbet cevapları parça parça akarak gelecek (SSE) ve dakikalarca sürebilecek. Traefik'te akışı kesen bir zaman aşımı ya da cevabı biriktiren bir ayar yok. Bunu geçici bir deneme sunucusuyla denedim. Parçalar saniye saniye geldi, 70 saniyelik bir beklemeden sonra gelen parça da ulaştı. Traefik'e yeni bir ara katman (middleware) eklerken akışı bozmadığına bakmak gerekir. Örneğin `buffering` ara katmanı cevabı biriktirir.

### Hız sınırı

IP adresi başına saniyede ortalama 50 istek, kısa süreli 100 isteğe kadar izin var. İstekler arayüzün sunucusundan geldiği için ziyaretçinin IP'sini o sunucu `X-Forwarded-For` başlığıyla iletir (`packages/bff/src/visitor-ip.ts`). Traefik bu başlığı yalnızca güvendiği adreslerden kabul eder. Canlıda bunlar yalnızca site ile panelin adresleri. IP bilinmiyorsa bütün istekler tek bir sınırı paylaşır, yerelde durum budur. Aşılınca Traefik `429` döner. Bu sınır yalnızca bot ve aşırı istek dalgaları için. Bir ofisteki herkes tek IP'den görünebildiği için cömert tuttum. Kullanıcı başına asıl sınırı servisler koyar. `chat`'teki sınır `services/chat/README.md` dosyasının "Hız sınırı" bölümünde.

### Bilerek yapmadıklarım

- Traefik'e Docker'ın yönetim bağlantısını (`docker.sock`) vermedim. Traefik servisleri bu bağlantıdan kendisi bulabilirdi. Ama bağlantıyı ele geçiren biri bilgisayarda her şeyi yapabilir. Tabloyu dosyada tutuyorum.
- İstek kaydı (access log) kapalı. Her satırda istemcinin IP adresi olurdu, IP adresi de kişisel veri.

## İzleme (otel-lgtm)

Servislerin ne yaptığını görmek için üç tür veri toplanır:

| Veri | Ne gösterir | Nerede durur |
|---|---|---|
| İz (trace) | Bir isteğin servisler arasındaki yolculuğu ve her adımın ne kadar sürdüğü | Tempo |
| Log | Servislerin yazdığı satırlar | Loki |
| Ölçüm (metric) | Sayılar, örneğin saniyedeki istek ve hata sayısı | Prometheus |

Geliştirmede bunların hepsi ve onları gösteren Grafana `grafana/otel-lgtm` adlı tek bir konteynerde çalışır. Bu imaj yalnızca geliştirme içindir. Staging'de parçalar ayrı ayrı kurulacak.

Açmak için:

```
docker compose --profile obs up -d
```

Grafana http://127.0.0.1:3001 adresinde. Giriş istemez. Sol menüdeki "Explore" sayfasında üstten veri kaynağını seçersin: izler için Tempo, log'lar için Loki, ölçümler için Prometheus. Grafana'nın varsayılan portu 3000, ama 3000'i ileride arayüz kullanacak. Bu yüzden 3001'e aldım.

Servisler veriyi OpenTelemetry'nin standart yoluyla (OTLP) gönderir:

| Gönderen | Adres |
|---|---|
| Docker içindeki bir servis | `http://otel-lgtm:4318` |
| Bilgisayarda çalışan bir süreç | `http://127.0.0.1:4318` |

Traefik her dış isteğe bir iz açar ve servise giden isteğe `traceparent` başlığını ekler. Servis aynı izi sürdürür. Servislerin log satırları da OTLP ile Loki'ye gider ve isteğin `trace_id`'sini taşır. Grafana'da bir izi açınca o isteğin log'larına geçebilirsin. Ayrıntı `libs/platform/README.md`'de. İzleri görmek için servislerle birlikte izlemeyi de aç:

```
docker compose --profile apps --profile obs up -d --build
```

İzleme kapalıyken Traefik ve servisler izleri gönderemez ve log'larına bununla ilgili bir uyarı yazar. Hepsi çalışmaya devam eder.

Staging'de yapacaklarım. Geliştirmede bunları denedim ve sorun olmadığını gördüm, staging'de ise değişmeleri gerekiyor:

- Traefik'in izinde istemcinin adresi (`client.address`, `network.peer.address`) ve tarayıcı bilgisi (`user_agent.original`) var. İkisi de Traefik'e bağlanan tarafın, yani arayüz sunucusunun adresi. Ziyaretçinin `X-Forwarded-For` ile gelen IP'si ize yazılmıyor, 15 Aralık'ta bir istekle denedim. Staging'de Traefik'e doğrudan bağlanan biri olursa onun IP'si görünür, bu yüzden bu alanları toplayıcıda sileceğim.
- İstemci kendi `traceparent` başlığını gönderirse Traefik o izi sürdürüyor. Bunu sahte bir başlıkla denedim. İstemci böylece `trace_id`'yi kendisi seçebiliyor ve izin kaydedilip kaydedilmeyeceğine o karar verebiliyor. Staging'de dışarıdan gelen bu başlığı silmeyi ya da bu davranışı kabul etmeyi değerlendireceğim. Arayüzün izi tarayıcıdan başlatmasını istersem bu davranış işe de yarayabilir.
- Geliştirmede her istek izleniyor (`sampleRate: 1.0`). Staging'de bu oranı düşüreceğim.

### Olay panosu

Grafana'da "Dashboards" altında **Olaylar ve arka plan işleri** adlı bir pano var. Bir olayın yolda kalıp kalmadığını buradan görürüm. Üstteki dört kart yeşilse sorun yok:

| Kart | Kırmızıysa ne olmuş | Nereye bakarım |
|---|---|---|
| İşlenemeyen mesaj | Bir olay ölü mektup kuyruğuna düşmüş. Ya beş kez denenmiş ve işlenememiş ya da worker onu tanımadığı için hiç denenmemiş. Worker eski koddayken kuyruğa yeni bir olay türü bağlanırsa ikincisi olur. | Worker'ın log'undaki hataya bakarım. Hatayı düzelttikten sonra mesajı asıl kuyruğuna geri taşırım. |
| En eski bekleyen olay | Servisin yazdığı bir olay 5 dakikadır kuyruğa gidemiyor. | RabbitMQ'nun açık olduğuna ve worker'ın log'unda `outbox.publish_failed` satırına bakarım. |
| Dinlenmeyen kuyruk | Bir kuyruğu kimse okumuyor. `.alive` ile biten kuyruklar `account-worker` ve `model-worker`'ın açık olduğunu gösterir. | O servisin worker'ı çalışıyor mu diye bakarım. |
| Relay son çalışma | Olayları taşıyan süreç 5 dakikadır başarılı bir tur yapmamış. | Worker'ı ve veritabanını kontrol ederim. |

En alttaki "Defter kontrolü" satırı `billing`'in saatlik kontrolünün bulduklarını gösterir. Her sayının anlamı `services/billing/README.md` dosyasında. Worker açıldıktan sonra ilk 15 dakika "Veri yok" görünür.

#### Günlük maliyet karşılaştırması

`billing` ile `usage` aynı olayları ayrı ayrı kaydeder. İkisi de saatte bir, dün ve önceki dört günün toplamını ölçer. Pano farkı gösterir:

- **Maliyet farkı:** İki servisin gün toplamları kuruşu kuruşuna aynı olmalı. Fark varsa bir olay servislerden birine ulaşmamıştır. Kart farkı ancak 2 saat sürerse gösterir, çünkü iki servis farklı dakikalarda ölçer.
- **Kredisi tutmayan gün:** Krediden düşen tutar, `usage`'daki maliyetten platform gideri çıkarılınca kalana eşit olmalı. Kredi yukarı yuvarlandığı için iş başına 1 milikrediye kadar fazlası olağan. Azı ya da daha çoğu bulgudur.
- **Tablo:** Platform giderini ve tutarı tam öğrenilemeyen cevap sayısını da gün gün gösterir.

Yöneticinin "Dene" istekleri `billing`'e uğramaz, bu yüzden hesaba katılmaz. Kaydı olmayan bir iş için gelen olay (`billing.unknown_job`) ve iptal edildikten sonra cevabı gelen iş fark bırakır. Kredi sistemini 19 Aralık 2026'da açtım. O gün ve öncesi `billing`'de eksik olduğu için kartlar 25 Aralık'a kadar kırmızı görünür.

#### Görsel işleri

Panonun en altındaki iki satır `media-jobs`'u gösterir. Değerleri `media-jobs-worker` 30 saniyede bir veritabanından okur.

| Kart | Ne zaman sorun | Nereye bakarım |
|---|---|---|
| En eski bekleyen görsel işi | Turuncu 4 dakika, kırmızı 6 dakika. Süpürme 2 dakikadan eski işi kapatır, turlar arasında 4 dakikaya kadar beklemek olağan. | "Arka plan işleri" tablosunda `sweep_unstarted` ilerliyor mu, worker çalışıyor mu. |
| En eski çalışan görsel işi | Turuncu 8 dakika, kırmızı 10 dakika. İş en geç 285 saniyede kapanır, takılanı süpürme 6 dakikada kapatır. | `sweep_interrupted` ilerliyor mu, worker'ın log'unda `files.delete_failed` var mı. |
| Görsel sağlayıcı hatası | Son bir saatte sağlayıcıya giden görsellerin %5'i hata ya da zaman aşımıyla bitti. Kırmızı %20. | `media.provider_answered` satırlarının `status` ve `error_type` alanlarına bakarım. Yerelde görsel kuralında bir hata modeli (`fake-image-*`) seçili kalmış olabilir, gerçek sağlayıcıda onun durum sayfasına bakarım. |
| Görsel servisinin hataları | Son bir saatte okunamayan dosya, iptal edilemeyen rezerv, deponun reddettiği istek ya da LiteLLM'e gittikten sonra cevap gelmeden kopan görsel isteği log'a yazıldı. | Aşağıdaki sorguyla satırların kendisine bakarım. |

Log satırlarını Grafana'da Explore → Loki'de şöyle ararım (olay adını değiştirerek):

```
{service_name=~"media-jobs|media-jobs-worker"} |= "files.unreadable"
```

"Son bir saatte kapanan görsel işleri" grafiğini okurken:

- `not_started` kullanıcının iptalinden, `interrupted` servis kapanırken yarıda kalan görselden de gelir. Bunlar tek başına arıza değildir. `interrupted`'ın bir kısmı da LiteLLM'e giden isteğin cevap gelmeden kopmasıdır. Onları "Görsel servisinin hataları" kartı ayrıca sayar (`media.provider_answered`, `outcome="interrupted"`).
- Sağlayıcının durumunu `provider_error`, `timeout` ve `rejected` gösterir. `rejected` çoğunlukla isteğin içeriği yüzündendir, oran kartına girmez.
- Süpürmenin kendi kapattığı işlerin sayısı worker'ın log'undaki `media.jobs_swept` satırındadır.

Eşikleri #342'deki alarmlar için de kullanacağım.

#### Mesajı geri taşıma

Ölü mektup kuyruğundaki mesajı geri taşımak için önce taşıma eklentisini açarım:

```
docker compose exec rabbitmq rabbitmq-plugins enable rabbitmq_shovel_management
```

Sonra RabbitMQ ekranında `.dlq` ile biten kuyruğa girerim ve "Move messages" bölümüne asıl kuyruğun adını yazarım (ör. `billing.events`). Bütün mesajlar taşınır. Worker'ın log'unda `consumer.wrong_sender` varsa önce nedenini bulurum, çünkü o olayı beklenmeyen bir servis göndermiştir ve taşınsa da işlenmez. Daha önce işlenmiş bir olay varsa servis onu kimliğinden tanır ve ikinci kez saymaz.

Ölçüm gelmiyorsa kart kırmızı zeminde "Veri yok" yazar, çünkü bu "sorun yok" anlamına gelmez. Pano yalnızca bakınca gösterir, kendiliğinden haber vermez. Alarmı #342'de ekleyeceğim.

Kuyruk ölçümlerini toplayıcı, RabbitMQ'nun 15692 portundan 15 saniyede bir okur (`infra/otel-lgtm/rabbitmq-metrics.yaml`). Panoyu değiştirmek için `infra/otel-lgtm/dashboards/olaylar.json` dosyasını düzenlerim, ekranda yapılan değişiklik kaydedilmez.

Veri kalıcı değil. Konteyner silinince izleme verisi de silinir. Geliştirmede bu veriye sonradan ihtiyaç olmaz, disk de dolmaz.

Grafana'ya şifresiz ve yönetici yetkisiyle girilir. Bu ancak portlar yalnızca bu bilgisayara açık olduğu için kabul edilebilir.

İzlere, log'lara ve ölçümlere de mesaj içeriği ve kişisel veri girmez. Kural `libs/platform/README.md`'de.

## Keycloak

Keycloak giriş, kayıt ve rollerle ilgilenir. Kullanıcıya bir erişim token'ı (JWT) verir, servisler de her istekte bu token'ı doğrular. Token'da hangi bilgilerin olduğu `contracts/openapi/README.md` dosyasının 2. bölümünde yazılı.

Açmak için:

```
docker compose --profile auth up -d
```

İlk açılış bir dakika kadar sürer. `docker compose ps` çıktısında `healthy` yazınca hazırdır. Adresi `127.0.0.1:8080`. Yönetim ekranı http://127.0.0.1:8080/admin adresindedir. Kullanıcı adı `admin`, parolası `.env`'deki `KEYCLOAK_ADMIN_PASSWORD`.

### Dosyalar

| Dosya | İçinde ne var | Nerede kullanılır |
|---|---|---|
| `infra/keycloak/realm/codit-realm.json` | `codit` realm'i: roller, istemciler (client), token'a eklenen alanlar, parola kuralı, kullanıcı alanları | Her ortamda |
| `infra/keycloak/themes/codit` | Giriş, üye olma, parola sıfırlama ve hata sayfalarının renkleri, logosu ve metinleri | Her ortamda |
| `infra/keycloak/themes/codit/email` | Parola sıfırlama e-postasının metni | Her ortamda |
| `infra/keycloak/themes/codit-admin` | Yönetim panelinin giriş sayfasında farklı olan başlık ve gizlenen "Üye ol" bölümü | Her ortamda |
| `infra/keycloak/dev/codit-users-0.json` | İki test kullanıcısı | Yalnızca yerel geliştirmede |

Test kullanıcıları ayrı dosyada duruyor. Böylece realm dosyası staging'e olduğu gibi gidebilir, içinde parolası bilinen bir hesap olmaz.

Dosyalardaki `${...}` yer tutucuları Keycloak yüklerken `.env`'den gelen değerlerle doldurur. Parolalar bu yüzden dosyada yazmaz. Sitenin ve panelin adresleri de aynı yoldan, `WEB_URL` ve `ADMIN_URL` ayarlarından gelir. Adreslerin sonunda `/` olmaz.

Keycloak değeri dosyaya olduğu gibi koyar. İçinde `"` ya da `\` olan bir parola dosyayı bozar ve realm yüklenmez.

### Test kullanıcıları

| Kullanıcı | Rolleri | `uid` | `wids` |
|---|---|---|---|
| `kullanici@codit.test` | `user` | `00000000-0000-4000-8000-000000000001` | `00000000-0000-4000-8000-000000000101` |
| `admin@codit.test` | `user`, `admin` | `00000000-0000-4000-8000-000000000002` | `00000000-0000-4000-8000-000000000102` |

Parolaları `.env`'deki `KEYCLOAK_TEST_USER_PASSWORD`. Gerçek kullanıcıların `uid` ve `wids` değerlerini `account` servisi yazar. Test kullanıcılarına bu değerleri baştan verdim, böylece diğer servisler `account` açık olmadan da gerçek bir token'la denenebilir. Test kullanıcısıyla `POST /v1/me` çağrılırsa `account` kendi ürettiği kimlikleri yazar ve tablodaki değerler değişir.

### Token almak

Test kullanıcısının token'ını almak için repo kökünde:

```
uv run python scripts/keycloak_token.py              # kullanici@codit.test
uv run python scripts/keycloak_token.py --user admin # admin@codit.test
uv run python scripts/keycloak_token.py --claims     # token'ın içindeki bilgiler
```

Betik parolayı `.env`'den okur ve ekrana yazmaz. `--claims` token'ın içinde ne yazdığını gösterir, ama imzayı doğrulamaz. Servisler token'ı imzasını doğrulayarak okur.

Token'ı bir istekte kullanmak için PowerShell'de:

```powershell
$token = uv run python scripts/keycloak_token.py
curl.exe -H "Authorization: Bearer $token" http://127.0.0.1:8000/...
```

Token 5 dakika geçerlidir. Süresi dolunca betiği yeniden çalıştır.

### Kurallar

- Kullanıcı kendi `uid`, `wids` ve `consents` alanlarını göremez ve değiştiremez. Bunları yalnızca yönetici ve `account` servisi yazar. Kullanıcı kendi `wids` listesine başka bir çalışma alanını ekleyebilseydi o alanın verisine erişebilirdi. Bunu deneyerek doğruladım, Keycloak değişikliği reddediyor.
- Yeni kayıt olan herkese `user` rolü kendiliğinden verilir.
- Kullanıcı 7 gün hiç gelmezse ya da girişinin üzerinden 30 gün geçerse yeniden giriş yapar. Yönetim panelinde bu süreler 1 saat ve 12 saat.
- Giriş sayfası yalnızca Türkçe.
- Parola en az 12 karakterdir. Art arda 5 yanlış parola girilince hesap bir süre kilitlenir.
- Token'daki `roles` listesinde Keycloak'ın kendi rolleri de (`default-roles-codit`, `offline_access`, `uma_authorization`) görünür. Servisler yalnızca `user`, `admin` ve `moderator` rollerine bakar.
- Token'daki yayınlayan adresi (`iss`) her zaman `http://127.0.0.1:8080/realms/codit` olur. Docker içindeki servisler Keycloak'a `keycloak:8080` ile bağlansa da `iss` değişmez. Açık anahtarları (JWKS) `http://keycloak:8080/realms/codit/protocol/openid-connect/certs` adresinden alırlar.

### İstemciler

- `codit-web`: arayüzün istemcisi. Kullanıcı Keycloak'ın giriş sayfasında giriş yapar (PKCE ile) ve yalnızca `WEB_URL`'deki adresin `/auth/callback` sayfasına döner (yerelde `http://localhost:3000/auth/callback`). Token'ı arayüzün sunucusu alır, bunun için `.env`'deki `KEYCLOAK_WEB_CLIENT_SECRET` sırrını kullanır. Parolayla doğrudan token almak bu istemcide kapalı. Token'ındaki `roles` listesinde yalnızca `user` yazar, siteye giren bir admin de burada admin sayılmaz. Nedenleri ADR 0012'de.
- `codit-admin`: yönetim panelinin istemcisi. `codit-web` gibi çalışır, yalnızca `ADMIN_URL`'deki adresin `/auth/callback` sayfasına döner (yerelde `http://localhost:3002/auth/callback`) ve sırrı `.env`'deki `KEYCLOAK_PANEL_CLIENT_SECRET`. Admin rolü arayüzlerden yalnızca bunun token'ına yazılır. Oturumu 1 saat boş kalınca ya da 12 saat sonra biter.
- `codit-dev`: parolayla doğrudan token veren istemci. Yalnızca yerel geliştirme içindir. `.env`'de `KEYCLOAK_DEV_CLIENT_ENABLED=true` değilse kapalıdır. Staging'de ve canlıda hiçbir zaman açılmaz.
- `chat`: chat servisinin diğer servisleri çağırırken kullandığı istemci. Yalnızca client credentials ile token alır, parolayla giriş ve tarayıcı akışı kapalıdır. Sırrı `.env`'deki `KEYCLOAK_CHAT_CLIENT_SECRET`. Token'da `azp: chat` ve `aud: codit-api` yazar. Kullanıcı bilgisi (`uid`, `wids`, `roles`) yoktur. Token'ı `codit_platform.http_client.ServiceTokenProvider` alır (`libs/platform/README.md`).
- `media-jobs`: media-jobs servisinin model'den görselin fiyatını alırken ve billing'de yer ayırırken kullandığı istemci. `chat` istemcisinin kopyasıdır: yalnızca client credentials ile token alır, sırrı `.env`'deki `KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET`, token'da `azp: media-jobs` ve `aud: codit-api` yazar.
- `account-service`: account'un Keycloak'a `uid`, `wids` ve `consents` yazarken kullandığı istemci. Yalnızca client credentials ile token alır. Sırrı `.env`'deki `KEYCLOAK_ACCOUNT_CLIENT_SECRET`. İki yetkisi var. `manage-users` bütün kullanıcıları değiştirebilir ve rol verebilir, bu yüzden sır yalnızca account'a verilir. `view-realm` yalnızca okur, yöneticileri listelemek için gerekiyor (ADR 0012). Realm'i bu yetkiden önce yüklediysen `uv run python scripts/keycloak_admin.py update-permissions` komutu onu ekler. Token'ının hedefi Keycloak'ın yönetim API'sidir (`kc-admin-api` kapsamı), bizim servislerde geçmez. Adı `account` değil, çünkü Keycloak bu adla bir istemciyi kendisi açar.

Diğer servislerin istemcileri, o servis ilk kez başka bir servisi çağırdığında eklenecek. Servis istemcisinin adı servisin adıdır, çünkü çağrılan servis `azp`'ye bakarak izin verir (`contracts/openapi/README.md`, 5. bölüm). `tests/infra/test_keycloak_realm.py` servis istemcilerinin bu kurala uyduğunu denetler. Yeni bir servis istemcisi eklenince adı bu testteki listeye de yazılır.

Keycloak, servis istemcisi için `service-account-chat` adlı bir kullanıcı açar. Bu kullanıcıya da varsayılan `user` rolü verilir. Servis istemcisinin token'ına roller yazılmadığı için bunun bir etkisi yok.

### Giriş sayfasının teması

Tema, Keycloak'ın kendi `keycloak.v2` temasının üstüne kuruludur. Yalnızca renkleri ve metinleri değiştirir. Sayfa şablonlarını (`.ftl`) kopyalamadım, çünkü kopya her Keycloak sürümünde eskirdi. Tek istisna aşağıdaki küçük şablon. Dört dosyası var:

- `login/resources/css/codit.css`: görünüm. Renkler `packages/ui/src/styles/globals.css` ile aynı olmalı.
- `login/messages/messages_tr.properties`: değiştirdiğim metinler. Burada olmayan bir metin Keycloak'ın kendi Türkçesinden gelir.
- `login/resources/img/logo.svg`: logo ve sekme simgesi.
- `login/password-commons.ftl`: yeni parola sayfasındaki "Diğer cihazlardan çıkış yap" kutusu. Keycloak'ta kutu boş geliyor, ben işaretli getiriyorum. Parolası çalınan kişi yeni parola belirleyince hırsızın oturumu da kapanır. Kullanıcı işareti kaldırabilir. Keycloak sürümünü yükseltince bu dosyayı yeni sürümdekiyle karşılaştır.

Yerelde Keycloak temayı saklamaz, dosyayı değiştirip sayfayı yenilemek yeter. Canlıda kullanılacak `start` komutu temayı saklar, orada Keycloak'ı yeniden başlatmak gerekir. `tests/infra/test_keycloak_theme.py` renklerin arayüzle aynı olduğunu ve metinlerdeki 25 günün `account`'taki süreyle uyuştuğunu denetler.

Keycloak sürümünü yükseltince giriş, üye olma, yeni parola ve hata sayfalarına tarayıcıda bir kez bak. Keycloak sınıf adlarını değiştirirse renkler sessizce kaybolabilir.

Realm'i #202'den önce yüklediysen tema kendiliğinden açılmaz, çünkü onu seçen ayar realm'in içinde. Realm'i silmeden açmak için önce konteyneri yeni ayarlarıyla kur, `healthy` olmasını bekle:

```powershell
docker compose --profile auth up -d keycloak
```

Sonra temayı seç. Parola konteynerin içinden okunur, ekrana yazılmaz. Kullanıcılar silinmez:

```powershell
docker compose exec keycloak sh -c 'cd /tmp; k=/opt/keycloak/bin/kcadm.sh; c=/tmp/kcadm.config; $k config credentials --config $c --server http://localhost:8080 --realm master --user admin --password $KC_BOOTSTRAP_ADMIN_PASSWORD && $k update realms/codit --config $c -s loginTheme=codit && id=$($k get clients --config $c -r codit -q clientId=codit-web --fields id --format csv --noquotes) && $k update clients/$id --config $c -r codit -s baseUrl=http://localhost:3000/; rm -f $c'
```

İkinci ayar (`baseUrl`) hata sayfasındaki "Codit AI'a dön" bağlantısının adresidir. Realm ilk kez yüklenirken bu adres `WEB_URL`'den gelir.

### Giden e-postalar

Keycloak e-posta doğrulama ve parola sıfırlama e-postalarını yerelde Mailpit'e gönderir. Mailpit giden e-postaları yakalayıp http://127.0.0.1:8025 adresinde gösteren küçük bir araçtır. E-posta gerçek bir adrese gitmez ve Mailpit kapanınca silinir.

Denemek için siteden yeni bir üye aç, sonra giriş sayfasında "Parolanı mı unuttun?" bağlantısına tıkla ve Mailpit'e bak. Test kullanıcılarıyla deneme, parolaları `.env`'dekinden farklı olur ve betikler giriş yapamaz.

Parola sıfırlama bağlantısı 15 dakika geçerlidir (`actionTokenGeneratedByUserLifespan`) ve bir kez kullanılır. Doğrulama bağlantısı 1 gün geçerlidir (`actionTokenGeneratedByUserLifespan.verify-email`). Giriş sırasındaki çerez de 1 gün yaşar (`packages/bff/src/session.ts`), bağlantıların süresi onu geçmemeli.

E-posta gönderilemezse sayfa bunu söylemez, yine "birazdan sana bir bağlantı gelecek" yazar. Hatanın nedeni Keycloak'ın log'unda görünür (`docker compose logs keycloak`).

E-postanın metni `infra/keycloak/themes/codit/email/messages/messages_tr.properties` dosyasında. Gönderen adres ve sunucu realm'e aşağıdaki ayarlardan gelir. Yerelde hiçbirini yazmak gerekmez, boş kalınca e-postalar Mailpit'e gider. Canlıda gerçek sağlayıcının bilgilerini alan adıyla birlikte dolduracağım (#329).

| Ayar | Ne yazılır |
|---|---|
| `KEYCLOAK_SMTP_HOST`, `KEYCLOAK_SMTP_PORT` | Sağlayıcının sunucusu ve portu |
| `KEYCLOAK_SMTP_FROM` | Gönderen adres |
| `KEYCLOAK_SMTP_AUTH` | Sağlayıcı kullanıcı adı ve parola istiyorsa `true` |
| `KEYCLOAK_SMTP_USER`, `KEYCLOAK_SMTP_PASSWORD` | Sağlayıcının verdiği kullanıcı adı ve parola |
| `KEYCLOAK_SMTP_STARTTLS` | Bağlantı şifresiz açılıp sonra şifreleniyorsa `true`, genelde 587 portu |
| `KEYCLOAK_SMTP_SSL` | Bağlantı baştan şifreliyse `true`, genelde 465 portu |

Parola gönderilen bir hesapta son iki ayardan biri `true` olmalı, yoksa parola ağdan açık geçer. `KEYCLOAK_SMTP_STARTTLS` açıkken sunucu şifrelemeyi desteklemezse Keycloak e-postayı göndermiyor, bunu geçici bir Keycloak'ta denedim (31 Aralık 2026).

#### E-posta doğrulama

Yeni üye formda parola yazmaz. Önce e-postasındaki bağlantıyı açar, parolasını ondan sonra belirler. Bu sıra Keycloak 26.7'den beri varsayılan. Parola formda sorulsaydı, başkasının adresiyle üye olan kişi parolayı da kendisi koyardı ve adresin sahibi bağlantıya basınca o hesabı onaylamış olurdu.

Üye doğrulayana kadar token alamaz. Hoş geldin kredisi ilk istekte yazıldığı için doğrulamadan önce kredi de almaz. Servislerde bunun için ayrı bir denetim yok, `verifyEmail` ayarını `tests/infra/test_keycloak_realm.py` koruyor. Keycloak realm dosyasını yalnızca realm yokken okuduğu için canlıda ayarı ayrıca kontrol etmek gerekiyor (#326).

Realm'i #992'den önce yüklediysen doğrulama kapalıdır. Bu komutla açılır, kullanıcılar silinmez. E-postası doğrulanmamış eski üyelerden bir sonraki girişlerinde doğrulama istenir:

```powershell
docker compose exec keycloak sh -c 'cd /tmp; k=/opt/keycloak/bin/kcadm.sh; c=/tmp/kcadm.config; q=$(printf \\042); $k config credentials --config $c --server http://localhost:8080 --realm master --user admin --password $KC_BOOTSTRAP_ADMIN_PASSWORD && $k update realms/codit --config $c -s verifyEmail=true -s accessCodeLifespanUserAction=1800 -s attributes.${q}actionTokenGeneratedByUserLifespan.verify-email${q}=86400; rm -f $c'
```

#### Realm'i #972'den önce yüklediysen

Realm'i #972'den önce yüklediysen e-posta ayarı kendiliğinden gelmez. Realm'i silmeden eklemek için önce konteynerleri aç:

```powershell
docker compose --profile auth up -d --wait keycloak mailpit
```

Sonra e-posta temasını seç, ardından [`update-settings`](#ayarları-çalışan-realme-uygulamak) komutunu çalıştır. Kullanıcılar silinmez:

```powershell
docker compose exec keycloak sh -c 'cd /tmp; k=/opt/keycloak/bin/kcadm.sh; c=/tmp/kcadm.config; $k config credentials --config $c --server http://localhost:8080 --realm master --user admin --password $KC_BOOTSTRAP_ADMIN_PASSWORD && $k update realms/codit --config $c -s emailTheme=codit -s actionTokenGeneratedByUserLifespan=900; rm -f $c'
```

### Yönetici olay kaydı

Keycloak'ta yapılan her yönetim değişikliği Keycloak'ın kendi veritabanına yazılır: kimin yaptığı, ne zaman yaptığı ve neyi değiştirdiği. Yönetim ekranından, `scripts/keycloak_admin.py` ile ya da `account` servisinden yapılan değişikliklerin hepsi buraya düşer. Panelin işlem geçmişi ise ayrı bir kayıttır ve servislerde durur ([ADR 0008](../docs/adr/0008-admin-denetim-kaydi.md)).

Kaydı görmek için yönetim ekranında `codit` realm'ini seç, soldaki "Events" sayfasında "Admin events" sekmesini aç. Parolalar kayda geçmez, ama üyenin adı ve e-postası geçebilir. Bu yüzden kayıt 20 gün sonra silinir. Nedeni [DATA_RETENTION.md](../docs/DATA_RETENTION.md) dosyasında.

Realm'i #1110'dan önce yüklediysen kayıt kapalıdır. [Ayarları çalışan realm'e uygulamak](#ayarları-çalışan-realme-uygulamak) bölümündeki komutla açılır.

### Panelin giriş teması

Site ve panel aynı realm'i kullandığı için "Üye ol" panelin giriş sayfasında da çıkıyordu. Realm'deki `registrationAllowed` ayarını kapatamam, çünkü siteye üye olunabilmesi gerekiyor. Bu yüzden yalnızca `codit-admin` istemcisine ayrı bir giriş teması verdim. İstemcinin `login_theme` ayarı, realm'in temasının yerine geçer.

`infra/keycloak/themes/codit-admin` teması `codit` temasından türer. Sayfanın başlığını "Yönetim paneline giriş" yapar ve "Üye ol" bölümünü CSS ile gizler. Diğer her şey `codit` temasından gelir. Oradaki `theme.properties` dosyasına yeni bir stil eklersem bu temanın `styles` satırına da yazarım, test ikisini karşılaştırır.

Tema yalnızca bağlantıyı gizler, kaydı kapatmaz. Kayıt adresini panelin istemcisiyle elle açan biri yine üye olabilir. Keycloak belgesinde kaydı tek bir istemci için kapatan hazır bir ayar bulamadım. Böyle üye olan kişi normal bir site üyesi olur ve panele giremez, çünkü paneli admin rolü korur.

Realm'i #304'ten önce yüklediysen temayı realm'i silmeden açabilirsin, kullanıcılar yerinde kalır. Önce konteyneri yeni temayla kur. Bu komut Keycloak'ı yeniden başlatır:

```powershell
docker compose --profile auth up -d --wait keycloak
```

Sonra temayı istemciye yaz. Komut istemcinin diğer ayarlarını değiştirmez:

```powershell
docker compose exec keycloak sh -c 'cd /tmp; k=/opt/keycloak/bin/kcadm.sh; c=/tmp/kcadm.config; $k config credentials --config $c --server http://localhost:8080 --realm master --user admin --password $KC_BOOTSTRAP_ADMIN_PASSWORD && id=$($k get clients --config $c -r codit -q clientId=codit-admin --fields id --format csv --noquotes) && $k update clients/$id --config $c -r codit -s attributes.login_theme=codit-admin; rm -f $c'
```

### Kayıt formundaki onay kutuları

Kutular realm dosyasındaki kullanıcı profilinde tanımlı (`signup_terms`, `signup_privacy_notice`, `signup_product_improvement`). Cümleleri temanın `messages_tr.properties` dosyasında. Neden böyle çalıştıkları ADR 0013'te.

Bir metnin yeni sürümü çıkınca realm dosyasında o kutunun üç yerindeki sürümü (`options`, `inputOptionLabels` ve bağlantının adresi) `compose.yaml`'daki sürümle aynı yaparım. `tests/infra/test_signup_form.py` ikisinin aynı olduğunu denetler.

Bağlantıların adresi `baseUrl` ve `redirectUris` gibi `WEB_URL`'den gelir.

Realm'i #286'dan önce yüklediysen ya da kutuları değiştirdiysen, yeni formu [aşağıdaki komutla](#ayarları-çalışan-realme-uygulamak) realm'i silmeden yükleyebilirsin.

### Ayarları çalışan realm'e uygulamak

Keycloak realm dosyasını yalnızca ilk kurulumda okur. Sitenin ya da panelin adresi, e-posta hesabı, olay kaydı ya da kayıt formu sonradan değişirse bu komut değişikliği çalışan realm'e yazar. Kullanıcılar ve açık oturumlar yerinde kalır:

```powershell
uv run python scripts/keycloak_admin.py update-settings
```

Komut değerleri `docker compose`'un Keycloak'a vereceği ayarlardan alır, yani `.env`'i değiştirmek yeter. Ekrana neyin değiştiğini yazar, parolayı yazmaz. İkinci kez çalıştırmanın zararı yok. Keycloak kayıtlı e-posta parolasını göstermediği için komut parolanın değişip değişmediğini bilemez ve onu her seferinde yeniden yazar.

Bu ayarları yönetim ekranından elle değiştirdiysen komut onları dosyadaki hale döndürür. Diğer ayarlara dokunmaz. Giriş akışlarını `update-login`, `account`'un yetkilerini `update-permissions` günceller.

Betik Keycloak'a `http://127.0.0.1:8080` adresinden bağlanır. Keycloak başka bir adresteyse onu `KEYCLOAK_URL` ortam değişkenine yaz. Betik yönetici parolasını o adrese gönderdiği için sunucuda çalıştır ya da `https` adresi kullan.

### Realm dosyasını değiştirince

Realm'i #195'ten önce yüklediysen aşağıdaki gibi yeniden yükle. Yoksa onaylar token'a girmez ve `chat` her mesajı `403 consent_required` ile reddeder.

Keycloak realm dosyasını yalnızca realm henüz yokken yükler. Realm varsa dosyadaki değişikliği görmez. Adres, e-posta, olay kaydı ve kayıt formu için yukarıdaki komut yeter. Başka bir değişikliği yüklemek için realm'i silip Keycloak'ı yeniden başlatmak gerekir. Bu, ekranda yapılmış değişiklikleri ve kayıt olmuş kullanıcıları da siler. Yerelde bunun bir sakıncası yok.

Realm'i yönetim ekranından silmek için soldaki menüden "Manage realms" sayfasını aç ve listeden `codit`'e tıkla. Sonra "Realm settings" sayfasında sağ üstteki "Action" menüsünden "Delete" de. Silme bitince Keycloak'ı yeniden başlat:

```
docker compose --profile auth restart keycloak
```

Yeni bir servis istemcisi eklendiyse (ör. `chat`) önce `.env`'e istemcinin sırrını yaz. Sırrı yazmadan `docker compose` komutları çalışmaz, çünkü compose eksik sırrı açılışta yakalıyor. Sonra realm'i yukarıdaki gibi sil ve Keycloak'ı `restart` ile değil, şu komutla aç:

```
docker compose --profile auth up -d keycloak
```

`restart` konteyneri eski ayarlarıyla başlatır ve `.env`'e yeni yazılan sırrı görmez. `up -d` ayar değiştiyse konteyneri yeniden kurar.

### Yönetim panelinin istemcisini eklemek

Realm'i `codit-admin` istemcisinden önce yüklediysen onu realm'i silmeden ekleyebilirsin, kullanıcılar yerinde kalır. Önce `.env`'e `KEYCLOAK_PANEL_CLIENT_SECRET`, `ADMIN_URL` ve `ADMIN_SESSION_SECRET` satırlarını yaz, örnekleri `.env.example`'da. Sonra Keycloak'ı yeni sırla aç:

```powershell
docker compose --profile auth up -d --wait keycloak
```

Aşağıdaki komut istemciyi realm dosyasından okuyup ekler ve `codit-web`'in token'ından admin rolünü çıkarır. Sırrı konteynerin içinden alır, ekrana yazmaz:

```powershell
uv run python -c "import json; c = next(c for c in json.load(open('infra/keycloak/realm/codit-realm.json', encoding='utf-8'))['clients'] if c['clientId'] == 'codit-admin'); del c['secret'], c['baseUrl'], c['redirectUris'], c['authenticationFlowBindingOverrides']; print(json.dumps(c))" | docker compose exec -T keycloak sh -c 'cd /tmp; LC_ALL=C sed s/^[^{]*// > panel.json; k=/opt/keycloak/bin/kcadm.sh; c=/tmp/kcadm.config; $k config credentials --config $c --server http://localhost:8080 --realm master --user admin --password $KC_BOOTSTRAP_ADMIN_PASSWORD && $k create clients --config $c -r codit -f panel.json -s secret=$KEYCLOAK_PANEL_CLIENT_SECRET && id=$($k get clients --config $c -r codit -q clientId=codit-web --fields id --format csv --noquotes) && (echo [; $k get roles/user --config $c -r codit; echo ]) | $k create clients/$id/scope-mappings/realm --config $c -r codit -f - && $k update clients/$id --config $c -r codit -s fullScopeAllowed=false; rm -f $c panel.json'
```

Komutu ikinci kez çalıştırırsan istemci zaten var diye hata verir ve hiçbir şeyi değiştirmez.

Bu komut istemciyi adresi ve telefon kodu olmadan ekler. Ardından yukarıdaki `update-settings` ve aşağıdaki `update-login` komutlarını da çalıştır. `update-settings` çalışmadan panele giriş yapılamaz.

### Yöneticinin iki adımlı girişi

Yönetici panele girerken paroladan sonra telefonundaki doğrulama uygulamasının kodunu da girer. İlk girişinde sayfadaki kareyi uygulamaya okutup telefonunu tanıtır. Siteye normal girişte kod sorulmaz. Akışlar realm dosyasının `authenticationFlows` bölümündedir.

Realm'i #306'dan önce yüklediysen akışları realm'i silmeden şu komutla kurabilirsin. Kullanıcılar yerinde kalır:

```powershell
uv run python scripts/keycloak_admin.py update-login
```

Komutu ikinci kez çalıştırmanın zararı yok, yalnızca eksik olanı tamamlar. Yarıda kalırsa eski giriş çalışmayı sürdürür, komutu yeniden çalıştırman yeter. Kullanılan bir akış dosyadakinden farklıysa komut ona dokunmaz ve durur. O zaman realm'i silip yeniden yükle ya da akışı yönetim ekranından düzelt.

Telefonunu kaybeden yönetici için:

```powershell
uv run python scripts/keycloak_admin.py reset-phone ad@ornek.com
```

Bu komut hesabın telefonunu ve parolasını siler, açık oturumlarını kapatır. Yönetici sonra giriş sayfasındaki "Parolanı mı unuttun?" bağlantısıyla yeni parola koyar ve panele girip yeni telefonunu tanıtır. Parolayı da siliyorum, çünkü yalnızca telefon silinseydi parolayı bilen ilk kişi kendi telefonunu tanıtabilirdi. Komutu çalıştırmadan önce isteyenin gerçekten o yönetici olduğundan emin ol.

İlk yöneticiyi açmak ya da hiç yönetici kalmadıysa yenisini eklemek için:

```powershell
uv run python scripts/keycloak_admin.py grant-admin ad@ornek.com
```

Kişi önce siteye üye olmalı, e-postasını doğrulamalı ve siteye bir kez girmiş olmalı. Komut eski parolasını ve telefonunu siler. Kişi giriş sayfasındaki "Parolanı mı unuttun?" bağlantısıyla yeni parola koyar ve panelde telefonunu tanıtır. Bu yüzden Keycloak'ın e-posta gönderebiliyor olması gerekir. Zaten yönetici olan kişide hiçbir şey değişmez. Komut işlem geçmişine kayıt yazmaz.

Beş yanlış denemeden sonra Keycloak hesabı bir süre kilitler. Beklemeden açmak için:

```powershell
uv run python scripts/keycloak_admin.py unlock ad@ornek.com
```

Kurtarma kodlarını (`CONFIGURE_RECOVERY_AUTHN_CODES`) açma. Denediğimde kod sayfası yalnızca parolayla açılıyordu, yani ikinci adım atlanıyordu.

### media-jobs istemcisini eklemek

Realm'i `media-jobs` istemcisinden önce yüklediysen onu realm'i silmeden ekleyebilirsin. Önce `.env`'e `KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET` satırını yaz, örneği `.env.example`'da. Sonra Keycloak'ı yeni sırla aç:

```powershell
docker compose --profile auth up -d --wait keycloak
```

Aşağıdaki komut istemciyi realm dosyasından okuyup ekler. Sırrı konteynerin içinden alır, ekrana yazmaz:

```powershell
uv run python -c "import json; c = next(c for c in json.load(open('infra/keycloak/realm/codit-realm.json', encoding='utf-8'))['clients'] if c['clientId'] == 'media-jobs'); del c['secret']; print(json.dumps(c))" | docker compose exec -T keycloak sh -c 'cd /tmp; LC_ALL=C sed s/^[^{]*// > istemci.json; k=/opt/keycloak/bin/kcadm.sh; c=/tmp/kcadm.config; $k config credentials --config $c --server http://localhost:8080 --realm master --user admin --password $KC_BOOTSTRAP_ADMIN_PASSWORD && $k create clients --config $c -r codit -f istemci.json -s secret=$KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET; rm -f $c istemci.json'
```

Komutu ikinci kez çalıştırırsan istemci zaten var diye hata verir ve hiçbir şeyi değiştirmez.

### Önceden açılmış bir PostgreSQL'de

`keycloak` veritabanını PostgreSQL'in başlangıç betiği açar. Betik yalnızca ilk açılışta çalışır. PostgreSQL'in verileri Keycloak eklenmeden önce oluştuysa veritabanını bir kez elle açmak gerekir. Önce `.env`'e `KEYCLOAK_DB_PASSWORD` satırını ekle, sonra PowerShell'de:

```powershell
$pw = (Select-String -Path .env -Pattern '^KEYCLOAK_DB_PASSWORD=(.*)$').Matches[0].Groups[1].Value
"CREATE ROLE keycloak LOGIN PASSWORD '$pw'; CREATE DATABASE keycloak OWNER keycloak; REVOKE ALL ON DATABASE keycloak FROM PUBLIC;" | docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U postgres
```

## LiteLLM

LiteLLM model geçididir. `model` servisi metin isteklerini ona gönderir, o da isteği doğru sağlayıcıya iletir. Sağlayıcı anahtarları yalnızca LiteLLM'de durur. Ayarları ve gerçek modeller `infra/litellm/config.prod.yaml` dosyasında. Yerelde okunan `config.yaml` onu içine alır ve üstüne sahte modelleri ekler. Canlıda yalnızca ilki var, sahte modeller oraya gitmez. Veritabanında ne tuttuğu, tekrar denemeyi neden yapmadığı ve harcama tavanının nerede durduğu ADR 0010'da anlatılıyor.

Dört sağlayıcı tanımlı: OpenAI, Anthropic, Google ve DeepSeek. Anahtarları `.env`'e yazılmaz, panelde Sağlayıcılar sayfasından girilir. Anahtarı girilmeyen sağlayıcının modelleri hata verir. Dokuz sahte model anahtar istemez, sağlayıcıya gitmez ve para harcamaz.

Yeni bir model eklemek için dosyayı değiştirmek gerekmez. `openai/*` gibi satırlar sağlayıcının bütün modellerini tanıtır. Modeli panelden, "Sağlayıcıdaki model adı" alanına `openai/gpt-6-sol` gibi önekli adını yazarak eklerim. Google'ın öneki `gemini/`. Panelden eklenip açılmayan bir modeli kullanıcılar göremez.

`.env`'inde eskiden kalan `OPENAI_API_KEY` satırı artık okunmuyor. Anahtarı panelden girdikten sonra satırı silebilirsin.

LiteLLM model listesini hazırlarken OpenAI'a anahtarın hangi modelleri açtığını sorar (`check_provider_endpoint`). Bu istek ücretsizdir. Paneldeki "Dene" modeli bu listede arar, bulamazsa modele hiç gitmez.

`gpt-6-luna` ayrı bir satırda duruyor, çünkü onu kataloğa öneksiz adıyla ekledim ve açılmış bir modelin adı değişmiyor. Diğer OpenAI modelleri `openai/*` satırını kullanıyor.

Düşünme ayarı bu dosyada durmaz. Yeri model kataloğu, `model` servisi onu her isteğe ekliyor. Dosyada da bir ayar olsaydı katalogdaki boş ayarın yerine sessizce geçerdi ve kullanım kaydı modelin gerçek ayarını göstermezdi. `tests/infra/test_litellm_thinking.py` dosyaya ayar yazılmadığını denetliyor.

Hangi ayarın sağlayıcıya ne olarak gittiğini LiteLLM v1.113.1 ve gelen isteği yazan sahte bir sağlayıcıyla denedim:

| İstekteki ayar | Luna | Terra | Sol |
|---|---|---|---|
| yok | ayar gitmiyor | ayar gitmiyor | ayar gitmiyor |
| `none` | `none` | `none` | LiteLLM `400` dönüyor |
| `low` | `low` | `low` | `low` |
| `medium` | `medium` | `medium` | `medium` |

Ayar gitmeyince firmanın varsayılanı geçerli oluyor.

Desteklenmeyen ayarı sessizce atan `drop_params` seçeneğini açmadım. Açsaydım Sol `none` ayarını yok sayar, ben de düşünmediğini sanırdım. Claude ve Gemini satırlarında yalnızca `store` alanını çıkarıyorum. O iki firma bu alanı tanımıyor ve LiteLLM bütün istekleri reddediyordu.

Claude isteğinin LiteLLM'den doğru geçtiğini `uv run python scripts/litellm_claude_check.py` dener. Sahte bir sunucu kullanır, para harcamaz. LiteLLM'in sürümünü değiştirince bunu da çalıştırırım.

Yanlış model adını, reddedilen isteği, çöken ve susan modeli birbirinden ayırabildiğimi `uv run python scripts/litellm_errors_check.py` dener. O da sahte modelleri kullanır. LiteLLM'in sürümünü değiştirince bunu da çalıştırırım.

Açmak için:

```
docker compose --profile llm up -d
```

İlk açılış bir dakika kadar sürer. `docker compose ps` çıktısında `healthy` yazınca hazırdır.

Adresi `127.0.0.1:4000`. Her istek `.env`'deki `LITELLM_MASTER_KEY` ile gelir, anahtarsız istek `401` alır. Sahte modeli PowerShell'den denemek için:

```powershell
$key = (Select-String -Path .env -Pattern '^LITELLM_MASTER_KEY=(.*)$').Matches[0].Groups[1].Value
$body = '{"model": "fake-chat", "max_tokens": 100, "messages": [{"role": "user", "content": "Merhaba"}]}'
$r = Invoke-WebRequest -UseBasicParsing -Uri http://127.0.0.1:4000/v1/chat/completions -Method Post -Headers @{ Authorization = "Bearer $key" } -ContentType 'application/json' -Body $body
([Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray()) | ConvertFrom-Json).choices[0].message.content
```

Ekranda sahte modelin cevabı görünür. Son satır cevabı UTF-8 olarak okuyor. Windows PowerShell 5.1'in `Invoke-RestMethod` komutu bu cevaptaki Türkçe harfleri bozuk gösteriyor, bu yüzden onu kullanmadım. İstek gövdesine `"stream": true` eklenirse cevap parça parça (SSE) gelir. Bunu görmek için `curl.exe -N` kullanılabilir.

On iki sahte metin modeli var:

| Model | Ne yapar |
|---|---|
| `fake-chat` | Kısa bir örnek cevap döner. Cevabı LiteLLM kendisi üretir. |
| `fake-detailed` | Başlığı, listesi, tablosu ve kodu olan uzun bir örnek cevap döner. |
| `fake-slow` | 40 saniye boyunca yarım saniyede bir kelime gönderir. Kopan bağlantıyı ve kapanışı bununla deniyorum. |
| `fake-error` | Hiç başlamadan `503` döner. |
| `fake-cut` | Beş kelimeden sonra bağlantıyı kapatır. |
| `fake-reject` | İçerik kuralına takılmış gibi `400` döner. |
| `fake-reject-late` | Akışı açar, reddi metinden önce akışın içinde bildirir. |
| `fake-silent` | Hiçbir şey göndermeden 10 dakika bekler. Susan modelden yedeğe geçişi bununla deniyorum. |
| `fake-busy-pair` | Aynı adla iki hesabı var. Biri hep `429` döner, diğeri bir saniye sonra cevap verir. |
| `fake-down-pair` | Bunun da iki hesabı var. Biri hep `503` döner, diğeri bir saniye sonra cevap verir. |
| `fake-new` | Kısa bir cevap döner. Panelden model eklemeyi bununla deniyorum. |
| `fake-demo` | Kısa bir cevap döner. Yönetime yapacağım gösterimde panelden ekleyeceğim. |

Sekiz de sahte görsel modeli var. Cevabı `fake-provider` üretir: küçük, tek renkli bir PNG ve OpenAI'ınki gibi boyuta ve kaliteye göre sabit token sayıları, ya da OpenAI'ın biçiminde bir hata. LiteLLM'in döndüğünü de yazdım (LiteLLM 1.114.2).

| Model | Ne yapar | LiteLLM'in cevabı |
|---|---|---|
| `fake-image` | Görseli ve token sayılarını döner. | `200` |
| `fake-image-no-usage` | Görseli döner ama token sayısı göndermez. LiteLLM o zaman sayıları 0 yazar. | `200` |
| `fake-image-reject` | OpenAI'ın içerik kuralına takılan isteği gibi `400` döner. | `400`, `image_generation_user_error` |
| `fake-image-slow` | 40 saniye bekler, sonra görseli döner. | `200` |
| `fake-image-error` | Sağlayıcının kendi hatası gibi `500` döner. | `500`, `internal_server_error` |
| `fake-image-busy` | Dakikalık görsel sınırı dolmuş gibi `429` döner. | `429`, `throttling_error` |
| `fake-image-cut` | İsteği okur, cevap vermeden bağlantıyı kapatır. | `500`, `internal_server_error`: sağlayıcının hatasından ayırt edilemez |
| `fake-image-hang` | 10 dakika bekler. Çökme ve süre denemeleri içindir. | Cevap gelmez |

LiteLLM görsel isteğini hiçbir hatada tekrar etmez. Etseydi bir görselin parası iki kez ödenirdi. Bunu ve isteğin metninin LiteLLM'in log'una yazılmadığını `scripts/litellm_image_check.py` dener. LiteLLM'in sürümünü değiştirince bu betiği de çalıştırırım. `fake-provider` her görsel isteği gelince `<model> received` satırını yazar, betik tekrarları bu satırlardan sayar.

Görsel modelini PowerShell'den denemek için (`$key` yukarıdaki gibi okunur):

```powershell
$body = '{"model": "fake-image", "prompt": "deneme", "size": "1024x1024", "quality": "low", "n": 1}'
$r = Invoke-WebRequest -UseBasicParsing -Uri http://127.0.0.1:4000/v1/images/generations -Method Post -Headers @{ Authorization = "Bearer $key" } -ContentType 'application/json' -Body $body
($r.Content | ConvertFrom-Json).usage
```

Ekranda `input_tokens 34`, `output_tokens 272` görünür. Görselin kendisi `data[0].b64_json` alanındadır.

`fake-slow`, `fake-error`, `fake-cut` ve iki hesaplı modeller kataloğa kapalı eklenir, yoksa kullanıcının model listesinde görünürlerdi. Denemek için panelden açarım. Sahte görsel modellerinden yalnızca `fake-image` açık gelir. Diğer yedisi aynı fiyat ve ölçülmüş boyut tablosuyla kapalı gelir. Birini denemek için önce panelde açarım, sonra görsel kuralına seçerim. Kural kapalı modeli kabul etmez.

`fake-new`, `fake-demo`, `fake-reject`, `fake-reject-late` ve `fake-silent` başlangıçta katalogda yoktur, panelden eklenir. Katalogdan model silinmediği için ilk ikisini ayırdım, denemem gösterimdeki adı harcamasın diye.

Kapalı gelen bu beş modelin cevabını `fake-provider` üretir (`infra/fake-provider/server.py`). LiteLLM ona gerçek bir sağlayıcıya gider gibi gider. Dışarıya port açmaz. `docker compose logs fake-provider` her isteğin nasıl bittiğini gösterir. `fake-slow disconnected` satırı, cevap durdurulunca sağlayıcıya giden çağrının da kesildiğini söyler.

### İçerik denetiminin modeli

İçerik denetimi `omni-moderation-latest` modeline gider (#368). Bu model kataloğa girmez ve router onu hiç seçmez, çünkü cevap üretmiyor. İsteği model servisi doğrudan çağırır, kullanıcının mesajı modele gitmeden önce. Çağrı ücretsizdir, gerçek bedeli gecikmedir. Anahtarını panelden girilen OpenAI anahtarından alır.

Dört sahte denetim modeli var ve cevaplarını `fake-provider` üretir. Puanı isteğin metni söylüyor: metinde `skor:0.42` gibi bir ifade varsa her kategoriye o puan yazılır, yoksa hepsine sıfır. Gerçek bir modelden puan beklemek yerine böyle yaptım, çünkü eşiğin iki yanını da denemem gerekiyor ve gerçek modelin hangi metne kaç vereceğini önceden bilemem.

| Model | Ne yapar |
| --- | --- |
| `fake-moderation` | Metindeki puanı döner, yoksa temiz cevap verir. |
| `fake-moderation-error` | 503 döner, denetim servisi çökmüş gibi. |
| `fake-moderation-slow` | 40 saniye bekler, sonra temiz cevap döner. |
| `fake-moderation-short` | Kategorilerin birini hiç göndermez, sağlayıcı adını değiştirmiş gibi. |

Son modeli, sağlayıcının kategori adlarını değiştirdiği durumu denemek için koydum. O zaman puan sessizce sıfır görünür ve konu açık sanılırdı, oysa artık hiç denetlenmiyordur. Model servisi eksik kategoriyi kesinti sayıyor.

İki dosyadan birini değiştirdikten sonra LiteLLM'i yeniden başlatmak gerekir:

```
docker compose --profile llm restart litellm
```

`.env`'deki anahtarı değiştirince `restart` yetmez, çünkü konteyner eski değeri taşır. Onu bu komut yeniler:

```
docker compose --profile llm up -d --no-deps litellm
```

### LiteLLM'in veritabanı

LiteLLM `litellm` veritabanında yalnızca sağlayıcı anahtarlarını tutar. Onları `.env`'deki `LITELLM_SALT_KEY` ile şifreler. Bu anahtarın bir kopyasını parola yöneticisinde sakla. Kaybolursa kayıtlı anahtarlar okunamaz, panelden yeniden girilmeleri gerekir. Değiştirmek için de önce kayıtlı anahtarlar silinir, sonra yeni değer yazılır ve anahtarlar yeniden girilir.

PostgreSQL'in verileri LiteLLM'in veritabanı eklenmeden önce oluştuysa onu bir kez elle açmak gerekir. Önce `.env`'e `LITELLM_DB_PASSWORD` ve `LITELLM_SALT_KEY` satırlarını ekle, sonra PowerShell'de:

```powershell
$pw = (Select-String -Path .env -Pattern '^LITELLM_DB_PASSWORD=(.*)$').Matches[0].Groups[1].Value
"CREATE ROLE litellm LOGIN PASSWORD '$pw'; CREATE DATABASE litellm OWNER litellm; REVOKE ALL ON DATABASE litellm FROM PUBLIC;" | docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U postgres
```

LiteLLM tablolarını ilk açılışta kendisi kurar. Ardından `litellm-keys` adımı servislerin dar yetkili anahtarlarını kurar ve kapanır. `.env`'de `LITELLM_MODEL_KEY` ve `LITELLM_MEDIA_JOBS_KEY` satırları olmalı. Birini değiştirince önce bu adım, sonra o anahtarı kullanan servis yeniden açılır:

```
docker compose --profile llm up -d --force-recreate --no-deps litellm-keys
```

Bir servis LiteLLM'den `401` alıyorsa önce bu adımın çıktısına bakılır: `docker compose --profile llm logs litellm-keys`.

Anahtarların hangi uçlara gidebildiği `infra/litellm/keys.py` dosyasında yazıyor. Bu liste değişince de adımı yeniden çalıştırmak gerekir, yoksa servis yeni uçtan `403` alır. İçerik denetiminde bunu fark etmek zordur: denetim cevap vermeyince metin denetlenmeden geçer, yalnızca `model`'in logunda `moderation.unavailable` satırı görünür.

Veritabanına mesaj yazılmadığını ve anahtarın şifreli durduğunu şu komut dener. LiteLLM'in sürümünü değiştirince bunu da çalıştırırım:

```
uv run python scripts/litellm_database_check.py
```

### Bir hesap bozukken denemek

Aynı modeli iki sağlayıcı hesabına dağıtmaya yük dengeleme deniyor. Gerçek bir ikinci hesabım henüz yok, bu yüzden hesaplardan biri bozulunca ne olduğunu sahte hesaplarla deniyorum. `fake-busy-pair` ve `fake-down-pair` bunun için var. Şu komut ikisine de 100'er istek gönderir ve kaçının cevaplandığını yazar:

```
uv run python scripts/account_pair_check.py
```

İstekler `chat`'in kullandığı uçtan geçer, yani `model` servisinin devre kesicisi de denenir. Aynı anda 20 istek gider, `--parallel 1` yazınca istekler sırayla gider. Cevapsız kalan istek varsa betik 1 koduyla kapanır. Devre kesici açıldıysa yeniden denemeden önce yarım dakika beklemek gerekir.

17 Aralık 2026'da 1, 20 ve 50 eşzamanlı istekle denedim, iki modelde de her seferinde 100 isteğin 100'ü cevaplandı. Bozuk hesaba giden istekleri `model` ikinci denemede kurtarıyor. Kuralı `services/model/SCHEMA.md`'de, "Yedek modele geçiş" başlığında.

Sahte hesapların `allowed_fails: 0` ayarı, hata veren hesabı ilk hatada 5 saniye dinlendirir. Varsayılan ayar `503`'te birkaç hata bekliyor.

## Her şeyin çalıştığını görmek

Bütün profilleri birden açıp parçaların birbirini gördüğünü şu iki komutla denetliyorum:

```
docker compose --profile "*" up -d --build --wait
uv run python scripts/smoke_check.py
```

`--profile "*"` bütün profilleri açar. `--wait` komutun bütün parçalar hazır olana kadar beklemesini sağlar. Betik altı kontrol yapar ve her biri için bir satır yazar:

| Kontrol | Neye bakar |
|---|---|
| Konteynerler | Her parça açık ve sağlıklı mı? Tek seferlik adımlar (`rabbitmq-setup`, `*-migrate`, `model-seed`) hatasız kapanmış mı? |
| Traefik | Traefik account, chat ve model'i `UP` görüyor mu? |
| Gateway | `127.0.0.1:8000`'e gelen istek doğru servise ulaşıyor mu? Uç henüz yazılmamış olabilir. Betik yalnızca cevabın Traefik'ten değil servisten geldiğine bakar. |
| Docker ağı | chat konteynerinin içinden LiteLLM'e, Keycloak'a ve dört servisin `/ready` ucuna ulaşılıyor mu? `/ready` her servisin kendi veritabanına ve Redis'e ulaştığını da gösterir. |
| Keycloak | chat kendi istemci sırrıyla servis token'ı alabiliyor mu? |
| RabbitMQ | `codit.events` exchange'i kurulu mu, altı worker da kendi kullanıcısıyla bağlı mı? |

Bir kontrol bile düşerse betik 1 koduyla kapanır. Hangi parçanın neden düştüğünü satırın kendisi söyler. Ayrıntı için `docker compose logs <parça>` kullanılır. Parçaları açtıktan hemen sonra çalıştırınca worker'lar RabbitMQ'ya henüz bağlanmamış olabilir. O zaman birkaç saniye sonra tekrar çalıştırmak yeter.

## Yük denemesi

Aynı anda çok kişi yazınca neyin tıkandığını ayrı bir kurulumda ölçüyorum. Komutlar ve sonuçlar [load-test/README.md](load-test/README.md) dosyasında.

## İmajların güvenlik taraması

Servislerin imajlarında benim kodumun yanında Debian'ın ve Python'un paketleri de var. Bu paketlerde bulunan güvenlik açıkları CVE numarasıyla herkese açık listelerde yayımlanır. [Grype](https://github.com/anchore/grype), imajdaki paketlerin sürümlerini bu listelerle karşılaştırır.

CI her PR'da, `main`'e her girişte ve haftada bir bütün servis imajlarını tarar. Haftalık tarama gerekli, çünkü kod hiç değişmese de yeni açıklar bulunuyor.

| Açık | CI ne yapar |
|---|---|
| Yüksek ya da kritik, düzeltmesi çıkmış | Kırmızı olur. |
| Yüksek ya da kritik, düzeltmesi çıkmamış | Geçer, açık listede görünür. Düzeltme çıkınca CI kendiliğinden kırmızı olur. |
| Orta ve altı | Geçer, açık listede görünür. |

Düzeltmesi olmayan açıkta CI'ı durdurmuyorum, çünkü o gün yapabileceğim bir şey yok. Sürekli kırmızı duran bir kontrole de bir süre sonra kimse bakmaz.

Araç olarak Grype'ı ve Trivy'yi karşılaştırdım. İkisi de ücretsiz ve aynı işi yapıyor. Trivy'nin GitHub eklentisine ve bir sürümüne Mart 2026'da saldırganlar [anahtar çalan kod koymuştu](https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23). Bu yüzden Grype'ı seçtim.

### CI kırmızı olunca

1. CI'daki "Düzeltilebilir yüksek ve kritik açık var mı" adımına bakarım. Paketin adı ve düzeltmenin geldiği sürüm orada yazar.
2. Türü `deb` olan paketlerin düzeltmesini Dockerfile'daki `apt-get upgrade` alır. CI imajı her seferinde sıfırdan derlediği için işi yeniden çalıştırmak çoğu zaman yeter.
3. Türü `python` olan paketi `uv lock --upgrade-package <ad>` ile güncellerim.
4. Türü `binary` olan `python`, Python'un kendisidir. Düzeltme yalnızca 3.13 ve sonrasında çıkmış olabilir. Proje 3.12'ye sabit olduğu için o zaman ya istisna yazarım ya da sürüm yükseltmeyi düşünürüm.
5. Hemen düzeltemiyorsam istisnayı gerekçesi ve yeniden bakacağım tarihle `.grype.yaml` dosyasına yazarım. İstisna o açığı listeden de gizler.

### Yerelde taramak

İlk tarama açık listesini indirdiği için birkaç dakika sürer. Liste `codit-grype-db` adlı Docker volume'unda kalır. PowerShell'de:

```
docker build --no-cache -f services/chat/Dockerfile -t codit-chat .
docker save codit-chat -o "$env:TEMP\codit-chat.tar"
docker run --rm -v "$env:TEMP\codit-chat.tar:/imaj.tar:ro" -v "${PWD}\.grype.yaml:/.grype.yaml:ro" -v codit-grype-db:/db -e GRYPE_DB_CACHE_DIR=/db anchore/grype:v0.122.1 docker-archive:/imaj.tar --only-fixed --fail-on high
```

Bütün açıkları görmek için sondaki `--only-fixed --fail-on high` yazılmaz.

Tarama yalnızca servislerin imajlarına bakar. PostgreSQL, Keycloak gibi hazır imajları ben derlemiyorum, onların yeni sürümlerini Dependabot takip ediyor.

## İmajların gönderilmesi

`main`'e giren her sürümün sekiz imajını CI GHCR'a, yani GitHub'ın imaj deposuna gönderiyor. Sunucu kodu derlemeyecek, hazır imajları buradan indirecek.

İmajların adı şöyle: `ghcr.io/zuhrekorhn/codit-ai/<ad>:<commit>`. Ad `account`, `billing`, `chat`, `media-jobs`, `model`, `usage`, `web` ya da `admin` oluyor. Commit 40 karakterlik tam numara. `latest` etiketi yok, çünkü hangi sürümün çalıştığını ondan anlayamam.

- Önce testler geçer, sonra imaj derlenir, açılıp denenir ve güvenlik taramasından geçer. Depoya giden imaj taranan imajın kendisidir.
- PR'lar depoya yazamaz. İzin yalnızca `main`'de çalışan işte var.
- Var olan bir etiketin üstüne yazmıyorum. Aynı çalışmayı tekrar başlatırsam yalnızca eksik kalan imajlar gider.
- Bir imaj depoya ilk kez gönderilirken GHCR `denied` diyebiliyor. İlk gönderimde altı imajda böyle oldu, başarısız işleri tekrar başlatınca hepsi geçti.
- Sekiz iş birbirinden bağımsız. Biri kırmızı olursa o sürümün depoda yedi imajı kalır. Bu yüzden bir sürümü kullanmadan önce sekizinin de orada olduğuna bakmak gerekiyor.

Repo herkese açık olduğu için imajları da herkes indirebiliyor, GitHub'a giriş yapmak gerekmiyor. Bu yüzden sunucuya da bir anahtar koymayacağım. İmajların içinde sır yok, ayarların hepsi konteyner açılırken veriliyor. İmaja sır koyan bir Dockerfile satırı yazılmamalı.

Bir sürümün sekiz imajını indirmek için PowerShell'de:

```
$commit = git rev-parse origin/main
"account", "billing", "chat", "media-jobs", "model", "usage", "web", "admin" | ForEach-Object { docker pull "ghcr.io/zuhrekorhn/codit-ai/${_}:$commit" }
```

Eski sürüme dönmek için aynı komutu eski commit'in numarasıyla çalıştırırım ve konteynerleri o imajlarla açarım. Veritabanı geri dönmez, bu yüzden bir migration eski kodu bozmayacak şekilde yazılmalı. Sunucudaki dağıtımı ve otomatik geri dönüşü #326'da yapacağım.

## Yayına alma sırası

Yerelde bütün servisler birlikte güncellenir, sıra önemli değildir. Canlıda servisler tek tek güncellenir ve bir süre eski sürümle yeni sürüm yan yana çalışır. Bir servis, diğerinin henüz göndermediği bir alanı zorunlu tutuyorsa o arada hata çıkar.

Bir güncellemenin adımları [KURULUM.md](../docs/KURULUM.md#3-yeni-sürüme-geçmek)'de. Aşağıdaki tablo o sıraya ek olarak uyulması gereken değişiklikleri tutar.

Kuralım şu: yeni bir alanı önce gönderen servisi güncellerim, sonra okuyan servisi. Geri alırken sıra tersine döner.

| Değişiklik | Önce | Sonra | Sıra bozulursa |
|---|---|---|---|
| `system_prompt_version` (#169) | `model` | `chat`, `chat-worker` | Yeni `chat`, eski `model`'in son olayını okuyamaz. Cevaplar `interrupted` hatasıyla biter. |
| `model.tried` olayında `latency_ms` boş olabilir (#407) | `usage-worker` | `model` | Eski `usage-worker` yarıda kalan denemenin olayını işleyemez, olay ölü mektup kuyruğuna düşer. |
| Mesaj olaylarında `fallback_from_cost` (#754) | `usage` migration'ı, `usage-worker` | `chat` ile `chat-worker`, en son `model` | Hata çıkmaz. Yedeğe geçilen istekte iki modelin tutarı da cevabı veren modele yazılır ve sonradan ayrılamaz. |
| Şikâyet listesi (#980) | `chat` | `admin` | Yeni panelin Şikâyetler sayfası uçları bulamaz ve şikâyetlerin okunamadığını yazar. |
| Cevabı şikâyet etme (#978) | `chat` migration'ı, `chat-worker` | `chat`, sonra `web` | Eski `chat-worker` şikâyeti olan sohbeti kalıcı silemez. Yenilenince kaldığı yerden siler. |
| `billing.events` kuyruğuna `model.tried` bağlandı (#830) | `billing-worker` | `rabbitmq-setup` | Eski `billing-worker` bu olayı tanımaz, olay ölü mektup kuyruğuna düşer. |
| Kredi oranı (`credits_per_usd`, #958) | `billing` | `web` ve `admin` | Yeni arayüz eski `billing`'den oranı alamaz, krediler okunmaz. Yalnızca `billing` yenilenmişken eski panelden kredi verilemez, istek `422` alır. |
| Planlar ve ek paketler (#324) | `billing` | `admin` | Yeni panelin Abonelik paketleri sayfası uçları bulamaz ve paketlerin okunamadığını yazar. |
| Servislerin kendi RabbitMQ kullanıcısı (#1127) | `rabbitmq-setup` | bütün worker'lar birlikte | Kullanıcısı açılmamış worker bağlanamaz. Eski worker'ın gönderdiği olayda gönderenin adı yoktur, yeni worker onu ölü mektup kuyruğuna ayırır. |
| Üye engelleme (`blocked_at`, #368) | `account` ile `account-worker` | `admin` | Yeni panel eski `account`'tan bu alanı alamaz ve herkesi engelli gösterir. |

`usage` bu alan olmadan gelen olayı da kabul eder, onun sırası önemli değildir. Yalnızca migration'ı servisten önce çalışmalıdır. Canlıya ilk çıkıştan sonra böyle bir değişiklik yaparsam bu tabloya bir satır eklerim.

## Erişim

Bütün parçalar yalnızca bu bilgisayardan erişilebilir. Aynı ağdaki başka bir cihaz bağlanamaz.

Adres olarak `localhost` değil `127.0.0.1` yazılmalı. Windows `localhost`'u önce IPv6 adresine (`::1`) çeviriyor. Docker ise portları yalnızca IPv4 adresinde (`127.0.0.1`) açıyor. Bu yüzden `localhost` ile bağlanmaya çalışan bir araç cevap alamayıp zaman aşımına düşüyor.

## Komutlar

Repo kökünde çalıştırılır.

```
docker compose up -d                          # profilsiz parçaları arka planda açar
docker compose --profile "*" up -d --build --wait  # her şeyi açar, hepsi hazır olunca döner
docker compose --profile apps up -d --build   # Traefik'i, servisleri ve migration adımlarını da açar
docker compose --profile llm up -d            # LiteLLM'i de açar
docker compose --profile auth up -d           # Keycloak'ı da açar
docker compose --profile obs up -d            # izlemeyi (Grafana) de açar
docker compose --profile auth --profile obs up -d
docker compose ps                             # çalışanları ve sağlık durumlarını gösterir
docker compose logs -f <parça>                # bir parçanın logunu izler
docker compose down                           # durdurur, veriler kalır
docker compose down -v                        # durdurur ve verileri de siler
docker compose config                         # dosyanın geçerli olup olmadığını gösterir
```

`--profile` ile açılan bir parçayı durdurmak için `down` komutuna da aynı profil verilir.

## Bellek

Docker Desktop, Windows'ta WSL 2 sanal makinesinin içinde çalışır. Sanal makinenin kullanabileceği bellek `C:\Users\<kullanıcı>\.wslconfig` dosyasında sınırlanır. Bu dosya repoda değildir, her geliştirici kendi bilgisayarında ayarlar.

Önerilen ayar (16 GB bellekli bilgisayar için):

```ini
[wsl2]
memory=6GB
processors=8
```

Dosyayı değiştirdikten sonra Docker Desktop kapatılır, PowerShell'de `wsl --shutdown` çalıştırılır ve Docker Desktop yeniden açılır. Ayarın geçtiğini görmek için:

```
docker info --format "{{.MemTotal}}"
```

Bütün profiller birden açıkken 6 GB yetmezse önce `obs` kapatılır. İzleme konteyneri açıkken yaklaşık 550 MB bellek kullanıyor.
