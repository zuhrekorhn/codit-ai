# account servisi — veritabanı şeması

Durum: kullanılıyor. Veritabanı: PostgreSQL, yalnızca `account` servisine ait (`account`).

Bu belge `account` servisinin tablolarını anlatır: kullanıcı profilleri, çalışma alanları ve üyelikler, KVKK onay kayıtları ve ücretsiz deneme oturumları. Başka hiçbir servis bu tablolara erişmez. Diğer servisler bu bilgileri HTTP ile ya da `user.*` ve `consent.*` olaylarıyla alır.

## Temel fikir

- **Kimlik Keycloak'ta, profil burada.** E-posta, parola ve roller Keycloak'ta durur. Bu servis e-postanın kopyasını tutmaz. İki kayıt `keycloak_sub` ile birbirine bağlanır. Diğer servisler kullanıcıyı Keycloak kimliğiyle değil, bu servisin verdiği `id` ile anar.
- **Profil ilk girişte açılır.** Kullanıcı Keycloak'ta kayıt olur. Uygulamaya ilk girdiğinde bu servis token'daki `sub` değerini tanımazsa kullanıcıyı, kişisel çalışma alanını ve üyeliği aynı anda açar.
- **Çalışma alanı ile kullanıcı arasında üyelik tablosu vardır.** İlk sürümde her kullanıcının tek, kişisel bir alanı vardır. Kurumsal sürüme geçmek yalnızca üyelik satırı eklemektir.
- **Onaylar bir geçmiştir.** Her onay ya da geri alma yeni bir satırdır. Satırlar değiştirilmez ve silinmez. Geçerli durum, her türün en son satırıdır.
- **Deneme hakkı tarayıcı (deneme oturumu) ve cihazla sınırlanır. IP yalnızca kötüye kullanımı yakalar.** IP ve cihaz bilgisi açık halde tutulmaz, yalnızca gizli bir anahtarla alınmış hash'leri saklanır.

Örnek: Ayşe ilk mesajını üye olmadan atar (`t-1` deneme oturumu). İkinci mesajda kayıt olur ve uygulamaya girer. `account`, Ayşe'yi (`u-11`) ve kişisel alanını (`w-A`) açar, `t-1` oturumunu Ayşe'ye bağlar ve `user.registered` olayını yayınlar. Arayüz anonim sohbeti `chat`'in sahiplenme ucuyla hemen `w-A` alanına taşır. Olay da aynı işi yapar, ama yalnızca yedek yoldur.

## Genel çizim

```mermaid
erDiagram
    tbl_users ||--o{ tbl_workspace_members : "üyedir"
    tbl_workspaces ||--o{ tbl_workspace_members : "üyeleri"
    tbl_users ||--o{ tbl_workspaces : "açtı"
    tbl_users ||--o{ tbl_consents : "onay geçmişi"
    tbl_users |o--o{ tbl_trial_sessions : "deneme oturumu"
    tbl_trial_sessions ||--o{ tbl_trial_messages : "ücretsiz mesajları"

    tbl_users {
        uuid id PK
        text keycloak_sub
        text display_name
        timestamptz created_at
        timestamptz updated_at
        timestamptz deleted_at "NULL: hesap açık"
        timestamptz identity_closed_at "NULL: giriş kapatılmadı"
        timestamptz identity_erased_at "NULL: kimlik duruyor"
        timestamptz blocked_at "NULL: engelli değil"
        boolean is_block_pending
    }
    tbl_workspaces {
        uuid id PK
        text name
        text kind
        uuid created_by FK
        timestamptz created_at
        timestamptz updated_at
    }
    tbl_workspace_members {
        uuid workspace_id PK, FK
        uuid user_id PK, FK
        text role
        timestamptz created_at
    }
    tbl_consents {
        uuid id PK
        uuid user_id FK
        text consent_type
        text document_version
        boolean granted
        timestamptz created_at
    }
    tbl_trial_sessions {
        uuid id PK
        text ip_hash
        text device_hash
        uuid user_id FK "NULL: üye olmadı"
        timestamptz created_at
        timestamptz claimed_at "NULL: üye olmadı"
    }
    tbl_trial_messages {
        uuid message_id PK
        uuid trial_session_id FK
        uuid retry_of FK "NULL: hak kullandı"
        timestamptz created_at
    }
    tbl_outbox {
        uuid id PK "event_id"
        text event_type
        jsonb payload
        integer event_version
        text traceparent
        timestamptz created_at
        timestamptz published_at "NULL: henüz gönderilmedi"
        integer attempts
        timestamptz next_attempt_at
    }
```

