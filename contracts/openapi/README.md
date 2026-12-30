# HTTP sözleşmeleri (OpenAPI)

Servislerin HTTP uçlarının sözleşmeleri. Her servis kendi dosyasında tanımlanır (`account.yaml`, `chat.yaml`…). Bütün servislerde aynı olan parçalar [common.yaml](common.yaml) içindedir; servis dosyaları bunları `$ref` ile kullanır. Kod değişmeden önce burası güncellenir.

Biçim: OpenAPI 3.1. Kod içindeki isimler İngilizce, açıklamalar Türkçe.

Arayüzün TypeScript türleri bu dosyalardan üretilir. Bir dosyayı değiştirince repo kökünde `npm run lint:openapi` ve `npm run generate:api` çalıştırılır. Ayrıntısı [packages/api-client/README.md](../../packages/api-client/README.md) dosyasında.

## 1. Hata biçimi

Bütün servisler hatayı aynı biçimde döner: **Problem Details** standardı (RFC 9457), içerik türü `application/problem+json`.

```json
{
  "type": "/problems/insufficient-credit",
  "title": "Insufficient credit",
  "status": 402,
  "code": "insufficient_credit",
  "detail": "Available credit 12 is less than the estimated 30.",
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736"
}
```

| Alan | Zorunlu | Açıklama |
| --- | --- | --- |
| `type` | evet | Hata türünün sabit adı, göreli adres biçiminde (`/problems/insufficient-credit`). `code`'dan türetilir, alt çizgiler tire olur. Bir hata türü için hep aynıdır. |
| `title` | evet | Hata türünün kısa adı, İngilizce. Geliştirici içindir. |
| `status` | evet | HTTP durum kodu (cevabın kendi durum koduyla aynı). |
| `code` | evet | Makinenin okuyacağı sabit kod, `snake_case`. Arayüz kullanıcıya göstereceği Türkçe metni bu koda göre seçer. Bir kod yayınlandıktan sonra anlamı değişmez. |
| `detail` | hayır | Bu olaya özel açıklama, İngilizce. Kullanıcıya gösterilmez, log ve hata ayıklama içindir. |
| `trace_id` | evet | İsteğin izleme kimliği. Kullanıcı destek istediğinde bu numarayla isteğin bütün yolu Grafana'da bulunur. |
| `errors` | hayır | Yalnızca doğrulama hatalarında (422): hangi alanın neden geçersiz olduğu listesi. |

Kurallar:

- Kullanıcıya gösterilecek metin sunucudan gelmez; arayüz `code`'a göre kendi Türkçe metnini gösterir. Böylece metinler tek yerde durur ve ileride başka dil eklenebilir.
- Hata cevabında mesaj içeriği, kişisel veri, SQL ya da iç sistem ayrıntısı (stack trace) yer almaz.
- Bilinmeyen bir hata `500` + `code: internal_error` döner; ayrıntı yalnızca log'a yazılır.

Doğrulama hatası örneği (422):

```json
{
  "type": "/problems/validation-failed",
  "title": "Validation failed",
  "status": 422,
  "code": "validation_failed",
  "trace_id": "…",
  "errors": [
    { "field": "content", "code": "too_long", "detail": "Must be at most 100000 characters." }
  ]
}
```

