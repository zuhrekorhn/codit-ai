# Kurulum ve güncelleme

Bu belge boş bir sunucuda sistemi açmayı, yeni sürüme geçmeyi ve sırları yönetmeyi adım adım anlatır. Bir şey bozulunca ne yapılacağı [DEVIR.md](DEVIR.md)'de. Parçaların ayrıntısı [infra/README.md](../infra/README.md)'de.

Komutların hepsi Linux sunucuda, repo klasöründe çalışır. Kendi bilgisayarında geliştirme ortamı açmak için bu belge değil, [infra/README.md](../infra/README.md#ilk-kurulum) gerekir.

Bağlantı verdiğim diğer belgelerdeki komutlarda `--profile apps` gibi bir ek varsa onu sunucuda yazma. Açılacak parçaları `.env` seçiyor, ek yazılınca compose hata verip duruyor.

Gerçek bir sunucuda henüz kurulum yapmadım, onu #326'da yapacağım. Canlı ayarı 31 Aralık 2026'da kendi bilgisayarımda, kendi ürettiğim bir sertifikayla açtım ve denedim.

## 1. Kurmadan önce hazır olması gerekenler

| Ne | Koşulu |
| --- | --- |
| Sunucu | 64 bit Intel ya da AMD işlemcili (x86-64) Linux. İmajlar yalnızca bu işlemci türü için derleniyor. Başlangıç önerim 4 çekirdek, 8 GB bellek ve 80 GB disk. Denememde bütün parçalar 6 GB'lık bir makineye sığdı ve 2 GB boş kaldı, ama yük altında ölçmedim (#370). |
| Programlar | Docker Engine, Docker Compose, git ve [uv](https://docs.astral.sh/uv/). Compose'un 5.8.1 sürümüyle denedim, o ya da daha yenisi olsun. Yedek ve Keycloak betikleri uv ile çalışıyor, Python'ı uv kendisi kurar. |
| Üç alan adı | Site, panel ve giriş sayfaları için birer ad. Üçünün de A kaydı sunucuyu gösterir. AAAA (IPv6) kaydı eklenmez. |
| Sertifika | Üç adı da kapsayan bir HTTPS sertifikası (`tls.crt`) ve anahtarı (`tls.key`). `tls.crt` ara sertifikaları da içerir. |
| E-posta sağlayıcısı | SMTP adresi, kullanıcı adı, parola ve gönderen adres. E-posta gitmeden ilk yönetici açılamaz. |
| Dosya deposu | S3 uyumlu bir depo, açılmış ve dışarıya kapalı bir bucket ve yalnızca o bucket'a erişen bir kimlik. Koşulları [ADR 0016](adr/0016-dosya-deposu.md)'da. Hangi depo olacağını henüz seçmedim. |
| Cloudflare Turnstile | Site için açık ve gizli anahtar. |
| Model sağlayıcısının anahtarı | En az bir tane, ör. OpenAI. Kurulumdan sonra panelden girilir. |

Güvenlik duvarında dışarıya yalnızca 80 ve 443 portları açılır. SSH yalnızca yöneten kişilere açık olmalı.

Sunucunun saati doğru olmalı. Servisler giriş token'ında en fazla 10 saniyelik saat farkını kabul ediyor. İki adımlı girişin kodu da saate bağlı. Şu komut `System clock synchronized: yes` yazmalı, `no` yazıyorsa ikinci komut eşitlemeyi açar:

```bash
timedatectl
sudo timedatectl set-ntp true
```

## 2. İlk kurulum

1. Repoyu indir ve çalıştıracağın sürüme geç. Sürüm, `main`'deki bir commit'in 40 karakterlik numarasıdır. O sürümün [sekiz imajının](../infra/README.md#imajların-gönderilmesi) da gönderilmiş olması gerekir, 5. adımdaki `pull` eksik olanı söyler:

   ```bash
   git clone https://github.com/zuhrekorhn/codit-ai.git
   cd codit-ai
   git checkout <commit>
   ```

2. Ayar dosyasını oluştur ve yalnızca kendine açık yap. Sonra boş yerleri doldur. Sırların nasıl üretildiği [aşağıda](#5-sırlar):

   ```bash
   cp .env.production.example .env
   chmod 600 .env
   ```

   `IMAGE_TAG`'e 1. adımdaki commit'in tam numarası yazılır. Kaybolursa veri okunamayacak üç anahtarı bu adımda parola yöneticisine de kaydet.

3. Sertifika klasörünü aç, sertifikayı içine `tls.crt` ve `tls.key` adıyla koy:

   ```bash
   mkdir -p infra/traefik/certs
   ```

4. Ayarları denetle. Eksik bir ayar varsa komut adını yazar, yoksa hiçbir şey yazmaz:

   ```bash
   docker compose config --quiet
   ```

5. İmajları indir ve bütün parçaları aç:

   ```bash
   docker compose pull
   docker compose up -d
   docker compose ps -a
   ```

   Açılış sırasını compose kendisi kuruyor: önce veritabanı, sonra `migrate` adımları, sonra servisler. `-migrate` ile bitenler, `rabbitmq-setup` ve `litellm-keys` işini yapıp kapanır, onlarda `Exited (0)` yazması doğru. Diğerlerinde `Up` yazmalı. Bir parça açılmadıysa nedeni log'undadır: `docker compose logs <parça>`.

6. Siteyi, paneli ve giriş sayfasını tarayıcıda aç. Üçü de `https` ile ve uyarısız açılmalı.

### İlk yönetici

Boş kurulumda hiç hesap yok. İlk yöneticiyi şöyle açarım:

1. Siteye normal bir üye gibi kaydol ve e-postana gelen bağlantıyla adresini doğrula. E-posta gelmiyorsa SMTP ayarlarına bak.
2. Siteye bir kez gir. Üyenin kaydı ilk girişte oluşuyor.
3. Sunucuda bu komutu çalıştır. Hesaba yöneticilik verir, eski parolasını siler:

   ```bash
   uv run python scripts/keycloak_admin.py grant-admin ad@ornek.com
   ```

4. Panelin adresini aç. Giriş sayfasındaki "Parolanı mı unuttun?" bağlantısıyla yeni parola koy, sonra ekrandaki kareyi telefonundaki doğrulama uygulamasına okut.

İkinci yöneticiyi de hemen ekle, onu panelin Yöneticiler sayfasından ekleyebilirsin. Tek yönetici telefonunu kaybederse panele kimse giremez, sunucudan komutla açmak gerekir.

### Sağlayıcı anahtarı, modeller ve kurallar

Sistem promptu, içerik denetiminin konuları ve sınırların başlangıç değerleri kurulumla gelir. Modeller ve kurallar gelmez. Onlar girilene kadar sohbet cevap vermez. Panelde sırasıyla:

1. **Sağlayıcılar:** Sağlayıcının anahtarını gir. İçerik denetimi OpenAI'ın anahtarıyla çalışıyor. OpenAI anahtarı yoksa mesajlar denetlenmeden modele gider, kullanıcının yüklediği görseller ise reddedilir.
2. **Modeller:** Modelleri fiyatlarıyla ekle ve etkinleştir. Girdiğim değerler [services/model/README.md](../services/model/README.md#gerçek-modeller)'de. Görsel modelinde fiyattan sonra bir de boyut tablosu doldurulur. Her satırı "Dene" ile ölçüp "ölçüldü" diye işaretlemeden model açılmaz. Her deneme bir görselin ücretini harcar.
3. **Yönlendirme kuralları:** Aşağıdaki kuralları yaz.

| Kural | Zorunlu mu | Yoksa ne olur |
| --- | --- | --- |
| Otomatik seçim | Evet | Model seçmeyen kullanıcı cevap alamaz. |
| Ücretsiz deneme | Misafir sohbeti açılacaksa | Misafir cevap alamaz. |
| Görsel | Görsel üretilecekse | Görsel istenemez. |
| Yönlendirici | Hayır | Sorunun türüne bakılmaz, her mesaja "Otomatik seçim"in modeli cevap verir. Düz yazıyla istenen görsel anlaşılmaz. |
| Uzun sohbet özeti | Hayır | Çok uzayan sohbetin eski kısmı özetlenmez. |

### Açmadan önce bakılacak ayarlar

Boş kurulumda şu değerler gelir. Hepsi panelden değişir:

| Ayar | Başlangıç değeri |
| --- | --- |
| Kimler üye olabilir | Herkes. Yalnızca şirket kullanacaksa bunu şirketin e-posta alan adıyla sınırla. |
| Misafir sohbeti | Kapalı |
| Günlük harcama freni | Toplam 5 dolar, ücretsiz kullanım için 2 dolar, ücretsiz her çalışma alanı için 0,10 dolar. Fren dolunca o gün yeni cevap verilmez. |
| Hoş geldin kredisi | Açık, 500 kredi |
| Abonelik ve ek paketler | Kapalı |

`.env`'deki `MEDIA_JOBS_DELETE_ORPHANS` ve `CHAT_REPUBLISH_PURGED` şirket dışından kullanıcı almadan önce `true` yapılır.

### Kurulumun bittiğini görmek

- Panelin Sistem sağlığı sayfasında sorun yazmıyor.
- Üye hesabıyla bir mesaj yazdım ve cevap geldi.
- Görsel kuralı varsa bir görsel istedim ve açıldı.
- Panelin Dashboard sayfasında bu iki kullanım görünüyor.
- [İlk yedeği](../infra/README.md#yedek-ve-geri-yükleme) aldım ve sunucunun dışına kopyaladım.

## 3. Yeni sürüme geçmek

Sıra önemli. Yeni kod yeni tabloyu bekler, eski worker da yeni olayı tanımaz. `docker compose up -d` tek başına bu sırayı uygulamaz, çünkü orada worker'lar `rabbitmq-setup`'ın bitmesini bekliyor. Canlıya çıktıktan sonra [Yayına alma sırası](../infra/README.md#yayına-alma-sırası) tablosuna da bak, geçtiğin sürüm için özel bir satır varsa ona uy.

Bu adımları yarıda bırakma. Bir adım hata verirse sonrakine geçme.

1. Yedek al. Bunu eski sürüm çalışırken yap, çünkü yedeğe o anki sürümün numarası yazılıyor:

   ```bash
   uv run python scripts/db_backup.py backup
   ```

2. Yeni sürüme geç. Geri dönebilmek için eski commit'in numarasını not et. `.env`'deki `IMAGE_TAG`'e de yeni numarayı yaz:

   ```bash
   git rev-parse HEAD
   git fetch
   git diff --stat HEAD <commit> -- infra compose.yaml compose.prod.yaml .env.production.example
   git checkout <commit>
   ```

   Üçüncü komut `infra/` altında, compose dosyalarında ve ayar örneğinde neyin değiştiğini gösterir. `compose.yaml`'da PostgreSQL'in ana sürümü değiştiyse (ör. 18'den 19'a) burada dur. Yeni sürüm eski veri klasörünü açamaz, o geçiş ayrıca planlanır. Örneğe yeni bir satır eklendiyse onu `.env`'e de ekle.

3. Ayarları denetle ve imajları indir. Bu sırada site eski sürümle çalışmayı sürdürür:

   ```bash
   docker compose config --quiet && docker compose pull
   ```

4. Veritabanlarını güncelle:

   ```bash
   for s in account billing chat media-jobs model usage; do
     docker compose run --rm --no-deps $s-migrate || break
   done
   ```

5. 2. adımda `infra/` ya da compose dosyaları değişmediyse bu adımı atla. Değiştiyse hazır parçaları yenile. İlk komut sürümü ya da ayarı değişenleri yeniden kurar. İkincisi ayar dosyalarını yeniden okutur, çünkü dosya değişince parça kendiliğinden yenilenmez. Site yaklaşık bir dakika kapalı kalır:

   ```bash
   docker compose up -d --no-deps --wait postgres redis rabbitmq keycloak litellm traefik
   docker compose restart traefik litellm keycloak
   docker compose up -d --no-deps --wait litellm keycloak
   docker compose up -d --no-deps --force-recreate litellm-keys
   ```

   `infra/keycloak/realm` değiştiyse Keycloak onu kendisi okumaz. Değişikliği [`update-settings`, `update-login` ya da `update-permissions`](../infra/README.md#ayarları-çalışan-realme-uygulamak) komutu uygular.

6. Olayları dinleyen worker'ları yenile, sonra kuyrukların düzenini yükle. Worker'lar önce yenilenmezse tanımadıkları olayı ölü mektup kuyruğuna ayırırlar:

   ```bash
   docker compose up -d --no-deps account-worker billing-worker chat-worker media-jobs-worker model-worker usage-worker
   docker compose up -d --no-deps rabbitmq-setup
   docker compose ps -a rabbitmq-setup
   ```

   Son komut `Exited (0)` yazmalı.

7. Servisleri yenile, hazır olmalarını bekle, en son siteyi ve paneli yenile:

   ```bash
   docker compose up -d --no-deps --wait account billing chat media-jobs model usage
   docker compose up -d
   ```

   Her servis tek kopya çalıştığı için yenilenirken birkaç saniye cevap vermez, o anda yazılan cevap yarıda kalabilir. Kesintisiz geçişi #326'da kuracağım.

8. Panelin Sistem sağlığı sayfasına bak ve siteden bir mesaj yaz.

### Eski sürüme dönmek

`git checkout` ile eski commit'e dön, `IMAGE_TAG`'e onun numarasını yaz ve `docker compose pull` çalıştır. `infra/` değiştiyse 5. adımı da tekrarla. Sonra güncellemenin tersine, önce arayüzü, en son worker'ları geri al:

```bash
docker compose up -d --no-deps --wait web admin
docker compose up -d --no-deps --wait account billing chat media-jobs model usage
docker compose up -d --no-deps account-worker billing-worker chat-worker media-jobs-worker model-worker usage-worker
```

Burada düz `docker compose up -d` çalıştırma. O komut eski sürümün `migrate` adımlarını da başlatır. Veritabanı yeni sürümde kaldığı için o adımlar hata verir ve servisler açılmaz.

Yeni sürüm bir kuyruğa yeni bir olay türü bağladıysa eski worker onu tanımaz ve olay ölü mektup kuyruğuna gider (log'da `consumer.no_handler`). O olayları silme, yeni sürüme yeniden geçince [geri taşı](DEVIR.md#işlenemeyen-olaylar).

Eski kod yeni tablolarla çalışmıyorsa tek yol yedekten dönmektir. O zaman yedekten sonra yazılan her şey kaybolur.

## 4. Yedekten dönmek

Yedek bugün kendiliğinden alınmıyor, düzenli yedeği #327'de kuracağım. O zamana kadar her gün ve her güncellemeden önce elle alınmalı ve sunucunun dışına kopyalanmalı.

Yeni bir sunucuda sırası şöyle:

1. [İlk kurulumun](#2-ilk-kurulum) 1. ile 4. adımlarını uygula, 5. adımdaki `docker compose up -d` komutunu çalıştırma. Commit olarak yedeğin `manifest.json` dosyasındaki `release` değerini, sır olarak yedeğin alındığı sunucunun sırlarını kullan.
2. Yedek klasörünü sunucuda `backups/` altına kopyala.
3. İmajları indir, yedeği yükle ve bütün parçaları aç:

   ```bash
   docker compose pull
   uv run python scripts/db_backup.py restore backups/<tarih>
   docker compose up -d
   ```

4. Adresler değiştiyse Keycloak'a yenilerini yaz: `uv run python scripts/keycloak_admin.py update-settings`

Komut dolu bir veritabanının üstüne yazmaz. Verisi bozulmuş aynı sunucuda dönerken eski verinin nasıl boşaltılacağı ve komutun neler yaptığı [infra/README.md](../infra/README.md#yedek-ve-geri-yükleme)'de.

### Döndükten sonra elle bakılacaklar

Yedekten sonra yapılan her şey geri alınmış olur. Eski veritabanına hâlâ ulaşılabiliyorsa onu silmeden önce bu listedeki değişiklikleri oradan not et. Panelin İşlem geçmişi sayfası çoğunu gösterir.

| Ne geri döndü | Ne yapmalı |
| --- | --- |
| Yedekten sonra yetkisi alınmış yönetici yeniden yönetici olur. | **Önce buna bak.** Yöneticiler sayfasından yetkisini yeniden al. |
| Yedekten sonra engellenmiş üye yeniden girebilir. | Kullanıcılar sayfasından yeniden engelle. |
| Yedekten sonra silinmiş hesaplar ve sohbetler geri gelir. | Yeniden silinmeleri gerekir. Bunu yapan bir komut henüz yok, #327'de yazacağım. O zamana kadar hesabı engelle ve listesini tut. Eski veritabanı da yoksa kimin silindiği bulunamaz. |
| Değiştirilmiş parolalar ve telefonlar eski haline döner. | Çalındığı için değiştirilmişse o kişinin parolasını ve telefonunu yeniden sıfırla: `scripts/keycloak_admin.py reset-phone`. |
| Panelden silinmiş ya da değiştirilmiş sağlayıcı anahtarı geri gelir. | Sağlayıcılar sayfasına bak. Sızdığı için değiştirilen anahtar sağlayıcının kendi sitesinde de kapatılmış olmalı. |
| Model fiyatları, kurallar, sınırlar, paketler ve sistem promptu eski haline döner. | Yedekten sonra değiştirdiklerini panelden yeniden gir. |
| Yedekten sonra verilen ek kredi ve o arada harcanan kredi kaybolur. | Verilen krediyi Kullanıcılar sayfasından yeniden ver. Harcananı geri yazma, sağlayıcının faturası bizim kaydımızdan yüksek çıkar. |
| RabbitMQ boş açılır, ölü mektup kuyruklarındaki olaylar gitmiştir. | Bir şey yapma. Yedekteki son 7 günün olayları kendiliğinden yeniden gönderilir. Maliyet sayfası bir süre eksik görünebilir. |

Son olarak bir sohbet ve bir görsel aç. İkisi de açılıyorsa ana anahtarlar doğrudur.

## 5. Sırlar

Bütün sırlar sunucudaki `.env` dosyasında durur. Dosya repoya girmez. Her birinin nasıl üretileceği `.env.production.example`'da kendi satırının yanında yazıyor, yanında komut olmayanlar için:

```bash
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Hiçbir sır yereldeki `.env` ile aynı olmaz. `.env`'in bir kopyası parola yöneticisinde durur, yedeklerin yanında durmaz. Ana anahtarı #369'da bir kasaya taşıyacağım.

### Kaybolursa veri açılamayanlar

| Sır | Kaybolursa |
| --- | --- |
| `CHAT_MASTER_KEYS` | Hiçbir sohbet okunamaz. Geri dönüşü yok. |
| `MEDIA_JOBS_MASTER_KEYS` | Hiçbir görsel açılamaz. Geri dönüşü yok. |
| `LITELLM_SALT_KEY` | Sağlayıcı anahtarları okunamaz, panelden yeniden girilir. Değiştirmek için önce anahtarları panelden sil, sonra yeni değeri yaz, `docker compose up -d` çalıştır ve anahtarları yeniden gir. |

`CHAT_MASTER_KEYS`'i değiştirmenin sırası [services/chat/README.md](../services/chat/README.md#anahtar-değiştirme)'de. Oradaki `uv run` komutları sunucuda çalışmaz, çünkü veritabanı dışarıya kapalı. Her adımı `chat`'in içinde çalıştır. `.env` değişince `docker compose up -d --no-deps chat`, yalnızca yeniden başlatmak için `docker compose restart chat` yeter:

```bash
docker compose exec chat python -m chat_service.rotate_keys master-key
docker compose exec chat python -m chat_service.rotate_keys data-key
docker compose exec chat python -m chat_service.rotate_keys messages
```

`MEDIA_JOBS_MASTER_KEYS`'te yeni anahtar başa yazılır ve eskisi silinmez, çünkü eski görselleri yalnızca o açar. Eski görselleri yeni anahtara geçiren bir komut henüz yok.

### Yeniden üretilebilenler

Bunlar kaybolursa veri kaybolmaz, yenisi üretilir. Çoğunda `.env`'i değiştirip `docker compose up -d` çalıştırmak yeter. Bazılarının eski değeri kendi veritabanında da kayıtlıdır, onlarda ek bir adım var:

| Sır | Değiştirmek için | Etkisi |
| --- | --- | --- |
| `WEB_SESSION_SECRET`, `ADMIN_SESSION_SECRET` | `up -d` yeter | Sitede ya da panelde herkes yeniden giriş yapar. |
| `REDIS_PASSWORD`, `KEYCLOAK_SMTP_*`, `TURNSTILE_*`, `MEDIA_JOBS_STORAGE_*` | `up -d` yeter. SMTP için ardından `update-settings` çalıştır. | Yok |
| `TRIAL_SIGNING_KEYS` | Yenisini başa yaz, eskisini 7 gün sonda bırak, sonra sil. Her seferinde `up -d`. | Eskisi hemen silinirse açık misafir sohbetleri okunamaz. |
| `TRIAL_HASH_KEY` | `up -d` yeter | Misafirlerin o günkü sayaçları sıfırlanır. |
| `LITELLM_MASTER_KEY`, `LITELLM_MODEL_KEY`, `LITELLM_MEDIA_JOBS_KEY`, `LITELLM_PROVIDER_KEYS_KEY` | `up -d` yeter, `litellm-keys` adımı yeni anahtarları kurar | Yok |
| `*_APP_DB_PASSWORD` | Aşağıda | Servisler yeniden açılır. |
| `POSTGRES_PASSWORD` ve diğer `*_DB_PASSWORD` | Önce PostgreSQL'in içinde değiştir, sonra `.env`'i güncelle ([PostgreSQL](../infra/README.md#postgresql)) | Servisler yeniden açılır. |
| `RABBITMQ_PASSWORD` | Aşağıda | Olaylar birkaç saniye gecikir. |
| Diğer `*_RABBITMQ_PASSWORD` satırları | `up -d` yeter, `rabbitmq-setup` adımı yeni parolaları yazar. Parola sızdıysa aşağıdaki komutu da çalıştır. | O servisin worker'ı yeniden açılır. |
| `KEYCLOAK_*_CLIENT_SECRET` | Aşağıda | O arada yeni giriş yapılamaz. |
| `KEYCLOAK_ADMIN_PASSWORD` | Aşağıda | Yok |

Az yetkili veritabanı kullanıcılarının parolası için `.env`'i değiştirdikten sonra:

```bash
docker compose up -d --wait postgres
docker compose exec postgres bash /docker-entrypoint-initdb.d/02-app-roles.sh
docker compose up -d
```

RabbitMQ yönetici kullanıcısının (`codit`) parolasını yalnızca ilk açılışta okur. `.env`'i değiştirdikten sonra:

```bash
docker compose up -d --no-deps --wait rabbitmq
docker compose exec rabbitmq sh -c 'rabbitmqctl change_password codit "$RABBITMQ_DEFAULT_PASS"'
docker compose up -d
```

Parola değişince eski parolayla açılmış bağlantılar kapanmaz. Bir servisin RabbitMQ parolası sızdıysa yeni parolayı kurduktan sonra o kullanıcının bağlantılarını da kapat, örneğin `chat` için:

```bash
docker compose exec rabbitmq rabbitmqctl close_all_user_connections chat "parola değişti"
```

Worker yeni parolayla kendiliğinden yeniden bağlanır.

Keycloak istemcilerin sırrını yalnızca ilk kurulumda okur. `.env`'i değiştirdikten sonra, örneğin `chat` için:

```bash
docker compose up -d --no-deps --wait keycloak
docker compose exec keycloak sh -c 'k=/opt/keycloak/bin/kcadm.sh; c="--config /tmp/k"
$k config credentials $c --server http://localhost:8080 --realm master --user admin --password "$KC_BOOTSTRAP_ADMIN_PASSWORD"
id=$($k get clients $c -r codit -q clientId=chat --fields id --format csv --noquotes)
$k update clients/$id $c -r codit -s "secret=$KEYCLOAK_CHAT_CLIENT_SECRET"; rm -f /tmp/k'
docker compose up -d
```

Diğerlerinde `clientId=` değeri ve sondaki ayarın adı değişir:

| İstemci | Ayar |
| --- | --- |
| `chat` | `KEYCLOAK_CHAT_CLIENT_SECRET` |
| `media-jobs` | `KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET` |
| `account-service` | `KEYCLOAK_ACCOUNT_CLIENT_SECRET` |
| `codit-web` | `KEYCLOAK_WEB_CLIENT_SECRET` |
| `codit-admin` | `KEYCLOAK_PANEL_CLIENT_SECRET` |

Keycloak yönetici parolasını da yalnızca ilk açılışta okur. Önce parolayı Keycloak'ta değiştir, sonra aynısını `.env`'e yazıp `docker compose up -d` çalıştır. Komut yeni parolayı ekranda sorar:

```bash
docker compose exec keycloak sh -c 'k=/opt/keycloak/bin/kcadm.sh; c="--config /tmp/k"
$k config credentials $c --server http://localhost:8080 --realm master --user admin --password "$KC_BOOTSTRAP_ADMIN_PASSWORD"
$k set-password $c -r master --username admin; rm -f /tmp/k'
```

`KEYCLOAK_ADMIN_PASSWORD` kaybolduysa bu komut çalışmaz. Keycloak'ın kendi `bootstrap-admin` komutuyla geçici bir yönetici açmak gerekir.