## Tablolar

### `tbl_users` — kullanıcı profilleri

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. Diğer servisler kullanıcıyı bu kimlikle anar (`created_by`, `user_id`). |
| `keycloak_sub` | text | hayır | Keycloak'taki kullanıcı kimliği (token'daki `sub`). Hesap açıkken değişmez. Kimliği silinen hesapta `deleted:` ile başlayan ve kişiyi göstermeyen bir değer yazar. |
| `display_name` | text | hayır | Ekranda görünen ad. İlk girişte token'daki addan doldurulur, kullanıcı değiştirebilir. Kimliği silinen hesapta "Silinmiş kullanıcı" yazar. |
| `created_at` | timestamptz | hayır | Profilin açıldığı zaman (ilk giriş). |
| `updated_at` | timestamptz | hayır | Son değişiklik zamanı. |
| `deleted_at` | timestamptz | evet | Hesap silme talebinin alındığı zaman. Boşsa hesap açıktır. |
| `identity_closed_at` | timestamptz | evet | Silinen hesabın Keycloak'taki girişinin kapatıldığı zaman. `deleted_at` doluyken bu boşsa `account-worker` kapatmayı yeniden dener. |
| `identity_erased_at` | timestamptz | evet | Keycloak'taki kaydın silindiği ve buradaki adın değiştirildiği zaman. Bu boşken satır 3 yıl dolsa da silinmez, çünkü Keycloak'taki kaydı bulmanın tek yolu `keycloak_sub` değeridir. |
| `blocked_at` | timestamptz | evet | Yöneticinin üyeyi engellediği zaman. Boşsa üye engelli değildir. |
| `is_block_pending` | boolean | hayır | `true` ise engel ya da kaldırılması Keycloak'a henüz işlenmedi. `account-worker` dakikada bir yeniden dener. |

Kurallar:

- `keycloak_sub` benzersizdir (UNIQUE). Aynı kişi için iki profil açılamaz.
- E-posta bu tabloda **yoktur**. Gerektiğinde token'dan ya da Keycloak'tan okunur. Paneldeki üye listesi de e-postayı her istekte Keycloak'tan alır (#498). Kopyasını tutsaydım e-postasını değiştiren üyede eski adres kalabilirdi.

### `tbl_workspaces` — çalışma alanları

Kullanıcıya ait her veri (sohbet, kredi, abonelik) bir çalışma alanına bağlıdır. `workspace_id` kimliğini bu tablo üretir.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. Diğer servislerdeki `workspace_id` budur. |
| `name` | text | hayır | Ekranda görünen ad. Kişisel alanın adı "Kişisel alan" olur. Kullanıcının adı yazılmaz, çünkü kullanıcı adını değiştirince eski ad kalırdı. |
| `kind` | text | hayır | `personal` (kişisel) ya da `team` (kurumsal, sonraki sürüm). |
| `created_by` | uuid | hayır | Alanı açan kullanıcı. FK → `tbl_users.id`. |
| `created_at` | timestamptz | hayır | Açıldığı zaman. |
| `updated_at` | timestamptz | hayır | Son değişiklik zamanı. |

Kurallar:

- `kind` yalnızca `personal` ya da `team` olabilir (CHECK).
- Bir kullanıcının en fazla bir kişisel alanı olur (koşullu UNIQUE: `created_by`, yalnızca `kind = personal` olanlar).
- İlk sürümde yalnızca `personal` alan açılır.

### `tbl_workspace_members` — üyelikler

Hangi kullanıcının hangi alanda, hangi rolle olduğunu tutar. Her satır bir cümledir: "Ayşe, Ayşe'nin alanının sahibidir."

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `workspace_id` | uuid | hayır | Alan. FK → `tbl_workspaces.id`. |
| `user_id` | uuid | hayır | Üye. FK → `tbl_users.id`. |
| `role` | text | hayır | `owner` (sahip) ya da `member` (üye). |
| `created_at` | timestamptz | hayır | Üyeliğin başladığı zaman. |

Kurallar:

- Birincil anahtar ikilidir: `(workspace_id, user_id)`. Aynı kişi aynı alana iki kez eklenemez.
- `role` yalnızca `owner` ya da `member` olabilir (CHECK).
- Uygulama kuralı: her alanın en az bir `owner` üyesi olur.