`errors[].code` ortak kodları: `required` (alan yok), `too_long`, `too_short`, `invalid_format` (tür ya da biçim yanlış, ör. UUID değil) ve `invalid` (diğerleri). Bir servis kendi kodlarını da ekleyebilir (ör. `chat`'te `too_many_parts`). Kullanıcının gönderdiği değer hata cevabına yazılmaz.

### HTTP durum kodları

| Durum | Ne zaman | Örnek `code` |
| --- | --- | --- |
| 400 | İstek okunamıyor (bozuk JSON) | `bad_request` |
| 401 | Giriş yapılmamış ya da token geçersiz | `unauthenticated` |
| 401 | Yönetici telefon kodunu girmeden giriş yapmış (2. bölüm) | `second_factor_required` |
| 402 | Kredi yetmiyor | `insufficient_credit` |
| 403 | Giriş yapılmış ama yetki yok (ör. başkasının sohbeti, planda olmayan özellik) | `forbidden`, `feature_not_in_plan`, `consent_required` |
| 404 | Kaynak yok ya da kullanıcı onu görmeye yetkili değil | `not_found` |
| 405 | Adres var ama bu yöntemi (ör. `DELETE`) desteklemiyor | `method_not_allowed` |
| 409 | Kaynağın durumu buna izin vermiyor (ör. bitmiş cevabı durdurmak) | `conflict` |
| 422 | Alanlar kurala uymuyor | `validation_failed` |
| 429 | Hız sınırı, deneme hakkı ya da günlük harcama sınırı doldu | `rate_limited`, `trial_exhausted`, `daily_spending_limit_reached` |
| 500 | Beklenmeyen hata | `internal_error` |
| 503 | Bağımlı bir servis ya da sağlayıcı geçici olarak yok | `service_unavailable` |

Başkasının sohbeti istendiğinde `403` değil `404` döner: kaynağın var olduğu bile söylenmez.

Hata kodlarının tam listesi her servisin kendi dosyasında, o servisin döndürebileceği kodlarla yazılır.

## 2. Kimlik doğrulama

Kullanıcı Keycloak'tan bir erişim token'ı (JWT) alır ve her istekte `Authorization: Bearer <token>` başlığıyla gönderir. Token imzalıdır; servisler imzayı Keycloak'ın yayınladığı açık anahtarlarla (JWKS) kendileri doğrular, bunun için kimseye istek atmaz.

### Token'daki bilgiler

| Claim | Kaynağı | Açıklama |
| --- | --- | --- |
| `sub` | Keycloak | Keycloak'taki kullanıcı kimliği. Yalnızca `account` kullanır. |
| `uid` | `account` | Kullanıcının bizdeki kimliği (`tbl_users.id`). Bütün servisler kullanıcıyı bununla anar. |
| `wids` | `account` | Kullanıcının üye olduğu çalışma alanlarının listesi. İlk sürümde tek eleman: kişisel alan. |
| `consents` | `account` | Kullanıcının verdiği zorunlu onaylar, metnin sürümüyle: `["terms:v1", "privacy_notice:v1"]`. Hiç onay vermemişse yoktur. |
| `roles` | Keycloak | `user`, `admin`, `moderator`. Sitenin token'ında yalnızca `user` yazar, diğerleri yönetim panelinin token'ında bulunur (ADR 0012). Listede Keycloak'ın kendi rolleri de bulunabilir, servisler onları yok sayar. |
| `acr` | Keycloak | Girişin kademesi. `mfa`, paroladan sonra telefon kodunun da girildiğini söyler. Yalnızca admin uçları bakar. |
| `exp`, `iss`, `aud` | Keycloak | Son geçerlilik zamanı, yayınlayan, hedef. Hepsi doğrulanır. `aud` değeri `codit-api`'dir. |

`uid`, `wids` ve `consents`, `account`'un Keycloak'ta kullanıcıya yazdığı özelliklerdir; Keycloak bunları token'a ekler (protocol mapper). Böylece servisler her istekte `account`'a sormaz ve `account` geçici olarak çökse bile giriş yapmış kullanıcılar çalışmaya devam eder (karar 2026-12-09).

Erişim token'ının ömrü 5 dakikadır; arayüz süresi dolmadan yeniler. Keycloak'ın ayarları ve test kullanıcıları `infra/README.md` dosyasının "Keycloak" bölümünde.

### İlk giriş

Yeni kayıt olan kullanıcının ilk token'ında `uid` ve `wids` yoktur.

1. Arayüz `account`'un `POST /me` ucunu çağırır. Bu, `uid`'siz token kabul eden tek uçtur.
2. `account` profili ve kişisel çalışma alanını açar (bkz. account şeması, İlk giriş), `uid` ve `wids` değerlerini Keycloak'ta kullanıcıya yazar.
3. Arayüz token'ı yeniler; yeni token'da `uid` ve `wids` vardır.

Diğer uçlar `uid`'siz token'ı `401` + `code: profile_required` ile reddeder; arayüz bu durumda 1. adıma gider.

### Zorunlu onaylar

Yeni cevap üreten uçlar zorunlu onayları token'daki `consents` listesinden denetler (ADR 0013). Hangi onayların ve sürümlerin gerektiği bütün servislerin okuduğu `REQUIRED_CONSENTS` ayarındadır. Biri eksikse istek `403` + `code: consent_required` alır.

| Onay ister | Onay istemez |
| --- | --- |
| Sohbet açma, mesaj gönderme, yeniden üretme, ileride görsel üretme | Profil, onay ve hesap silme uçları. Sohbetleri okuma, adlandırma ve silme, cevabı durdurma |

Arayüz bu hatayı alınca sunucusundan `POST /v1/me`'yi çağırır ve token'ı yeniler. `consents_required` doluysa onay ekranını açar. Boşsa onay zaten verilmiş, yalnızca token eski kalmıştır. O zaman isteği bir kez daha gönderir.

Kullanıcı onay verince `POST /v1/me/consents` cevabından sonra token yine yenilenir, yeniden giriş gerekmez.

### Çalışma alanı adreste

Kullanıcıya ait veriler adreste çalışma alanıyla istenir: `/workspaces/{workspace_id}/conversations`. Servis `workspace_id`'nin token'daki `wids` listesinde olup olmadığına bakar; yoksa `404` döner.

### Kurallar

- Kullanıcıya açık uçlarda kullanıcı ve çalışma alanı kimliği istek gövdesinden (body) alınmaz; yalnızca token'dan ve adresten gelir. Gövdedeki `user_id`'ye güvenilmez. (Servisler arası `/internal/` uçlar için bkz. 5. bölüm.)
- Admin uçları `roles` içinde `admin` arar, yoksa `403` döner. Rolü olan kişinin token'ında `acr` alanı `mfa` değilse `401` + `code: second_factor_required` döner. Panel bu durumda yeniden giriş ister. `acr` yazmayan token da reddedilir (ADR 0012).
- `codit-dev` istemcisinin token'ında kod sorulmadan `acr: mfa` yazar, yerel betikler yönetici uçlarını böyle dener. Bu istemci canlıda kapalıdır.
- Bilinen sınır: `wids` token yenilenene kadar (en fazla token ömrü kadar) eski kalabilir. Tek kişisel alanla sorun değildir. Kurumsal sürümde üye çıkarma anında etkili olmalıysa bu karar yeniden değerlendirilir.
- Bilinen sınır: hesap silinince `account` kullanıcıyı Keycloak'ta devre dışı bırakır ve oturumlarını kapatır; yeni token alınamaz. Elde kalan erişim token'ı ise en fazla token ömrü kadar (öneri 5 dakika) diğer servislerde geçerli kalır, çünkü servisler token'ı `account`'a sormadan doğrular. `user.deleted` işleyicisi olayı genellikle birkaç saniyede işler; bu sürede yazılan veri işleyiciden sonra gelirse onu servisin temizlik görevi siler (bkz. [saklama süreleri](../../docs/DATA_RETENTION.md#silmeden-sonra-gelen-veri)).
- Bilinen sınır: yönetici bir üyeyi engelleyince de aynısı olur. Üye yeni token alamaz, elindeki erişim token'ı en fazla token ömrü kadar daha geçer.

### Ücretsiz deneme (misafir)

Misafirin Keycloak token'ı yoktur. Deneme oturumunu arayüzün sunucusu `account`'tan açtırır (`POST /v1/trial-sessions`), `account` imzalı bir misafir token'ı verir. Token tarayıcıda `HttpOnly` bir çerezde durur, JavaScript onu görmez. Arayüzün sunucusu misafirin isteklerini `X-Trial-Token` başlığıyla iletir ([ADR 0014](../../docs/adr/0014-misafir-denemesi.md)). `chat` imzayı `account`'un açık anahtarlarıyla kendisi doğrular; ücretsiz hakkı düşmek için `account`'un `/internal/` ucunu çağırır. Ayrıntısı [account.yaml](account.yaml) dosyasında (karar 2026-12-09).

## 3. Tekrarlanan istek (idempotency)

Aynı istek iki kez gelebilir: kullanıcı butona iki kez basar, bağlantı koptuğu için arayüz tekrar dener ya da servisler arası çağrıda istemci tekrar dener (her senkron çağrıda en fazla 2 tekrar kuralı). Para harcatan ya da bir şey oluşturan istek ikinci kez işlenmemelidir.

### Kullanıcıdan gelen istekler: `Idempotency-Key` başlığı

Bir şey oluşturan ya da para harcatan `POST` uçları (mesaj gönderme, yeniden üretme, görsel isteme, ödeme başlatma) `Idempotency-Key` başlığını zorunlu ister. Arayüz her yeni işlem için bir UUID üretir ve tekrar denemelerde aynı değeri gönderir.

| Durum | Sunucunun cevabı |
| --- | --- |
| Anahtar ilk kez geliyor | İstek işlenir, cevap anahtarla birlikte saklanır. |
| Aynı anahtar, aynı istek, ilk istek bitmiş | İş tekrar yapılmaz, saklanan cevap aynen döner. |
| Aynı anahtar, aynı istek, ilk istek hâlâ sürüyor | `409` + `code: request_in_progress`. Tek bir kısa transaction'da biten uçta ikinci istek birincinin bitmesini bekler ve aynı cevabı alır. |
| Aynı anahtar, farklı istek | `422` + `code: idempotency_key_reused`. |

"Aynı istek": yöntem, adres şablonu, adresteki kimlikler ve gövde aynı. Gövdesi olmayan istekler (ör. yeniden üretme) adresteki kimlikle ayırt edilir.

Anahtarlar servisin kendi veritabanında, iş verisiyle aynı transaction içinde saklanır (`tbl_idempotency_keys`: anahtar, anahtarın sahibi (`scope_id`: çalışma alanı ya da misafir oturumu), isteğin hash'i, cevap, zaman). Hash'e kullanıcının yazdığı metin giriyorsa hash şifreli saklanır. Metnin kendisi aynı veritabanında zaten düz duruyorsa (ör. `billing`'de kredi notu) hash de düz kalır. 24 saat sonra silinir. Tablo, bu başlığı kullanan servisin şemasında tanımlıdır (ör. `services/chat/SCHEMA.md`).

#### Akan cevaplar (SSE)

Mesaj gönderme ve yeniden üretme cevabı akış (SSE) olarak döner; akan bir cevap saklanıp aynen tekrar verilemez. Bu uçlarda saklanan "cevap", oluşturulan mesajın kimliğidir (`message_id`). Kural: aynı anahtarla gelen istek **hiçbir zaman ikinci bir cevap üretmez** (ikinci model çağrısı, ikinci rezerv olmaz).

| Durum | Sunucunun cevabı |
| --- | --- |
| İlk cevap hâlâ akıyor | `409` + `code: request_in_progress`, gövdede `message_id`. Arayüz "Cevap hazırlanıyor" gösterir ve mesajı kimliğiyle okur; bitince tamamı görünür. |
| İlk cevap bitmiş (`completed`, `cancelled` ya da `failed`) | Akış yeniden başlatılmaz; mesajın son hali normal JSON olarak döner. |

Kopan akışa kaldığı yerden yeniden bağlanma (resumable stream) ilk sürümde yoktur; tasarım sonradan eklenmesine izin verir. Uçların ayrıntısı chat OpenAPI'sindedir (#12) (karar 2026-12-09).

### Servisler arası çağrılar: doğal anahtar

Servisler arası çağrılarda ayrı başlık gerekmez; isteğin kendi kimliği anahtardır. Örnek: `chat` → `billing` rezerv isteği mesaj kimliğini taşır; `billing`'de `(source, ref_id)` benzersizdir. Aynı mesaj için ikinci istek yeni rezerv açmaz, var olan rezervi döner.

## 4. Sayfalama

Listeler parça parça döner. Sayfa numarası değil **imleç (cursor)** kullanılır: liste okunurken yeni kayıt eklenince sayfa numaraları kayar (aynı sohbet iki kez görünür ya da biri atlanır), imleç kaymaz. Büyük tablolarda da hızlıdır.

İstek: `GET /workspaces/{workspace_id}/conversations?limit=20&cursor=eyJ1cGRhdGVk…`

```json
{
  "items": [ { "id": "c-1…", "title": "…" } ],
  "next_cursor": "eyJ1cGRhdGVk…"
}
```

- `limit`: varsayılan 20, en fazla 100.
- `cursor`: önceki cevabın `next_cursor` değeri. İlk sayfada gönderilmez.
- `next_cursor: null` ise liste bitmiştir.
- Değişmeyen bir alana göre sıralanan listede (ör. `created_at`) imleç kaymaz. Değişen bir alana göre sıralanan listede (ör. sohbet listesi, `updated_at`) gezinme sırasında güncellenen kayıt ikinci kez görünebilir; imleç `(alan, id)` çiftidir ve istemci tekrarları `id`'ye göre atar.
- İmleç, istemci için anlamsız bir metindir (içinde son kaydın sıralama değeri vardır). İstemci onu çözmeye ya da kendisi üretmeye çalışmaz.
- Toplam sayı (`total`) dönmez; gerekiyorsa ayrı bir uçla verilir.

## 5. Servisler arası kimlik

Bir servis başka bir servisi çağırdığında (ör. `chat` → `billing` rezerv) kendi adına bir **servis token'ı** kullanır.

- Her servisin Keycloak'ta kendi istemcisi (client) vardır ve token'ı client credentials yöntemiyle alır. Token'da çağıranın adı (`azp`, ör. `chat`) yazar.
- Servis token'ı süresi dolana kadar saklanır ve tekrar kullanılır; her çağrıda yeniden alınmaz.
- Servislerin birbirine açtığı uçlar `/internal/` ile başlar. Traefik bu uçları dışarıya açmaz. `tests/infra/test_traefik_routes.py` bunu denetler.
- Çağrılan servis token'ı doğrular ve çağıranın o uca izinli olup olmadığına bakar. Örnek: `billing`'in `/internal/reservations` ucunu yalnızca `chat` ve `media-jobs` çağırabilir.
- İmza, `iss` ve `aud` iki token türünde de aynıdır. Servisler onları `roles` ile ayırır: kullanıcı token'ında her zaman bulunur, servis token'ında hiç bulunmaz. Servis token'ı kullanıcı uçlarında `401`, kullanıcı token'ı `/internal/` uçlarında `403` alır. Yeni bir servis istemcisine Keycloak'ta `roles` eklenmez, bunu `tests/infra/test_keycloak_realm.py` denetler.
- Servis token'ında kullanıcı yoktur. `/internal/` uçlarında çalışma alanı ve kullanıcı kimliği istek gövdesinde gelir; çağıran doğrulanmış bir servis olduğu için buna güvenilir. "Kimlik gövdeden alınmaz" kuralı kullanıcıya açık uçlar içindir.

## 6. İzleme, sürümleme ve genel biçim

### İzleme

- Her istek W3C `traceparent` başlığını taşır (OpenTelemetry standardı). Gateway ilk isteğe ekler; servisler başka bir servisi çağırırken ve olay yayınlarken aynı izi devam ettirir.
- Hata cevabındaki `trace_id`, bu izin kimliğidir. Log satırları da aynı `trace_id`'yi yazar.

### Sağlık uçları

- Her servis `GET /health` ucunu açar. Uç `200` ve `{"status": "ok"}` döner. Docker ve Traefik servisin ayakta olup olmadığını bu uçtan anlar.
- Her servis `GET /ready` ucunu da açar. Bu uç servisin kendi veritabanına ve kullanıyorsa Redis'e ulaşıp ulaşmadığına bakar. Hepsine ulaşırsa `200` ve `{"status": "ok"}`, birine ulaşamazsa `503` ve `service_unavailable` döner. Hangisine ulaşamadığını cevaba değil log'a yazar.
- `/ready` başka servislere bakmaz. Baksaydı tek bir servisin kapanması hepsini hazır değil gösterirdi.
- Her servis `GET /status` ucunu da açar. Panelin Sistem sağlığı sayfası için `usage` onu okur ([ADR 0023](../../docs/adr/0023-sistem-sagligi.md)). Uç token istemez ve servis ayaktaysa hep `200` döner. Cevabında adres, sürüm ve hata metni yoktur. Alanları şunlardır:
  - `database`: servis kendi veritabanına ulaşabiliyorsa `ok`, ulaşamıyorsa `unreachable`.
  - `redis`: aynı iki değer. Servis Redis kullanmıyorsa `null`.
  - `publishes_events`: servisin giden kutusu var mı?
  - `outbox`: gönderilmeyi bekleyen olay sayısı (`waiting`), servisin bilerek beklettikleri (`held`) ve en eskisinin gecikmesi (`oldest_delay_seconds`). Kutu yoksa ya da okunamadıysa `null`.
- Bu uçlar işletme içindir, iş API'sinin parçası değildir. Bu yüzden servislerin yaml dosyalarına yazılmaz ve sürüm öneki (`/v1/`) almaz. Traefik onları dışarıya açmaz.
- Uçların kodu bütün servislerde aynıdır ve `libs/platform` içindedir (`codit_platform.health`, `codit_platform.ready` ve `codit_platform.status`).

### Sürümleme

- Adres sürümle başlar: `/v1/workspaces/...`.
- Alan eklemek geriye uyumludur, aynı sürümde yapılır. İstemciler bilmedikleri alanı yok sayar (olaylardaki kuralın aynısı).
- Alan silmek, adını ya da türünü değiştirmek, bir ucu kaldırmak geriye uyumsuzdur: `/v2/` açılır, eski sürüm bir süre birlikte çalışır.

### Koda uygunluk

Bu dosyalar elle yazılır ve koddan önce güncellenir. `tests/contracts/test_openapi_matches_code.py` her servisin yazılmış uçlarını sözleşmesiyle karşılaştırır. Adres, `operationId`, başarılı durum kodları, parametreler ve gövdedeki alanlar aynı olmalıdır. Henüz yazılmamış uçlar hata sayılmaz. Hata kodlarını ve alan sınırlarını (ör. `maxLength`) bu test karşılaştırmaz, onları servisin kendi testleri dener.

### Genel biçim

- JSON alan adları `snake_case`.
- Kimlikler UUID, metin olarak.
- Zamanlar ISO 8601, UTC: `2026-12-09T14:05:00Z`.
- Para tam sayıdır, birim alan adındadır (`cost`, `price_usd_cents`); bkz. `docs/CONTRIBUTING.md`.
- Boş değer alan atlanarak değil, `null` yazılarak gönderilir.