Bu roller alan içindeki rollerdir. Platform rolleri (kullanıcı, admin, içerik denetçisi) Keycloak'ta durur.

### `tbl_consents` — onay geçmişi

KVKK gereği "kim, hangi metne, ne zaman onay verdi, sonra geri aldı mı?" sorusu kanıtlanabilmelidir. Bu yüzden her onay ve her geri alma yeni bir satırdır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `user_id` | uuid | hayır | Onayı veren kullanıcı. FK → `tbl_users.id`. |
| `consent_type` | text | hayır | Metin türü: `terms` (kullanıcı sözleşmesi), `privacy_notice` (aydınlatma metni okundu), `product_improvement` (ürün geliştirme için açık rıza), `cross_border_transfer` (yurt dışına aktarım için açık rıza), `marketing` (pazarlama izni). |
| `document_version` | text | hayır | Onaylanan metnin sürümü, ör. `v1`. |
| `granted` | boolean | hayır | `true`: onay verildi. `false`: onay geri alındı ya da verilmedi. |
| `created_at` | timestamptz | hayır | Kaydın zamanı. |

Kurallar:

- `consent_type` yalnızca yukarıdaki değerlerden biri olabilir (CHECK).
- Hesap açıkken satırlar değiştirilmez ve silinmez. Hesap silinince 3 yıl daha kalır, sonra silinir (bkz. [saklama süreleri](../../docs/DATA_RETENTION.md)).
- Bir türün geçerli durumu, o türün `created_at` sırasına göre en son satırıdır.
- Kullanıcının geçerli onayı metnin son sürümüne ait değilse yeni metin gösterilir ve tekrar onay istenir.
- Kullanıcıya şimdilik dört tür sorulur: zorunlu olan `terms` ve `privacy_notice`, isteğe bağlı olan `product_improvement` ve `marketing`. `cross_border_transfer` sorulmaz. Liste danışman teyidine kadar geçicidir (ADR 0013).
- `privacy_notice` satırı bir izin değil, kullanıcının bilgilendirildiğinin kaydıdır.
- Zorunlu onaylar geri alınamaz; bunları istemeyen kullanıcı hesabını siler. İsteğe bağlı onaylar her zaman geri alınabilir ve geri alma sürüm kontrolüne takılmaz.
- `consent.changed` olayı planlanmıştır ama dinleyeni olmadığı için şimdilik yayınlanmaz (bkz. `contracts/events/README.md`).

Örnek (Ayşe):

| consent_type | document_version | granted | created_at |
| --- | --- | --- | --- |
| `terms` | v1 | true | 8 Aralık |
| `marketing` | v1 | true | 8 Aralık |
| `marketing` | v1 | false | 20 Ocak |
| `terms` | v2 | true | 1 Mart |

Ayşe'nin bugünkü durumu: sözleşme v2 onaylı, pazarlama izni yok.

### `tbl_trial_sessions` — ücretsiz deneme oturumları

Üye olmayan ziyaretçiye bir deneme oturumu açılır. `chat` servisindeki `trial_session_id` bu tablonun `id` sütunudur.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. İmzalı misafir token'ının içinde taşınır ve istekte `X-Trial-Token` başlığıyla gelir. Token'ı arayüzün sunucusu `HttpOnly` bir çerezde tutar (ADR 0014). |
| `ip_hash` | text | hayır | Ziyaretçinin IP adresinin gizli anahtarla alınmış hash'i (HMAC). IPv6 adresinin yalnızca ilk 64 biti kullanılır, çünkü tek bir abone geri kalanını istediği gibi değiştirebilir. |
| `device_hash` | text | hayır | Arayüz sunucusunun tarayıcıya verdiği rastgele kimliğin gizli anahtarla alınmış hash'i (HMAC). |
| `user_id` | uuid | evet | Ziyaretçi üye olunca bağlandığı kullanıcı. FK → `tbl_users.id`. |
| `created_at` | timestamptz | hayır | Oturumun açıldığı zaman. |
| `claimed_at` | timestamptz | evet | Oturumun bir hesaba bağlandığı zaman. |

Kurallar:

- `user_id` ile `claimed_at` ya birlikte doludur ya birlikte boştur (CHECK).
- Gerçek IP adresi ve cihaz kimliği hiçbir tabloya ve log'a yazılmaz.
- Oturum, hesaba bağlanmış olsa da açıldıktan 7 gün sonra mesaj kayıtlarıyla birlikte silinir.

Neden cihazın parmak izini almıyorum? Aynı model iki telefonun parmak izi aynı çıkabiliyor. O zaman biri hakkını kullanınca diğeri haksız yere engellenirdi. Parmak izi ayrıca kişisel veri sayılabilir. Rastgele kimlikte bu sorunlar yok, çerezini silen kişinin yeniden hak almasını ise IP sınırı ve günlük tavan sınırlıyor.

Neden gizli anahtarla hash (HMAC)? Düz hash'te IP adreslerinin sayısı sınırlı olduğu için biri bütün adresleri tek tek deneyip hash'i geri bulabilir. Gizli anahtar olmadan bu deneme yapılamaz. Anahtar `.env` dosyasında durur (`TRIAL_HASH_KEY`). Anahtarı değiştirirsem o günkü sayaçlar sıfırlanır, başka bir şey bozulmaz.

### `tbl_trial_messages` — kullanılan ücretsiz mesajlar

`chat`, misafirin mesajını modele göndermeden önce buraya bir satır yazdırır. Sayaç tutmuyorum, hakkı bu satırlardan sayıyorum.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `message_id` | uuid | hayır | Birincil anahtar. İsteğin kimliği, yeni mesajda `chat`'teki kullanıcı mesajının kimliğidir. Aynı istek iki kez gelirse ikinci satır yazılmaz. |
| `trial_session_id` | uuid | hayır | FK → `tbl_trial_sessions.id`. |
| `retry_of` | uuid | evet | Hata veren cevap yeniden deneniyorsa hakkı kullanan ilk mesaj. FK → `tbl_trial_messages.message_id`. Bu satırlar cihazın hakkından sayılmaz, IP'nin ve bütün ziyaretçilerin sayısına eklenir. |
| `created_at` | timestamptz | hayır | Hakkın kullanıldığı zaman. |

Kurallar:

- Bir cihaz başlangıç ayarıyla günde 1 ücretsiz mesaj atabilir. Gün İstanbul saatiyle gece yarısı değişir.
- Aynı IP'den başlangıç ayarıyla günde en fazla 10 ücretsiz mesaj atılabilir. Aynı ofisi ya da mobil operatörü paylaşan kişiler haksız yere engellenmez, toplu deneme yapan botlar yakalanır.
- Bütün ziyaretçilerin bir gündeki ücretsiz mesajlarının toplam bir tavanı vardır. Tavan, bot saldırısına karşı maliyet sigortasıdır.
- Sayma ve yazma tek bir kilidin (advisory lock) altında, aynı transaction'da yapılır. İki sekmeden aynı anda gelen iki mesajın ikisi birden geçemez.
- Hata veren bir cevap en fazla 2 kez yeniden denenebilir. Yeniden deneme cihazın hakkını düşürmez. IP sınırı ya da toplam tavan doluysa yeniden denenemez.

Örnek: Ayşe pazartesi bir mesaj atar, ikincisinde kayıt penceresini görür. Üye olmazsa salı günü aynı sohbete bir mesaj daha yazabilir.

### `tbl_trial_settings` — misafir ayarı

Misafirin yazıp yazamayacağı ve günlük sınırlar işletme kararıdır, zamanla değişir. Bot saldırısında tavanı hemen düşürebilmek için burada duruyor. Tabloda tek satır var, yönetici onu `PUT /v1/admin/account/trial-settings` ile değiştiriyor.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | boolean | hayır | Birincil anahtar. Yalnızca `true` olabilir, bu yüzden ikinci satır yazılamaz. |
| `is_open` | boolean | hayır | Misafir yazabilir mi? `false` ile başlar. |
| `messages_per_device` | integer | hayır | Bir cihazın bir günde atabileceği mesaj. 1 ile başlar, en fazla 20. |
| `messages_per_ip` | integer | hayır | Bir IP'den bir günde atılabilecek mesaj. 10 ile başlar, en fazla 500. |
| `daily_cap` | integer | hayır | Bütün misafirlerin bir günde atabileceği mesaj. 200 ile başlar, en fazla 5.000. |

`account` ayarı her istekte yeniden okuyor, önbellek tutmuyor. Böylece değişiklik hemen geçerli oluyor. Satır okunamazsa istek hata alıyor, misafir varsayılan bir değerle yazamıyor. Sınırların hiçbiri 0 olamıyor, misafiri durdurmanın yolu `is_open`. Her değişiklik eski ve yeni değerle `tbl_audit_logs`'a yazılıyor.

### `tbl_signup_settings` — üyelik kuralı

Üyeliğin herkese mi, yoksa yalnızca belirli e-posta alan adlarına mı açık olduğu. Tabloda tek satır var, yönetici onu `PUT /v1/admin/account/signup-settings` ile değiştiriyor.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | boolean | hayır | Birincil anahtar. Yalnızca `true` olabilir, bu yüzden ikinci satır yazılamaz. |
| `open_to` | text | hayır | `everyone` ya da `domains`. `everyone` ile başlar. |
| `domains` | text[] | hayır | Üye olabilen alan adları, küçük harfle ve ASCII halinde. En fazla 20 tane olabilir. `open_to` `domains` ise en az bir tane olmalı. |

Kurala yalnızca yeni bir kişinin profili açılırken bakıyorum. Bugünkü üyeler kural değişince de girebiliyor. `admin` rolü olan kişi kurala takılmıyor, yoksa yönetici yanlış bir alan adı yazınca kendini dışarıda bırakabilirdi. E-postayı ve doğrulanmış olup olmadığını o anda Keycloak'tan okuyorum. Keycloak'a ulaşamazsam istek 503 alıyor ve kişi reddedilmiş sayılmıyor.

### `tbl_rejected_signups` — üyeliğe kabul edilmeyenler

Üyelik kuralına takılan kişinin profili açılmaz, adı ve e-postası yalnızca Keycloak'ta durur. `account-worker` o kaydı silebilsin diye kişinin kimliğini burada tutuyorum.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `keycloak_sub` | text | hayır | Birincil anahtar. Keycloak'taki kimlik. |
| `rejected_at` | timestamptz | hayır | Son denemesinin zamanı. Yeniden denerse yenilenir. |

Worker son denemeden 7 gün sonra kişiye yeniden bakıyor. Kişi bu arada üye olduysa ya da kural değişip adresi uygun hale geldiyse Keycloak kaydını silmiyor, yalnızca bu satırı siliyor. Kayıt formundan gelmeyen, yani elle açılan hesaba da dokunmuyor.

### `tbl_audit_logs` — yönetici işlemleri

Bir yönetici üyeyi engelleyince, engelini kaldırınca ya da bir ayarı değiştirince, değişiklikle aynı transaction'da buraya bir satır yazılır. Tanımı bütün servislerde aynıdır ([ADR 0008](../../docs/adr/0008-admin-denetim-kaydi.md)). Satırda üyenin adı ve e-postası yoktur, yalnızca kimliği vardır. Ayar değişikliğinde eski ve yeni değerler de yazılır. Yönetici ekleme, yetki kaldırma ve telefon sıfırlama Keycloak'ta yapıldığı için aynı transaction'a giremez. Onların satırı Keycloak'a yazmadan önce eklenir, işlem yarıda kalırsa ikinci bir satır bunu söyler. Kullanıcı raporu indirilince de dosya verilmeden önce bir satır yazılır, içinde yalnızca raporun ilk ve son günü vardır.

### `tbl_outbox` — giden olaylar

Sütunları `chat` servisindekiyle aynıdır, bkz. [chat şeması](../chat/SCHEMA.md). `account` şu olayları yayınlar: `user.registered`, `user.deleted`. Şemaları `contracts/events/` altındadır.

Olayları `account-worker` RabbitMQ'ya taşır. Gönderilmiş satırları 7 gün sonra yine o siler (`adapters/cleanup.py`, bkz. [saklama süreleri](../../docs/DATA_RETENTION.md)).

`account` şimdilik hiçbir olay dinlemediği için `tbl_processed_events` tablosu yoktur. İlk dinlenen olayla birlikte eklenecek.

## Index'ler

| Index | Hangi soru için |
| --- | --- |
| `tbl_users (keycloak_sub)` (UNIQUE kuralı bunu zaten sağlar) | "Token'daki bu kişi kim?" (ilk girişte ve `account`'un kendi uçlarında; diğer servisler token'daki `uid`'yi kullanır) |
| `tbl_users (created_at, id)` | "Panelde en son üye olanlar kimler?" |
| `tbl_workspace_members (user_id)` | "Bu kullanıcı hangi alanlarda üye?" |
| `tbl_consents (user_id, consent_type, created_at DESC)` | "Bu kullanıcının her türdeki geçerli onayı ne?" |
| `tbl_trial_messages (created_at)` | "Bugün kaç ücretsiz mesaj atıldı, kaçı bu cihazdan ya da bu IP'den?" |
| `tbl_trial_messages (trial_session_id)` ve `(retry_of)` | Eski oturumu mesajlarıyla silmek ve yeniden denemeleri saymak |
| `tbl_trial_sessions (created_at)` ve `(user_id)` | Süresi dolan oturumları ve silinen hesabın oturumlarını bulmak |
| `tbl_outbox (next_attempt_at)`, yalnızca `published_at IS NULL` olanlar | "Gönderilme sırası gelmiş olaylar hangileri?" |

## Akışlar

### Ücretsiz deneme

1. Ziyaretçi ilk mesajı yazar. Arayüzün sunucusu Turnstile cevabını ve cihaz kimliğini `account`'a gönderir ve deneme oturumu açtırır (`POST /v1/trial-sessions`). `account` Turnstile cevabını doğrular, oturumu açar ve imzalı bir misafir token'ı verir. Tarayıcıda geçerli bir misafir token'ı zaten varsa bu adım atlanır.
2. Arayüzün sunucusu mesajı misafir token'ıyla (`X-Trial-Token`) `chat`'e gönderir. `chat` token'ın imzasını `account`'un açık anahtarlarıyla kendisi doğrular, sonra `account`'a sorar: "Bu oturum ücretsiz mesaj atabilir mi?" (`POST /internal/trial-sessions/{id}/consume`, mesaj kimliğiyle).
3. `account` oturumun bir hesaba bağlanıp bağlanmadığına, cihazın ve IP'nin bugünkü mesajlarına ve günlük tavana bakar. Hepsi uygunsa `tbl_trial_messages`'a bir satır yazar ve izin verir. Değilse `429 trial_exhausted` döner ve kayıt ekranı açılır.
4. Cevap bizim tarafımızdaki bir hatayla üretilemezse ziyaretçi "Yeniden dene" diyebilir. `chat` son cevabın gerçekten başarısız olduğuna bakar ve `retry_of` ile sorar, cihazın hakkı yeniden düşmez.

IP adresini Traefik'in güvendiği proxy'nin yazdığı `X-Forwarded-For`'dan okuyorum. İstemcinin kendi yazdığı başlık kabul edilmez.

Misafir token'ı `account`'un kendi gizli anahtarıyla (ES256) imzaladığı bir JWT'dir. İçinde oturum kimliği ve son geçerlilik zamanı vardır, 7 gün geçerlidir. Açık anahtarlar `GET /internal/trial-token-keys` ucundadır. `chat` bunları önbellekte tutar ve her istekte `account`'a sormaz. Uç ayrıntıları `contracts/openapi/account.yaml` dosyasındadır.

### İlk giriş (profil açılması)

1. Kullanıcı Keycloak'ta kayıt olur ve uygulamaya döner.
2. `account`, token'daki `sub` değerini `tbl_users` tablosunda arar. Bulamazsa tek bir transaction içinde:
   - `tbl_users` satırını açar.
   - Kişisel çalışma alanını (`kind = personal`) ve `owner` üyeliğini açar.
   - Tarayıcıda bir deneme oturumu varsa ve henüz hiçbir hesaba bağlanmamışsa onu kullanıcıya bağlar (`user_id`, `claimed_at`). Geçersiz ya da başka hesaba bağlanmış oturum kaydı engellemez, yok sayılır.
   - `user.registered` olayını `tbl_outbox` tablosuna yazar. İçinde kullanıcı kimliği, `workspace_id` ve bu kayıtta kullanıcıya bağlanan `trial_session_id` bulunur (bağlanan olmadıysa boş; yok sayılan oturum olaya yazılmaz).
   - Transaction başarılı olunca `uid` (kullanıcı kimliği) ve `wids` (çalışma alanları) değerlerini Keycloak'ta kullanıcının özelliklerine yazar. Keycloak bunları sonraki token'lara ekler; arayüz token'ı yeniler. Böylece diğer servisler her istekte `account`'a sormaz (bkz. `contracts/openapi/README.md`, Kimlik doğrulama). Keycloak'a yazma başarısız olursa bir sonraki `POST /me` çağrısında tekrar denenir.
3. Kullanıcıya sözleşme ve aydınlatma metni gösterilir. Onayları `tbl_consents` tablosuna yazılır. Zorunlu onaylar Keycloak'ta kullanıcının `consents` özelliğine de yazılır ve token'la taşınır. Onlar verilmeden yeni mesaj gönderilemez (ADR 0013).
4. Arayüz anonim sohbeti `chat`'in sahiplenme ucuyla yeni çalışma alanına bağlar. `user.registered` olayı aynı işi yedek yol olarak yapar (bkz. chat şeması).

Daha önce üye olmuş biri de misafir olarak yazmış olabilir. Örnek: Mehmet üyedir ama iş bilgisayarında oturumu kapalıdır. Giriş yapmadan bir soru sorar, sonra giriş yapar. Profili zaten olduğu için `POST /me` 200 döner. Bu yolda da tarayıcıdaki deneme oturumu henüz hiçbir hesaba bağlanmamışsa Mehmet'e bağlanır; bağlanmasa sohbeti anonim kalır ve silinirdi. Bağlama ek ücretsiz hak vermez, çünkü mesaj zaten harcanmıştır. Arayüz, elinde misafir token'ı varken her girişten sonra `POST /me` çağırır. Bu yolda `user.registered` yayınlanmaz; sohbeti yalnızca `chat`'in senkron sahiplenme ucu bağlar. Arayüz sahiplenmeyi hiç yapamazsa sohbet anonim kalır (bilinen sınır; gerekirse Faz 5'te ayrı bir olay düşünülür).

Ortak bilgisayarda bir misafirin sohbeti, aynı tarayıcıda sonra giriş yapan başka birine geçmemelidir. Bu yüzden arayüz misafir token'ını kendiliğinden yalnızca giriş ya da kayıt ekranı misafirin ikinci mesajıyla açıldıysa gönderir (aynı kişi devam ediyor). Kullanıcı girişe kendisi geldiyse önce sorar: "Bu tarayıcıda giriş yapmadan yazılmış bir sohbet var, hesabına eklensin mi?" Hayır derse token gönderilmez ve tarayıcıdan silinir.

Aynı kullanıcı için iki istek aynı anda gelirse `keycloak_sub` UNIQUE kuralı ikinci profilin açılmasını engeller. Ekleme `ON CONFLICT DO NOTHING` ile yapılır, bu yüzden çakışma hata vermez ve ikinci istek var olan profili alır. Hata verseydi PostgreSQL `keycloak_sub` değerini hata metnine yazardı. Keycloak'a yazma başarısız olursa profil açık kalır, istek `503` alır ve arayüz yeniden dener.

### Hesap silme

1. Kullanıcı son 5 dakika içinde parolasını girmiş olmalıdır (token'daki `auth_time`); değilse arayüz onu Keycloak'ta yeniden giriş yapmaya yollar. Panelin son yöneticisi hesabını silemez, `409 last_admin` alır. Son iki yönetici aynı anda silerse istekleri bir advisory kilitle sıraya girer ve biri kalır. Keycloak cevap vermezse buna bakılamaz ve hesap silinir.
2. Tek bir transaction içinde `deleted_at` dolar ve `user.deleted` olayı `tbl_outbox` tablosuna yazılır.
3. `account` kullanıcıyı Keycloak'ta devre dışı bırakır ve bütün oturumlarını kapatır; kullanıcı yeni token alamaz. Yöneticiyse yetkisini de alır. Bitince `identity_closed_at` dolar. Başarısız olursa `account-worker` dakikada bir yeniden dener.
4. 25 gün sonra `account-worker` Keycloak'taki kaydı siler. Keycloak sildiği kişinin kullanıcı adını kendi olay kaydına yazdığı için, silmeden önce kullanıcı adı ve e-posta kişiyi göstermeyen bir değerle değiştirilir (#1110). Silme başarılı olunca `tbl_users` satırındaki `display_name` ve `keycloak_sub` değerlerinin yerine kişiyi göstermeyen değerler yazar ve `identity_erased_at` dolar. Keycloak cevap vermezse bir sonraki turda yeniden dener. Satırın kendisi onay geçmişiyle birlikte kalır.
5. Hesap silindikten 3 yıl sonra satır, çalışma alanı, üyelik ve onaylar silinir.
6. Silinmiş hesapla gelen istekler `409 account_deleted` alır. Elde kalan erişim token'ı en fazla token ömrü kadar diğer servislerde geçerli kalır (bilinen sınır, bkz. `contracts/openapi/README.md`).

### Doğrulanmayan üyelik denemesi

Kayıt formunu dolduran kişinin kaydı önce yalnızca Keycloak'ta durur, `tbl_users` satırı ilk girişte açılır. E-postasını doğrulamazsa giriş yapamaz ve satırı hiç açılmaz. `account-worker` bu kayıtları 7 gün sonra Keycloak'tan siler (#993). Yoksa başkasının adresini yazan biri, asıl sahibinin o adresle üye olmasını engellerdi.

Yalnızca kayıt formundan gelen (`signup_terms` özelliği dolu) ve `tbl_users`'ta satırı olmayan kayıtlar silinir. Servis hesapları ve elle açılan yöneticiler de Keycloak'ta doğrulanmamış görünür, bu kural onları korur. Silmeden hemen önce kayda yeniden bakılır, o arada doğrulayan kişi kalır.

### Üyeyi engelleme

1. Yönetici bir neden seçip üyeyi engeller. Tek bir transaction içinde `blocked_at` dolar, `is_block_pending` `true` olur ve denetim kaydı yazılır. Kendini ve silinmiş bir hesabı engelleyemez. Engelli ya da yetkisi kaldırılmış bir yönetici, elindeki token bitmemiş olsa da bu işlemi yapamaz. Başka bir yöneticiyi engelleyemez, önce yetkisinin kaldırılması gerekir. Kimin yönetici olduğu Keycloak'tan okunur, Keycloak cevap vermezse engel yine kaydedilir.
2. `account` üyenin Keycloak'taki girişini ve oturumlarını kapatır, sonra `is_block_pending` `false` olur. Keycloak cevap vermezse engel kayıtlı kalır ve `account-worker` dakikada bir yeniden dener.
3. Engel kaldırılınca aynı yol ters yönde işler ve üye yeniden giriş yapabilir.

Keycloak'a yazarken `tbl_users` satırı kilitli durur. Art arda gelen engelleme ve kaldırma bu yüzden Keycloak'a sırayla gider. Hesap silme de bu kilidi bekler, böylece silinen hesabın girişi yeniden açılmaz.

Üyenin elindeki erişim token'ı engelden sonra en fazla 5 dakika daha geçer, hesap silmedeki sınırın aynısıdır.

## Verilen kararlar

- E-posta, parola ve roller Keycloak'ta durur. Bu servis e-postanın kopyasını tutmaz.
- Profil, Keycloak eklentisiyle değil, kullanıcının ilk girişinde açılır.
- Kullanıcı ve çalışma alanı kimlikleri (`uid`, `wids`) Keycloak'ta kullanıcıya yazılır ve token'la taşınır; diğer servisler kimlik için `account`'a sormaz (karar 2026-12-09).
- `workspace_id` kimliğini bu servis üretir. Kullanıcı ile çalışma alanı arasında üyelik tablosu vardır.
- Zorunlu onaylar token'da taşınır, cevap üreten servis denetler. Metinler `apps/web/legal/` altında sürümlü dosyalardır. Onaylar Keycloak'ın kayıt sayfasında değil, ilk girişten sonra bizim ekranımızda alınır (karar 2026-12-14, ADR 0013).
- Onaylar geçmiş olarak tutulur: her değişiklik yeni satırdır, onaylanan metnin sürümü kaydedilir.
- IP ve cihaz bilgisi açık halde değil, gizli anahtarla alınmış hash olarak tutulur.
- Hesap silinince Keycloak kaydı ve ad 25 gün, onay geçmişi 3 yıl sonra silinir. Süreler danışman teyidine kadar geçicidir (karar 2026-12-14, #191, bkz. [saklama süreleri](../../docs/DATA_RETENTION.md)).
- Veri indirme Faz 5'te, ChatGPT ve Claude'daki gibi ayarlardan istenen bir dosya olacak (karar 2026-12-14, #191).
- Deneme hakkı tarayıcı başına günde 1 mesajdır. IP sınırı ve günlük tavan yalnızca kötüye kullanımı yakalar (karar 2026-12-15, ADR 0014).

## Açık sorular

- Veri indirme dosyasını hangi servis toplayacak? Faz 5'te karar verilecek (bkz. [saklama süreleri](../../docs/DATA_RETENTION.md#veri-indirme)).
- Onay listesi ve metinler doğru mu? Geçici liste ADR 0013'te, KVKK danışmanı teyit edecek (#19).
- Günlük toplam ücretsiz mesaj tavanı kaç olacak? (Yönetim; aylık API bütçesiyle birlikte. Değer sonradan admin panelden değiştirilebilir.)
