# chat servisi — veritabanı şeması

Durum: kullanılıyor. Veritabanı: PostgreSQL, yalnızca `chat` servisine ait (`chat`).

Bu belge `chat` servisinin veritabanında hangi tabloların olduğunu, sütunlarını ve tabloların birbirine nasıl bağlandığını anlatır. Başka hiçbir servis bu tablolara erişmez.

## Genel çizim

```mermaid
erDiagram
    tbl_conversations ||--o{ tbl_messages : "içerir"
    tbl_conversations ||--o{ tbl_conversation_summaries : "özetleri"
    tbl_messages ||--|| tbl_message_contents : "içeriği"
    tbl_messages ||--o| tbl_message_ratings : "beğenisi"
    tbl_messages ||--o| tbl_message_reports : "şikâyeti"
    tbl_messages ||--o{ tbl_message_media_files : "görselleri"
    tbl_data_keys ||--o{ tbl_conversations : "başlığı şifreler"
    tbl_data_keys ||--o{ tbl_message_contents : "içeriği şifreler"
    tbl_data_keys ||--o{ tbl_conversation_summaries : "özeti şifreler"
    tbl_data_keys ||--o{ tbl_message_reports : "notu şifreler"
    tbl_data_keys ||--o{ tbl_idempotency_keys : "isteğin hash'ini şifreler"

    tbl_conversations {
        uuid id PK
        uuid workspace_id "NULL: anonim sohbet"
        uuid trial_session_id "NULL: üye sohbeti"
        uuid created_by "NULL: anonim sohbet"
        bytea title_encrypted
        text title_key_id
        text selection_mode "auto ya da manual"
        uuid selected_model_id "NULL: auto"
        boolean web_search
        timestamptz created_at
        timestamptz updated_at
        timestamptz summary_started_at "NULL: özet çıkarılmıyor"
        boolean summary_use_now "Topla dendi"
        timestamptz deleted_at "NULL: silinmemiş"
        timestamptz purge_after "NULL: silinmemiş"
    }
    tbl_messages {
        uuid id PK
        uuid conversation_id FK
        int seq
        int variant "yeniden üretme sürümü, varsayılan 1"
        text role
        text status
        text error_code
        text finish_reason "NULL: bitmemiş ya da kullanıcı mesajı"
        uuid model_id
        int input_tokens
        int output_tokens
        uuid reservation_id
        uuid media_job_id
        text image_aspect "NULL: metin sırası"
        text image_quality "NULL: metin sırası"
        integer image_width "NULL: boyut yazılmadı"
        integer image_height "NULL: boyut yazılmadı"
        timestamptz created_at
        timestamptz completed_at
        timestamptz cancel_requested_at "NULL: durdurma istenmedi"
    }
    tbl_message_contents {
        uuid message_id PK, FK
        bytea body_encrypted
        text key_id
    }
    tbl_conversation_summaries {
        uuid id PK
        uuid conversation_id FK
        int from_seq
        int to_seq
        bytea body_encrypted
        text key_id FK
        timestamptz created_at
        timestamptz activated_at "NULL: hazır, henüz kullanılmıyor"
    }
    tbl_message_ratings {
        uuid message_id PK, FK
        text rating "like ya da dislike"
        timestamptz rated_at
    }
    tbl_message_reports {
        uuid message_id PK, FK
        text reason
        bytea note_encrypted "NULL: not yok"
        text note_key_id FK "NULL: not yok"
        timestamptz created_at
        timestamptz reviewed_at "NULL: bakılmadı"
    }
    tbl_message_media_files {
        uuid message_id PK, FK
        uuid file_id PK
        int position
        int width "NULL: üretilen görsel"
        int height "NULL: üretilen görsel"
        timestamptz created_at
    }
    tbl_idempotency_keys {
        uuid key PK
        uuid scope_id PK "workspace_id ya da trial_session_id"
        bytea request_hash_encrypted
        text key_id FK
        uuid message_id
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
    tbl_deleted_accounts {
        uuid workspace_id PK
        uuid user_id
        timestamptz deleted_at
    }
    tbl_processed_events {
        uuid event_id PK
        text event_type
        timestamptz processed_at
    }
    tbl_data_keys {
        text id PK
        bytea wrapped_key
        text master_key_id
        text status
        timestamptz created_at
        timestamptz retired_at "NULL: emekli değil"
    }
```

`tbl_idempotency_keys`, `tbl_audit_logs`, `tbl_outbox`, `tbl_processed_events`, `tbl_deleted_accounts` ve `tbl_data_keys` iş tablosu değil, altyapı tablosudur. Hiçbiri iş tablolarını yabancı anahtarla göstermez. `tbl_data_keys`'i ise şifreli sütunların anahtar kimlikleri gösterir.

## Tablolar

### `tbl_conversations` — sohbetler

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `workspace_id` | uuid | evet | Sohbetin sahibi olan çalışma alanı. `account` servisinin verisi olduğu için FK değildir. Anonim sohbette boştur. |
| `trial_session_id` | uuid | evet | Üye olmayan ziyaretçinin geçici oturum kimliği. Üye sohbetinde boştur. |
| `created_by` | uuid | evet | Sohbeti başlatan kullanıcı. Anonim sohbette boştur. |
| `title_encrypted` | bytea | hayır | Sohbet başlığı, şifreli. Sohbet açılırken ilk mesajın ilk 50 karakterinden oluşturulur (kelime ortasında kesilmez, kısaltıldıysa sonuna "…" eklenir). Kullanıcı istediği zaman değiştirebilir. Yapay zekâyla başlık üretmek sonraya kaldı (karar 2026-12-09). |
| `title_key_id` | text | hayır | Başlığın hangi anahtarla şifrelendiği. FK → `tbl_data_keys.id`. |
| `selection_mode` | text | hayır | Kullanıcının tercihi: `auto` (router seçer) ya da `manual` (kullanıcı seçti). Varsayılan `auto`. |
| `selected_model_id` | uuid | evet | `manual` ise kullanıcının seçtiği model. `auto` ise boş. `model` servisinin verisi, FK değildir. |
| `web_search` | boolean | hayır | Model gerekirse internette arayabilir mi? Varsayılan `true`. Kullanıcı sohbette kapatabilir. Misafirin cevabında tercihe bakılmaz, arama hep istenir (ADR 0017). |
| `summary_started_at` | timestamptz | evet | Bir kopyanın bu sohbetin eski bölümünü özetlemeye başladığı zaman. Özetleyen yoksa boştur. |
| `summary_use_now` | boolean | hayır | Kullanıcı "Topla" dedi. Süren özetleme bitince özetler sohbetin dolması beklenmeden kullanılır ve sütun `false` olur. |
| `created_at` | timestamptz | hayır | Oluşturulma zamanı. |
| `updated_at` | timestamptz | hayır | Son mesajın ya da yeniden üretmenin zamanı. Sohbet listesi buna göre sıralanır. Başlık ya da model seçimi değişince değişmez, yani adı değişen sohbet listede yer değiştirmez (karar 2026-12-13, #165). |
| `deleted_at` | timestamptz | evet | Kullanıcı sildiğinde dolar (soft delete). Boşsa sohbet silinmemiştir. |
| `purge_after` | timestamptz | evet | Temizlik görevinin sohbeti kalıcı olarak sileceği zaman. `deleted_at` ile birlikte dolar. Kullanıcı tek bir sohbeti sildiğinde `deleted_at` + saklama süresi, hesabını sildiğinde `deleted_at` + 10 dakika olur (bkz. [Silme](#silme)). |

Kurallar:

- `workspace_id` ya da `trial_session_id` sütunlarından en az biri dolu olmalıdır (CHECK). Sahipsiz sohbet olmaz.
- `workspace_id` ile `created_by` ya ikisi birden boş ya da ikisi birden doludur (CHECK). Üye mesajının olayı ikisini de taşımak zorunda.
- `deleted_at` ile `purge_after` ya ikisi birden boş ya da ikisi birden doludur (CHECK).
- `selection_mode` yalnızca `auto` ya da `manual` olabilir; `manual` ise `selected_model_id` dolu, `auto` ise boştur (CHECK). Ücretsiz denemede tercih ne olursa olsun deneme kuralı uygulanır (olayda `selection_mode = trial`).

### `tbl_messages` — mesajlar

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `conversation_id` | uuid | hayır | Mesajın ait olduğu sohbet. FK → `tbl_conversations.id`. |
| `seq` | integer | hayır | Sohbet içindeki sıra numarası (1, 2, 3...). Bir sıra, bir kullanıcı mesajı ile ona verilen cevap sürümlerinden oluşur. Kullanıcı mesajı ve cevapları aynı `seq`'i taşır. |
| `variant` | integer | hayır | Aynı sıradaki cevabın sürümü. İlk cevap `1`; kullanıcı "yeniden üret" dedikçe aynı `seq` ile `2`, `3`… eklenir. Kullanıcı mesajında hep `1`. Varsayılan `1`. |
| `role` | text | hayır | Mesajı kim yazdı: `user` (insan) ya da `assistant` (model). |
| `status` | text | hayır | `pending`, `streaming`, `completed`, `failed`, `cancelled`. |
| `error_code` | text | evet | `status = failed` ise hatanın kodu. |
| `finish_reason` | text | evet | Cevap neden bitti: `stop` (normal), `length` (uzunluk sınırı, arayüz "devam et" gösterebilir), `cancelled` (kullanıcı durdurdu), `content_filter` (sağlayıcı içerik filtresi). Yalnızca biten `assistant` mesajında doludur. |
| `model_id` | uuid | evet | Cevabı üreten model. `model` servisinin verisi, FK değildir. Yalnızca `assistant` mesajında doludur. `pending` satır yazılırken tahmindeki birinci tercih yazılır, cevap bitince cevabı gerçekten üreten modelle güncellenir. |
| `selection_mode` | text | evet | Modeli kim seçti: `auto`, `manual` ya da `trial`. Tahminden gelir, `pending` satırla birlikte yazılır. Yalnızca `assistant` mesajında doludur. |
| `requested_model_id` | uuid | evet | Kullanıcının elle seçtiği model. Yalnızca `manual` seçimde doludur. |
| `task_type` | text | evet | Sorunun görev türü, ör. `coding`. Yönlendirici söyler (ADR 0018), yeniden üretilen cevap devralır. Sorulmadıysa ya da cevap alınamadıysa boştur. |
| `classifier_version` | text | evet | Türü tahmin eden yöntemin sürümü, ör. `llm-v1/gpt-6-luna/low`. `none`, türün hiç sorulmadığını ya da yönlendiriciye ulaşılamadığını söyler. Yalnızca `assistant` mesajında doludur. |
| `fallback_from_model_id` | uuid | evet | Yedeğe geçildiyse hata veren ilk model. Cevap bitince yazılır. |
| `input_tokens` | integer | evet | Modele giden token sayısı. Yalnızca `assistant` mesajında, cevap bitince dolar. |
| `output_tokens` | integer | evet | Modelden gelen token sayısı. Yalnızca `assistant` mesajında, cevap bitince dolar. |
| `reservation_id` | uuid | evet | `billing` servisinden alınan kredi rezervinin kimliği. Yalnızca `assistant` mesajında doludur. Anonim deneme mesajında boştur (kredi değil deneme hakkı düşer). Görsel ve video cevabında da boştur; o rezervi `media-jobs` alır. Kredi sistemi Faz 5'te geldiği için o zamana kadar üye mesajında da boştur, `chat` rezerv adımını atlar. |
| `media_job_id` | uuid | evet | Cevap bir görsel ise `media-jobs` servisindeki işin kimliği. FK değildir. Metin cevabında boştur. Görselin dosya kimlikleri `media.completed` gelince `tbl_message_media_files`'a yazılır (ADR 0015). Yalnızca boyutu değiştirilen görselin cevabı, onu çizen önceki cevabın işini ve dosyalarını taşır ve doğrudan `completed` yazılır (ADR 0022). |
| `image_aspect` | text | evet | Görsel sırasının oranı: `square`, `landscape`, `portrait`, `wide` ya da `tall`. Sorunun ve cevabın ikisinde de doludur, metin sırasında boştur. Arayüz bekleme kartını bu orana göre çizer, yeniden üretme aynı ayarla iş açar. |
| `image_quality` | text | evet | Görsel sırasının kalitesi: `low` ya da `medium`. `image_aspect` ile birlikte doludur. |
| `image_width`, `image_height` | integer | evet | Kullanıcının mesajına yazdığı görsel boyutu, piksel. Sorunun ve cevabın ikisinde de durur, boyut yazılmadıysa boştur. Oran ve kalite gibi bir ayardır, mesajın metni değildir, bu yüzden şifrelenmez (ADR 0022). |
| `created_at` | timestamptz | hayır | Oluşturulma zamanı. |
| `completed_at` | timestamptz | evet | Cevabın bittiği ya da hata verdiği zaman. Süre ölçümü için. |
| `cancel_requested_at` | timestamptz | evet | Kullanıcı "Durdur" dediğinde (ya da sohbeti sildiğinde) dolar. Durdurma ucu bu alanı doldurduktan sonra model servisinin durdurma ucunu hemen çağırır. Cevabı üreten süreç de alana düzenli aralıklarla bakar (öneri: her saniye). İşareti görünce `model`'le bağlantıyı kesmez, durdurma ucunu kendisi bir kez daha çağırır. Bağlantıyı kesmek cevabı `cancelled` değil `interrupted` yapardı (bkz. `contracts/openapi/model.yaml`). `model`'e hiç ulaşılamazsa cevap sonuna kadar üretilir ve normal ücretlendirilir. Tutar rezervin içinde kaldığı için bu kabul edilebilir. Yalnızca akan `assistant` mesajında anlamlıdır. |

Kurallar:

- `(conversation_id, seq, role, variant)` benzersizdir (UNIQUE). Kullanıcı mesajı ve ilk cevap aynı sırada `variant = 1` taşır, bu yüzden kurala `role` da girer. Aynı sırada birden çok cevap sürümü olabilir, ama aynı sürüm iki kez olamaz.
- Kullanıcı mesajı `completed` durumuyla yazılır: `role = user` ise `status = completed`'dir (CHECK). Diğer durumlar yalnızca cevaplar içindir.
- `selection_mode` ve `classifier_version` `assistant` mesajında dolu, `user` mesajında boştur (CHECK). Bekçi görev olayın seçim alanlarını bu sütunlardan okur.
- `selection_mode` yalnızca `auto`, `manual` ya da `trial` olabilir (CHECK). `requested_model_id` `manual` seçimde dolu, diğer bütün mesajlarda boştur (CHECK). Olay sözleşmesi de aynısını istiyor.
- `error_code` `failed` mesajda dolu, diğer durumlarda boştur (CHECK).
- `image_aspect` ve `image_quality` birlikte dolu ya da birlikte boştur (CHECK). `image_width` ve `image_height` de birlikte doludur ve yalnızca görsel sırasında bulunur (CHECK). Cevapta `media_job_id` doluysa görselin ayarları da doludur, boşsa ikisi de boştur (CHECK). Görsel isteği başarısız olursa satır yazılmadığı için görsel cevabının hep işi vardır.
- Bir sohbette aynı anda tek cevap akar: `tbl_messages (conversation_id)` üzerinde, yalnızca `role = 'assistant'` ve `status IN ('pending', 'streaming')` olan satırlara uygulanan koşullu UNIQUE kural. İkinci akış açılmak istenirse kural çakışır ve istek `409 answer_in_progress` alır.
- Bir cevabın son durumunu (`completed`, `cancelled`, `failed`) yalnızca onu üreten süreç yazar; durdurma ucu yalnızca `cancel_requested_at`'i doldurur. Tek istisna bekçi görevdir; o da durumu koşullu değiştirir (bkz. [Yarıda kalan cevap](#yarıda-kalan-cevap)). Üreten süreç çökmüşse durdurulmak istenen cevap da bekçi görevle `failed` (`interrupted`) olur.
- `role = user` ise `variant = 1`'dir (CHECK). Yeniden üretme yalnızca cevaplar içindir.
- Bir sıradaki güncel cevap, en büyük **başarılı** `variant`'tır. Başarılı sürüm: `status` değeri `completed` ya da `cancelled` olan ve metin içeriği boş olmayan sürüm. `failed` sürüm ve hiç metin içermeyen sürüm (ör. hiç metin üretilmeden durdurulan ya da içerik filtresine takılan cevap) güncel cevap olamaz. Görsel ve video cevabı (`media_job_id` dolu) `completed` ise başarılı sayılır. Geçmişe isteğin metni ve kısa bir notla girer: "[Bu isteğe bir görsel oluşturuldu ve kullanıcıya gösterildi. Görseli göremezsin.]". Not, metin modelinin görselin içeriğini uydurmaması için böyle yazıldı. Oluşturulamayan görselin sırası geçmişe hiç girmez ve sonraki soruyla birleşmez, çünkü onunla ilgisi yoktur. Örnek: Ayşe'nin 2. sıradaki cevabı iyi gelir (`variant = 1`), yeniden üretir ve yeni sürüm hata verir (`variant = 2`, `failed`); güncel cevap yine 1. sürümdür. Ayrıca "güncel mi" sütunu tutulmaz (hesaplanabilen veri saklanmaz).
- Ekranda her sıranın gösterilen sürümü: akan bir sürüm (`pending` ya da `streaming`) varsa o, yoksa güncel cevap. Sırada hiç başarılı sürüm yoksa en büyük sürüm gösterilir; arayüz hatayı ve "Yeniden dene"yi gösterir. Bilerek: başarısız bir yeniden üretmenin hatası akış sırasında görünür, sayfa yenilenince ekranda yine iyi cevap durur; hatalı sürüm yalnızca sürümler arasında gezinirken ("2/2") görünür.
- Modele gönderilen sohbet geçmişi her sıranın kullanıcı mesajından ve güncel cevabından oluşur. Sağlayıcıların bir kısmı kullanıcı ve model mesajlarının sırayla gelmesini ister, bu yüzden geçmişte iki kullanıcı mesajı art arda gelmez: başarılı cevabı olmayan bir sıranın kullanıcı mesajı, sonraki kullanıcı mesajıyla birleştirilir (içerik parçaları sırayla tek mesajda toplanır). Örnek: Ayşe'nin 3. sıradaki cevabı hata verdi, Ayşe yeniden üretmeden 4. mesajı yazdı; modele 3. ve 4. mesaj tek bir kullanıcı mesajı olarak gider. Böylece model iki soruyu da görür (karar 2026-12-09). Birleşen mesaj kullanıcı girdisi sınırlarına (100.000 karakter, 20 parça) tabi değildir; bu sınırlar yalnızca kullanıcının gönderdiği tek mesaja uygulanır. Yeniden üretmede geçmiş o sıranın kullanıcı mesajıyla biter; aynı sıranın önceki sürümleri geçmişe girmez.
- Her sürüm ayrı bir mesajdır: kendi `id`'si, rezervi ve `message.completed` olayı vardır. Yeniden üretilen her cevap ayrıca ücretlendirilir.
- `finish_reason` yalnızca yukarıdaki dört değerden biri olabilir (CHECK).
- `role` yalnızca `user` ya da `assistant` olabilir (CHECK).
- `status` yalnızca yukarıdaki beş değerden biri olabilir (CHECK).
- Token sayıları 0 ya da pozitiftir (CHECK).
- Kullanıcı cevabı durdurursa mesaj `cancelled` olur, o ana kadar gelen kısım saklanır ve gösterilir. Durdurma hata değildir: `message.completed` olayı `finish_reason = cancelled` ile yayınlanır, üretilen kısım ücretlendirilir (karar 2026-12-09).
- Bizim taraftaki hata (sağlayıcı hatası, zaman aşımı, `chat` ile `model` arasındaki bağlantının kopması) mesajı `failed` yapar ve `message.failed` yayınlanır. Kullanıcıdan kredi alınmaz.
- Cevaptan önce sıra: `model`'den tahmini maliyet ve seçim alınır → bu tutarla `billing`'den rezerv istenir → cevap `model`'den istenir. `chat` tutarı olduğu gibi iletir; kredi birimini ve model fiyatlarını bilmez (karar 2026-12-09).
- Ayrıntılı sıra (yarışları önlemek için, #12):
  1. `Idempotency-Key` bakılır; anahtar biliniyorsa yeni iş yapılmaz (bkz. `tbl_idempotency_keys`).
  2. Kullanıcının hız sınırına bakılır, doluysa `429` döner. Yeni mesajda `model`'e görsel istenip istenmediği sorulur. İsteniyorsa bu sıra burada biter ve görsel akışı başlar, misafir `403 membership_required` alır (ADR 0018). İstenmiyorsa cevabın `message_id`'si üretilir. `model`'den tahmin ve seçim, `billing`'den bu kimlikle rezerv alınır. Kredi yetmezse cevap kısaltılıp yeni bir `message_id` ile bir kez daha istenir. Buradaki hatalar (402, 422, 429, 503) hiçbir satır bırakmaz.
  2b. İstek içerik denetiminden geçer (#368). `chat` yalnızca kullanıcının son sorusunun metnini gönderir; sohbetin geçmişi gitmez, çünkü geçmiş gönderildiği anda denetlenmişti ve her mesajda yeniden göndermek hem gecikmeyi büyütür hem eski bir mesaj yüzünden yeni soruyu engellerdi. Eklenen görselin dosyası `media-jobs`'ta olduğu için onu `checkFiles` denetler. Çağrı yönlendirmeyle birlikte yapılır, ikisi de `model`'e gider. Engellenen istek `422 content_blocked` alır (kendine zarar verme konusunda `content_blocked_self_harm`), kredi ayrılmaz ve hiçbir satır yazılmaz. Denetim cevap vermezse metin geçer. Misafirin hakkı denetimden sonra düştüğü için engellenen misafirin hakkı yanmaz.
  3. Tek transaction: sohbet satırı kilitlenir (`FOR UPDATE`, `seq` iki kez verilmesin diye), anahtar, kullanıcı mesajı ve `pending` cevap yazılır. `pending` cevap tahminden gelen seçimi taşır (`model_id`, `selection_mode`, `requested_model_id`, `task_type`, `classifier_version`).
  4. Transaction çakışırsa (aynı anahtar, sohbette akan başka cevap ya da geçmiş okunduktan sonra eklenen yeni bir cevap) kaybeden istek rezervini iptal eder ve `409` alır (`request_in_progress` ya da `answer_in_progress`). Aynı anahtarda kaybeden, kazananın anahtar satırını okur: `message_id` oradan gelir; isteğin hash'i farklıysa cevap `422 idempotency_key_reused` olur.
  5. Akış başlar. Model servisi cevap isteğine 200 dışında bir cevap verirse (ör. 409, 503) mesaj `failed` olur. Olayda `model_id` tahmindeki birinci tercih, `error_code` da `model_unavailable` olur; token ve fiyat alanları boş, maliyet 0 kalır ve kullanıcıdan ücret alınmaz.
- Yeniden üretmede sıra aynıdır. Tek fark 3. adımdadır: kullanıcı mesajı yazılmaz, `pending` cevap aynı `seq`'e bir sonraki `variant` ile eklenir.
- Misafirde (ücretsiz deneme) sıra aynıdır, şu farklarla: hakkı düşürmeyen kontroller (doğrulama, sohbetin sahipliği, akan cevap) hak düşmeden önce yapılır; 2. adımda `model`'den tahmin ve seçim, `billing`'den de günlük frende yer, hak düşmeden önce alınır. Sonra `account`'un ücretsiz hak ucu (`consume`) kullanıcı mesajının kimliğiyle çağrılır. Misafirin kredisi olmadığı için `reservation_id` boş kalır, hak yoksa frendeki yer geri verilir. Kullanıcı mesajının kimliği `Idempotency-Key`'den belirlenimli üretilir (ör. UUIDv5(`trial_session_id`, anahtar)); aynı anahtarla eşzamanlı gelen tekrar bu yüzden ikinci hak düşürmez, transaction'da anahtar çakışmasına düşer, frendeki yerini geri verir ve `409 request_in_progress` alır. Hak yoksa hiçbir satır yazılmaz ve istek `429 trial_exhausted` alır. Misafir yalnızca kendi oturumunun ve `workspace_id IS NULL` olan sohbetlerini görür.
- Misafirin hata veren cevabı yeniden denenirken `consume` ilk sorunun kimliğiyle (`retry_of`) çağrılır, yeni hak düşmez. Bu yol yalnızca son cevap `failed` ise açıktır (ADR 0014).
- Sahiplenme, misafirin cevabı hâlâ üretilirken olabilir. Cevap bitince yayınlanan olayın türü (üye ya da deneme dalı) isteğin başladığı andaki duruma göre seçilir. İstek misafir yolundan geldiyse (`selection_mode = trial`) olay deneme dalındadır: `trial_session_id` dolu, `workspace_id`, `user_id` ve `reservation_id` boş. Sonradan yapılan sahiplenme olayı değiştirmez.
- Olaydaki `user_id`, sohbetin `created_by` alanından alınır. İlk sürümde her çalışma alanının tek üyesi olduğu için bu, mesajı gönderen kişidir. Kurumsal sürümde mesajı gönderen ayrıca tutulmalı.
- Yedek model: `model` yedek modele yalnızca ilk metin parçası gönderilmeden önce geçer. Metin akmaya başladıktan sonraki hata mesajı `failed` yapar. `model_id` cevabı gerçekten üreten modeldir.
- Bir cevabın süre sınırı 5 dakikadır; aşan cevap `failed` (`timeout`) olur. `chat` rezerv isterken bu süre sınırını `billing`'e bildirir.
- İçerik ne zaman yazılır: kullanıcı mesajının içeriği modele gitmeden önce yazılır. Cevabın içeriği akış sırasında bellekte toplanır ve cevap bittiğinde (`completed` ya da `cancelled`) durumla aynı transaction içinde bir kez yazılır. `chat` akış sırasında çökerse yarım metin kaybolur; kullanıcıdan kredi alınmadığı için kaybı yoktur, "Yeniden dene" ile yeni bir cevap üretir (karar 2026-12-09).
- Yarıda kalan cevaplar bir bekçi görevle kapatılır, bkz. [Akışlar](#yarıda-kalan-cevap).

Bilinçli olarak tutulmayanlar:

- Mesajın maliyeti: maliyeti `model` hesaplar ve cevabın sonunda `chat`'e döner. `chat` maliyeti ve fiyatı tabloya yazmaz, yalnızca `message.completed` ve `message.failed` olaylarına koyup iletir. Platformun ödediği ek tutar (`platform_cost`), nedenleri (`cost_notes`), yedeğe geçilen ilk modelin payı (`fallback_from_cost`) ve tutarın sağlayıcı anahtarlarına bölünmüş hali (`key_costs`) de böyledir. Krediye çevirmek `billing`'in, kaydetmek `usage`'ın işidir. `chat` tabloda yalnızca token sayılarını tutar.
- Sohbetin toplam token'ı: mesajların toplamından hesaplanabilir. Ayrıca saklanırsa iki değer birbirini tutmayabilir.

### `tbl_message_contents` — mesaj içerikleri (şifreli)

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `message_id` | uuid | hayır | Birincil anahtar ve FK → `tbl_messages.id`. Her mesajın en fazla bir içeriği vardır (bire-bir). Yarıda kalıp `failed` olan cevabın içerik satırı olmayabilir. |
| `body_encrypted` | bytea | hayır | Mesajın içeriği, şifreli. Şifresi çözülünce bir parça listesidir (JSON): `[{"type": "text", "text": "…"}]`. İnternette aranan cevapta sona bir parça daha eklenir: `{"type": "web_search", "sources": [{"url": "…", "title": "…"}]}`. Bu parça modele gönderilen geçmişe girmez, mesaj uçları onu `web_search` alanında döner. Görselin dosya kimlikleri buraya değil, şifresiz `tbl_message_media_files`'a yazılır. "+" menüsünden istenen görselin cevabında içerik satırı yoktur. Yazıyla istenen görselin cevabında çizilen tarif buradadır (ADR 0018). Tarif API'de dönmez, yeniden oluşturma ve modele giden geçmiş onu kullanır. |
| `key_id` | text | hayır | Hangi veri anahtarıyla şifrelendiği. FK → `tbl_data_keys.id`. Anahtar değiştirilse de (rotasyon) eski mesajlar çözülebilsin diye. |

İçerik ayrı tabloda durur. Böylece mesaj listesi, durum ve token gibi sorgular şifreli büyük veriye dokunmaz. İçerik okuma yetkisi de ayrı tutulabilir.

### `tbl_conversation_summaries` — uzun sohbetin özetleri (şifreli)

Uzun sohbette eski mesajların yerine modele bu özetler gider (ADR 0020). Mesajların kendisi silinmez.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. Özetin şifresi bu kimliğe bağlıdır. |
| `conversation_id` | uuid | hayır | FK → `tbl_conversations.id`. |
| `from_seq` | integer | hayır | Özetlenen ilk sıra. |
| `to_seq` | integer | hayır | Özetlenen son sıra. |
| `body_encrypted` | bytea | hayır | Özetin metni, şifreli. |
| `key_id` | text | hayır | Hangi veri anahtarıyla şifrelendiği. FK → `tbl_data_keys.id`. |
| `created_at` | timestamptz | hayır | Yazıldığı zaman. |
| `activated_at` | timestamptz | evet | Özetin modele gitmeye başladığı zaman. Boşsa özet hazır bekliyor ve kullanıcıya gösterilmiyor. |

- `(conversation_id, from_seq)` benzersizdir (UNIQUE), yani aynı bölüm iki kez yazılamaz. `to_seq`, `from_seq`'ten küçük olamaz (CHECK).
- Özeti `chat`'in API süreci çıkarır. Başlarken sohbetin `summary_started_at` sütununu doldurur, başka bir kopya o dururken aynı sohbeti özetlemez. İş bitince sütun boşalır. Süreç çökerse 5 dakika sonra yeniden denenebilir.
- Özetler, sohbet satırı kilitlenerek tek transaction'da yazılır. Sohbet bu arada silindiyse hiçbir şey yazılmaz.
- Bir sohbetin özetleri birinci sıradan başlar ve aralıksız devam eder. Son sıra hiç özetlenmez. Yalnızca son cevap yeniden üretilebildiği için yazılmış bir özet hiç eskimez.
- Uzun metinler ve kodlar bu tabloya yazılmaz. Modele aynen gidecekleri için istek anında mesajlardan alınır (`chat_service/domain/summary.py`).
- Sohbet kalıcı silinirken özetleri de silinir. Ayrı bir saklama süresi yoktur.
- `CHAT_SUMMARIES=false` iken bu tablo okunmaz.

### `tbl_message_media_files` — mesajın görselleri

Kullanıcının mesajına eklediği görseller mesajla aynı transaction'da buraya yazılır (ADR 0021). Üretilen görselde ise `media.completed` gelince görselin dosya kimlikleri bu tabloya yazılır (ADR 0015). Dosyanın kendisi `media-jobs`'ta, şifreli depoda durur.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `message_id` | uuid | hayır | Birincil anahtarın parçası ve FK → `tbl_messages.id`. Görselin eklendiği `user` mesajı ya da görseli bekleyen `assistant` mesajı. |
| `file_id` | uuid | hayır | Birincil anahtarın parçası. `media-jobs`'taki dosyanın kimliği. Başka servisin verisi, FK değildir. |
| `position` | integer | hayır | Dosyanın mesajdaki sırası, 0'dan başlar. |
| `width` | integer | evet | Görselin genişliği, piksel. Yalnızca kullanıcının eklediği görselde doludur. Yarıda kesilen cevapta görselin token'ı bundan hesaplanır. |
| `height` | integer | evet | Görselin yüksekliği, piksel. `width` ile birlikte doludur. |
| `created_at` | timestamptz | hayır | Yazıldığı zaman. |

- `(message_id, position)` benzersizdir (UNIQUE), `position` eksi olamaz (CHECK).
- `width` ve `height` birlikte dolu ya da birlikte boştur, doluysa sıfırdan büyüktür (CHECK).
- Kimlikler şifresiz durur. Dosya kimliği rastgele bir numaradır, ne görseli ne de istek metnini gösterir. Olayı `chat-worker` işliyor ve onun ana anahtarı bilerek yok. Kimlikler şifreli içeriğe yazılsaydı worker'a bütün sohbetleri çözebilecek anahtarı vermem gerekirdi (karar 2026-12-21).
- Üretilen görselin satırları mesajın durumu `pending`'den `completed`'a geçtiği transaction'da yazılır. Durum değişmezse (mesaj yok, cevap zaten bitti ya da olay başka bir işin) hiçbir şey yazılmaz. Aynı olay ikinci kez gelirse bu yüzden ikinci satır oluşmaz.
- Sohbet kalıcı silinirken bu satırlar da silinir. Ayrı bir saklama süresi yoktur.

### `tbl_message_ratings` — beğeniler

Kullanıcının beğendiği ve beğenmediği cevaplar (#201). Router'ın ikinci sürümünde hangi modelin hangi işte beğenildiğine bu tablodan bakacağım.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `message_id` | uuid | hayır | Birincil anahtar ve FK → `tbl_messages.id`. Bir cevabın en fazla bir seçimi olur. |
| `rating` | text | hayır | `like` (beğendi) ya da `dislike` (beğenmedi). |
| `rated_at` | timestamptz | hayır | Son seçimin zamanı. Kullanıcı seçimini değiştirince yenilenir. |

- `rating` yalnızca `like` ya da `dislike` olabilir (CHECK).
- Seçim bir sıraya değil, tek bir cevap sürümüne aittir. Kullanıcı ilk cevabı beğenmeyip yeniden ürettiği cevabı beğenebilir.
- Kullanıcı seçimini geri alınca satır silinir. Önceki seçimler saklanmaz.
- Yalnızca biten ve metni olan cevap işaretlenebilir. Bu kuralı tablo değil kod denetler (`can_be_rated`, `chat_service/domain/message.py`).
- Cevabı hangi modelin ürettiği ve görev türü `tbl_messages`'ta yazdığı için burada tekrar tutulmaz.
- Seçimi kimin yaptığı yazılmaz, çünkü ilk sürümde çalışma alanının tek üyesi vardır. Kurumsal sürümde bir cevabı birden çok kişi işaretleyebilirse kullanıcının kimliği de anahtara girmeli.
- Sohbet kalıcı silinirken beğenileri de silinir. Router verisinin sohbet silindikten sonra da kalması gerekirse bunu ayrıca tasarlamam gerekir.

### `tbl_message_reports` — şikâyetler

Kullanıcının şikâyet ettiği cevaplar (#978). Şikâyet, mesajın metnini kopyalamaz.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `message_id` | uuid | hayır | Birincil anahtar ve FK → `tbl_messages.id`. Bir cevabın en fazla bir şikâyeti olur. |
| `reason` | text | hayır | `inaccurate` (yanlış bilgi), `harmful` (tehlikeli), `offensive` (kırıcı), `illegal` (yasa dışı), `refused` (isteği gereksiz yere reddetti) ya da `other` (başka). |
| `note_encrypted` | bytea | evet | Kullanıcının notu, şifreli. En çok 1.000 karakter. |
| `note_key_id` | text | evet | FK → `tbl_data_keys.id`. Notla birlikte dolar (CHECK). |
| `created_at` | timestamptz | hayır | Şikâyetin zamanı. |
| `reviewed_at` | timestamptz | evet | Bir yöneticinin şikâyete baktığı zaman. Kimin baktığı `tbl_audit_logs`'ta yazar. |

- Şikâyet geri alınmaz ve değişmez. İkinci istek gelirse ilk kayıt kalır.
- `other` seçilince not zorunludur. Bu kuralı tablo değil kod denetler.
- Çalışma alanı ve cevaplayan model burada tutulmaz, mesajdan ve sohbetten okunur.
- Şikâyet, sohbeti kalıcı silinirken onunla birlikte silinir.

### `tbl_data_keys` — veri anahtarları

Mesaj içeriklerini, sohbet başlıklarını, özetleri ve isteklerin hash'lerini şifreleyen anahtarlar burada durur (ADR 0009). Her anahtar, ana anahtarla şifrelenmiş haliyle saklanır. Ana anahtar bu veritabanında durmaz, bu yüzden tablonun bir kopyası tek başına işe yaramaz.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | text | hayır | Birincil anahtar. Mesajlardaki ve sohbetlerdeki `key_id` bu değeri gösterir. |
| `wrapped_key` | bytea | hayır | Veri anahtarı, ana anahtarla şifrelenmiş. |
| `master_key_id` | text | hayır | Veri anahtarını hangi ana anahtarın şifrelediği. Ana anahtar değişince satırlar yeni ana anahtarla yeniden şifrelenir. |
| `status` | text | hayır | `active` (yeni değerler bununla şifrelenir) ya da `retired` (yalnızca eski değerleri açmak için durur). |
| `created_at` | timestamptz | hayır | Anahtarın oluşturulduğu zaman. |
| `retired_at` | timestamptz | evet | Emekliye ayrıldığı zaman. |

- `status` yalnızca `active` ya da `retired` olabilir (CHECK).
- Aynı anda yalnızca bir anahtar `active` olabilir. Bunu `status = 'active'` koşullu benzersiz bir index sağlar.
- `retired_at` emekli anahtarda dolu, etkin anahtarda boştur (CHECK).
- Bir anahtarla şifrelenmiş değer kaldıkça o anahtarın satırı silinemez. Bunu başlıktaki, içerikteki, özetteki ve istek anahtarındaki yabancı anahtarlar sağlar, çünkü anahtar kaybolursa o değerler bir daha okunamaz (karar 2026-12-13).
- İlk anahtarı `chat` açılırken kendisi oluşturur. İki kopya aynı anda açılırsa tek etkin anahtar kuralı ikincisini durdurur, o da birincinin anahtarını kullanır.
- Tabloda kullanıcıya ait veri yok, bu yüzden `user.deleted` olayında bu tabloya dokunulmaz.

### `tbl_idempotency_keys` — tekrarlanan istekler

Mesaj gönderme, sohbet açma ve yeniden üretme uçları `Idempotency-Key` başlığını zorunlu ister (bkz. `contracts/openapi/README.md`, 3. bölüm). Aynı anahtarla gelen ikinci istek ikinci bir cevap üretmez.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `key` | uuid | hayır | İstemcinin gönderdiği anahtar. |
| `scope_id` | uuid | hayır | Anahtarın sahibi: üyede `workspace_id`, misafirde `trial_session_id`. |
| `request_hash_encrypted` | bytea | hayır | İsteğin hash'i, şifreli. Hash şunlardan üretilir: yöntem + adres şablonu + adresteki kimlikler + gövde. Gövdesi olmayan yeniden üretme de böylece ayırt edilir. Aynı anahtar farklı istekle gelirse `422 idempotency_key_reused`. Mesajın metni de hash'e girdiği için düz hash'ten kısa bir mesaj tahmin edilebilirdi. Şifreli değer `message_id`'ye bağlıdır (karar 2026-12-13). |
| `key_id` | text | hayır | Hash'in hangi veri anahtarıyla şifrelendiği. FK → `tbl_data_keys.id`. |
| `message_id` | uuid | hayır | Bu istekle oluşturulan cevabın (`assistant`) kimliği. Akan cevap saklanamadığı için saklanan "cevap" budur. |
| `created_at` | timestamptz | hayır | Kayıt zamanı. 24 saat sonra silinir. |

Kurallar:

- Birincil anahtar `(scope_id, key)`. Farklı çalışma alanlarının anahtarları çakışmaz.
- Satır, kullanıcı mesajı ve cevabın `pending` satırıyla aynı transaction içinde yazılır (bkz. `tbl_messages` → ayrıntılı sıra).
- Aynı anahtar tekrar gelirse `message_id`'deki mesajın durumuna bakılır: `pending` ya da `streaming` ise `409 request_in_progress` (gövdede `message_id`), bitmişse mesajın son hali JSON olarak döner.

### `tbl_guest_settings` — misafirin mesaj sınırı

Tek satırlık ayar (#1043). `max_characters`, misafirin bir mesajda yazabileceği en fazla karakterdir. 500 ile 10.000 arasındadır (CHECK). Başlangıç değerini migration yazar: 4.000. Her misafir mesajında yeniden okunur, bu yüzden değişiklik hemen geçerli olur. Misafirin açık olup olmadığı ve günlük hakkı `account`'tadır.

### `tbl_audit_logs` — yönetici işlemleri

Bir yönetici şikâyeti "bakıldı" diye işaretleyince ya da misafirin mesaj sınırını değiştirince, aynı transaction'da buraya bir satır yazılır (#980). Tanımı bütün servislerde aynıdır ([ADR 0008](../../docs/adr/0008-admin-denetim-kaydi.md)). Satırda kullanıcının notu yoktur, yalnızca şikâyet edilen mesajın kimliği vardır. Sohbet silinince bu satır kalır.

### `tbl_outbox` — giden olaylar

Mimari kural: olay yayınlayan servis outbox desenini kullanır. `chat`, bir mesajı kaydettiği aynı transaction içinde olayı bu tabloya yazar. Ayrı bir süreç tabloyu okuyup olayı RabbitMQ'ya gönderir ve `published_at` sütununu doldurur. Tablonun tanımı bütün servislerde aynıdır ve `libs/platform`'daki `outbox_table` fonksiyonundan gelir. Zarfın `producer` alanı tabloda yoktur, gönderen süreç kendi servisinin adını yazar.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Olayın kimliği (`event_id`). Tüketiciler tekrarı bununla anlar. |
| `event_type` | text | hayır | Ör. `message.completed`, `message.failed`. |
| `payload` | jsonb | hayır | Olayın içeriği. Şeması `contracts/events/` altındadır. Mesaj metni asla buraya yazılmaz. |
| `event_version` | integer | hayır | Payload şemasının sürümü (zarftaki `event_version`). Bir olayın iki sürümü bir süre birlikte gönderildiğinde satırları bu ayırır. |
| `traceparent` | text | hayır | Olayı yazan isteğin W3C `traceparent` değeri. Gönderen süreç bunu RabbitMQ mesajının başlığına koyar. Zarftaki `trace_id` bu değerin içinden çıkarılır, ayrıca saklanmaz. |
| `created_at` | timestamptz | hayır | Olayın yazıldığı zaman (zarftaki `occurred_at`). PostgreSQL'de transaction'ın başladığı andır, commit anı değildir. |
| `published_at` | timestamptz | evet | Kuyruğa gönderildiği zaman. Boşsa henüz gönderilmemiştir. Gönderilen satır 7 gün sonra silinir. |
| `attempts` | integer | hayır | Olayın kaç kez gönderilemediği. Yeni olayda 0'dır. |
| `next_attempt_at` | timestamptz | hayır | Olayın en erken ne zaman gönderileceği. Yeni olayda yazıldığı andır, yani hemen gönderilir. Harcaması bilinmeyen hatada 1 saat sonrasıdır (bkz. [Geç öğrenilen harcama](#geç-öğrenilen-harcama)). Gidemeyen olayda her denemede ileri alınır, bekleme en fazla bir dakikadır. |

### `tbl_deleted_accounts` — silinmiş hesaplar

`user.deleted` olayındaki her çalışma alanı için bir satır. Hesap silindikten sonra açılan sohbetler bu listeyle bulunur. Satır aynı zamanda silmenin bu serviste yapıldığının kaydıdır. Sütunları bütün servislerde aynıdır, tanımı `libs/platform` içindedir.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `workspace_id` | uuid | hayır | Birincil anahtar. Silinen hesabın çalışma alanı. |
| `user_id` | uuid | hayır | Silinen kullanıcı. |
| `deleted_at` | timestamptz | hayır | Olayın bu serviste işlendiği zaman. Satır 3 yıl sonra silinir. |

### `tbl_processed_events` — işlenmiş olaylar

Mimari kural: olay tüketicileri idempotent olur. `chat`'in dinlediği olaylar (`user.registered`, `media.completed`, `media.failed`, `user.deleted`) işlendikten sonra buraya yazılır. Aynı olay tekrar gelirse yok sayılır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `event_id` | uuid | hayır | Birincil anahtar. İşlenen olayın kimliği. |
| `event_type` | text | hayır | Olayın türü. |
| `processed_at` | timestamptz | hayır | İşlendiği zaman. Satır 90 gün sonra silinir. |

## Index'ler

Index'ler, ekranın sık sorduğu sorular için açılır:

| Index | Hangi soru için |
| --- | --- |
| `tbl_conversations (workspace_id, updated_at DESC)`, yalnızca `deleted_at IS NULL` olanlar | "Bu çalışma alanının sohbetlerini en yeniden eskiye göster" |
| `tbl_conversations (purge_after)`, yalnızca `purge_after IS NOT NULL` olanlar | "Kalıcı olarak silinme zamanı gelen sohbetler hangileri?" (temizlik görevi) |
| `tbl_conversations (trial_session_id)`, yalnızca `trial_session_id IS NOT NULL` olanlar | "Bu ziyaretçinin sohbeti hangisi?" ve üyelik sonrası bağlama |
| `tbl_messages (conversation_id, seq)` (UNIQUE kuralı bunu zaten sağlar) | "Bu sohbetin mesajlarını sırayla getir" |
| `tbl_messages (created_at)`, yalnızca `status IN ('pending', 'streaming')` olanlar | "Süresi geçtiği hâlde hâlâ yazılıyor görünen mesaj var mı?" (bekçi görev). Bu durumdaki mesaj az olduğu için index küçük kalır. |
| `tbl_message_reports (created_at, message_id)` | "Panelde en son gelen şikâyetler hangileri?" |
| `tbl_outbox (next_attempt_at)`, yalnızca `published_at IS NULL` olanlar | "Gönderilme sırası gelmiş olaylar hangileri?" |

## Temizlik

Temizlik görevi worker'ın içinde saatte bir çalışır ve satırları küçük gruplar halinde siler (karar 2026-12-14).

| Kayıt | Ne zaman silinir | Neden bu süre |
| --- | --- | --- |
| Silinmiş sohbet, mesajları, içerikleri, beğenileri ve istek anahtarları | `purge_after` geçince | Bkz. [Silme](#silme) ve [Hesap silme](#hesap-silme). |
| `tbl_idempotency_keys` | `created_at` + 24 saat | Aynı istek en fazla bu süre içinde tekrarlanabilir. |
| Gönderilmiş `tbl_outbox` | `published_at` + 7 gün | Gönderilen olay yalnızca sorun ararken işe yarar. İçinde kullanıcının kimliği olduğu için kısa tutuyorum. |
| `tbl_processed_events` | `processed_at` + 90 gün | Kaydı silinen olay yeniden gelirse ikinci kez işlenir. Ölü mektup kuyruğundan elle geri koyacağım olaylar da tanınsın diye uzun tuttum. Kayıtta kişisel veri yok. |
| `tbl_deleted_accounts` | `deleted_at` + 3 yıl | Silmenin yapıldığının kaydı (bkz. [saklama süreleri](../../docs/DATA_RETENTION.md)). |

Son üç süre bütün servislerde aynıdır ve `libs/platform`'daki `codit_platform.cleanup` ve `codit_platform.deleted_accounts` dosyalarında durur.

Gönderilmemiş olaya dokunulmaz. Cevabı hâlâ akan sohbet, zamanı gelse de cevap bitene kadar bekler. Beklemeseydi cevabın olayı hiç yayınlanmaz, `usage` ve `billing` onu öğrenemezdi.

## Akışlar

### Anonim sohbetin hesaba bağlanması

1. Üye olmayan ziyaretçinin sohbeti `trial_session_id` ile kaydedilir. `workspace_id` ve `created_by` boştur.
2. Ziyaretçi üye olunca `account` servisi `user.registered` olayını yayınlar (içinde yeni `workspace_id`, kullanıcı kimliği ve eski `trial_session_id`).
3. `chat` olayı dinler ve `tbl_processed_events` tablosuna bakar. Olay daha önce işlenmişse durur.
4. `trial_session_id` eşleşen ve henüz bağlanmamış (`workspace_id IS NULL`) sohbetlere `workspace_id` ve `created_by` yazılır. Olay `tbl_processed_events` tablosuna eklenir. İki işlem aynı transaction içindedir.

Olay birkaç milisaniye ile birkaç saniye arasında gecikebilir. Kullanıcı üye olur olmaz bekleyen mesajını gönderirse mesaj, sohbet bağlanmadan `chat`'e ulaşabilir ve `404` alır. Bunu önlemek için arayüz üyelik ya da giriş biter bitmez, mesajı göndermeden önce sohbeti senkron olarak **sahiplenir**:

5. Arayüz `chat`'in sahiplenme ucunu çağırır. İstek hem kullanıcı token'ını (`uid`, `wids`) hem misafir token'ını (`trial_session_id`) taşır. `chat` iki imzayı da doğrular, sonra `account`'a deneme oturumunun bu kullanıcıya bağlandığını sorar (`GET /internal/trial-sessions/{id}`, `user_id == uid`). Üçü birden tutmadan sahiplenme yapılmaz; böylece başkasının misafir token'ını ele geçiren biri o sohbeti kendi hesabına alamaz. Arayüz bu ucu yalnızca `POST /me` cevabında `claimed_trial_session_id` doluysa çağırır. Oturum bu kullanıcıya bağlı değilse `404`. `account` geçici olarak yoksa `503`; arayüz birkaç kez yeniden dener, olmazsa sohbeti sonra olay bağlar. Daha önce üye olmuş biri misafirken yazıp giriş yaptıysa olay yayınlanmaz (yeni kayıt yok); o durumda sohbeti yalnızca bu uç bağlar (bkz. account şeması, İlk giriş).
6. `chat` 4. adımdaki yazmayı yapar ve döner. Mesaj ondan sonra gönderilir.
7. Olay sonra gelirse 4. adım bir şey değiştirmez (yalnızca `workspace_id IS NULL` olan sohbetler güncellenir) ve olay işlenmiş olarak kaydedilir. Yeni üye sahiplenmeden önce sekmeyi kapatırsa sohbeti olay bağlar. Daha önce üye olmuş biri için olay olmadığından sohbet anonim kalır (bilinen sınır).

Uç: `POST /v1/workspaces/{workspace_id}/conversations/claim`, ayrıntısı `contracts/openapi/chat.yaml` dosyasında (karar 2026-12-09).

### Yarıda kalan cevap

Cevabı istekten bağımsız bir arka plan görevi (üretici) üretir (ADR 0011). `chat` kapanırken yetişmeyen cevabı ve beklenmeyen bir hata alan cevabı üretici kendisi kapatır: aşağıdaki 3. adımdaki gibi mesaj `failed` (`interrupted`) olur ve olay yayınlanır. İkisi de harcamayı önce `model`'e sorar (#405, #416). Bekçi görev yalnızca üreticinin bunu yapamadığı durumlar içindir.

`chat` cevap akarken çökerse (sunucu yeniden başladı, süreç öldü) mesaj `pending` ya da `streaming` durumunda kalır ve olay yayınlanmaz. Kredi rezervi açık, kullanım kaydı yok, kullanıcı dönen bir simge görür. Bunu bir bekçi görev kapatır:

1. `chat` içinde dakikada bir çalışır (outbox gönderici gibi ayrı bir süreç).
2. Süre sınırı + 2 dakika (bugün 7 dakika) önce oluşturulmuş ve hâlâ `pending` ya da `streaming` olan `assistant` mesajlarını bulur.
3. Her biri için tek bir transaction içinde: mesaj `failed` olur, `error_code = interrupted`, `completed_at` dolar; `message.failed` olayı `tbl_outbox`'a yazılır. Harcama, token sayıları ve kullanılan model `model`'in kaydından gelir. Kayıt okunamazsa token sayıları boş, `cost` 0 olur ve 0 gerçek sanılmasın diye `cost_notes` içinde `cost_unknown` yazar. Seçim alanları (`model_id`, `selection_mode`, `requested_model_id`, `task_type`, `classifier_version`) mesaj satırından okunur. O durumda `fallback_from_model_id` ve `system_prompt_version` da boştur.
4. Durum değişikliği koşulludur: yalnızca durum hâlâ `pending` ya da `streaming` ise yapılır. Aynı anda cevap gerçekten biterse ya da bekçinin iki kopyası çalışırsa, ilk davranan kazanır, diğeri hiçbir şey yapmaz. Böylece aynı mesaj için iki olay çıkmaz.

Görsel mesajı (`media_job_id` dolu) bu adımların dışındadır. Görselin son durumunu `media-jobs` belirler ve `chat` görsel için `message.*` olayı yayınlamaz. Bekçi dakikada bir, 3 dakikadan eski ve hâlâ `pending` olan görsel mesajı için işin durumunu `media-jobs`'tan okur ve olay işleyicisiyle aynı koşullu yazmayla mesaja geçirir. Biten işin dosyaları da `tbl_message_media_files`'a sırasıyla yazılır. İş hiç açılmadıysa mesaj `failed` (`not_started`) olur. İş sürüyorsa ya da `media-jobs`'a ulaşılamıyorsa bir sonraki tura bırakır. Olay bekçiden sonra gelirse eşleşme bulamaz ve bir şey değiştirmez (ADR 0011, "Görsel cevabı").

Sonuç: `billing` rezervi iptal eder (kredi kesilmez), `usage` başarısız kaydı yazar, arayüz "Cevap yarıda kaldı" ve "Yeniden dene" gösterir. 2 dakikalık pay, rezervin süresinden (süre sınırı + 10 dakika) kısa olduğu için rezerv kendi kendine dolmadan iptal edilir. Harcama öğrenilemediyse olay bekler, rezerv de süresi dolunca kendiliğinden düşer.

### Geç öğrenilen harcama

Cevap hatayla kapanırken `model` kapalıysa harcama öğrenilemez. Oysa tutar `model`'in kaydında 24 saat durur. Bu yüzden mesaj hemen `failed` olur ama `message.failed` olayı `tbl_outbox`'ta en fazla 1 saat bekletilir (#420). Ayrı bir tablo açmadım, bekleyen olay kutudaki satırın kendisidir.

1. Olay `next_attempt_at` 1 saat sonrası olacak şekilde yazılır. Relay o zamana kadar ona bakmaz.
2. Worker dakikada bir, gönderilmemiş, hiç denenmemiş ve zamanı gelmemiş `message.failed` olaylarının harcamasını `model`'e sorar.
3. Tutar öğrenilince olayın içindeki harcama alanları doldurulur ve `next_attempt_at` şimdiki zaman olur. Relay olayı hemen gönderir.
4. `model`'de kayıt yoksa sonradan da gelmez. Olay `cost_unknown` ile hemen bırakılır.
5. Kayıt hâlâ `running` ise cevabın süre sınırı (5 dakika) kadar beklenir. Sonra `model`'in çöktüğü anlaşılır ve son tahmin kullanılır. Bu tahmin `cost_unknown` notunu taşımaya devam eder.
6. 1 saatte öğrenilemeyen harcama "bilinmiyor" olarak gider.

Kurallar:

- Kutudaki bir olayın içeriği yalnızca burada ve yalnızca olay hiç gönderilmeye çalışılmadıysa değişir. Koşul yazarken yeniden denetlenir, bu yüzden relay ile ya da ikinci bir worker ile çakışmaz.
- Olayın kimliği ve `created_at` değeri değişmez. `usage` mesaj başına yine tek kayıt yazar ve harcamayı cevabın bittiği güne ekler.
- `tbl_messages` değişmez, kullanıcının gördüğü mesaj aynı kalır. O satırdaki token sayıları boş, `model_id` ilk tercih olarak kalır. Doğru değerler `usage`'dadır.
- Bekleyen harcama o süre boyunca panelde görünmez. Faz 5'te rezervin iptali de olayla geleceği için kullanıcının kredisi en fazla rezervin süresi (15 dakika) kadar ayrılmış kalır, kredi kesilmez.

### Silme

- Kullanıcı sohbeti silince `deleted_at` doldurulur, sohbet ekranda görünmez. `purge_after` da `deleted_at` + saklama süresi olur (30 gün, danışman teyidine kadar geçici, bkz. [saklama süreleri](../../docs/DATA_RETENTION.md)). Bu süre yanlışlıkla silinen sohbeti geri getirebilmek içindir.
- Bir temizlik görevi `purge_after` zamanı geçmiş sohbetleri, mesajlarını, içeriklerini, özetlerini, beğenilerini ve şikâyetlerini kalıcı olarak siler (KVKK).
- Üye sohbeti silinirken aynı transaction'da `conversation.purged` olayı yazılır. `media-jobs` olay gelince sohbetin görsellerini siler. Misafir sohbeti için olay yazılmaz, çünkü misafir görsel oluşturamaz.
- Metin cevabı açık olan sohbet cevap bitene kadar silinmez, çünkü cevabın olayını `chat` yayınlıyor. Görsel mesajı beklenmez. Görselin olayını `media-jobs` yayınlıyor ve sohbet silindikten sonra biten görselin dosyasını kendisi siliyor (`tbl_deleted_conversations`). Beklenseydi `media.*` olayı hiç gelmeyen bir görsel sohbetin silinmesini sonsuza kadar bekletirdi (#357, karar 2026-12-21).
- Yumuşak silme ve hesap silme bekleyen görseli durdurmaz. Görsel durdurulamıyor, biter ve ücretlendirilir.

### Hesap silme

Hesap silmede geri alma yoktur, bu yüzden veri beklemeden gider (karar 2026-12-10). `user.deleted` olayı gelince tek bir transaction içinde:

1. Olaydaki `workspace_ids` alanlarına ait bütün sohbetlerde `purge_after` şimdiki zaman + 10 dakika olur. Silinmemiş olanlarda `deleted_at` de doldurulur ve sohbetler ekrandan hemen kalkar. Kullanıcının daha önce sildiği sohbetler de 30 günü beklemez. 10 dakikadan önce silinecek bir sohbet varsa onun zamanı uzatılmaz.
2. Bu sohbetlerde akan bir metin cevabı varsa `cancel_requested_at` doldurulur. Cevabı üreten süreç işareti görür ve cevabı durdurur. Görsel durdurulamadığı için işaretlenmez.
3. Silinen çalışma alanı `tbl_deleted_accounts`'a, olay `tbl_processed_events`'e yazılır.

10 dakikalık bekleme, akan cevabın bitip son halini yazabilmesi içindir. Bu süre cevap süre sınırından ve bekçi görevin payından (bugün 7 dakika) uzundur. Görsel beklenmez, geç biten görseli `media-jobs` `tbl_deleted_accounts` listesinden bulup siler. Bekleme bitince temizlik görevi sohbetleri, mesajları, içerikleri, beğenileri ve tekrar istek anahtarlarını (`tbl_idempotency_keys`) kalıcı olarak siler.

Durdurulan cevaplar normal yoldan biter ve `message.completed` (`finish_reason = cancelled`) yayınlanır. Bu olaylar `usage`'a `user.deleted`'den sonra ulaşabilir. `usage` onları temizlik görevinde isimsiz yapar.

Hesap silindikten sonra elde kalan token'la yeni bir sohbet açılabilir. Temizlik görevi her turunda `tbl_deleted_accounts`'taki alanlara bakar ve böyle bir sohbet bulursa aynı kuralı ona da uygular. Tablo ve nedeni [saklama süreleri](../../docs/DATA_RETENTION.md#silmeden-sonra-gelen-veri) belgesinde. Görev saatte bir çalışır. Geç açılan sohbeti ilk turunda gizler, bir sonraki turunda kalıcı siler.

Hiç üye olmamış ziyaretçilerin anonim sohbetleri açıldıktan 7 gün sonra kalıcı olarak silinir (ADR 0014). Temizlik görevi bunları `workspace_id IS NULL` ile seçer: hesaba bağlanmış sohbette `trial_session_id` dolu kaldığı için o sütuna bakmak, bağlanmış sohbeti de silerdi.

## Verilen kararlar

- Mesaj içeriği baştan bir parça listesidir (Claude, GPT ve Gemini API'lerindeki biçim). İlk sürümde yalnızca `text` parçası kabul edilir; başka tür gelirse `422` döner: üst kod `validation_failed`, ilgili parça `errors[]` içinde `code: unsupported_content_type` ile gösterilir. Görsel girişi (Faz 8) yeni bir parça türü olarak eklenir; API ve kayıtlı mesajlar değişmez (karar 2026-12-09).
- Metin olduğu gibi saklanır. Arayüz model cevabını Markdown olarak (güvenli biçimde, XSS'e karşı temizlenmiş) gösterir; kullanıcının mesajı düz metin gösterilir.
- Bir kullanıcı mesajı en fazla 100.000 karakterdir: bütün metin parçalarının toplamı (öneri, değiştirilebilir). Bir mesajda en fazla 20 parça olur (öneri). Boş ya da yalnızca boşluktan oluşan metin reddedilir (`422`, `code: empty`). Aşan sınırlar da `422` ile döner (`code: too_long`, `too_many_parts`). Asıl sınır modelin bağlam penceresidir: `model` sohbet geçmişini bu pencereye göre kırpar. `context_too_long` yalnızca son soru tek başına da sığmadığında döner.
- Üretilen görselin dosya kimlikleri `media.completed` olayından gelir ve `tbl_message_media_files`'a yazılır. Hangi dosyanın hangi mesaja ait olduğunu `chat` tutar, dosyanın kendisi `media-jobs`'ta durur (ADR 0015). Kimlikleri önce şifreli parça listesine yazmayı düşünmüştüm, 21 Aralık'ta ayrı tabloya aldım. Mesaj uçları dosyaları `files` alanında sırasıyla döner (#357).

- İçerik şifrelidir, sayılar ve durumlar şifresizdir. Mesaj metni, sohbet başlığı, şikâyetin notu ve isteğin hash'i şifreli tutulur.
- Şifrelemede zarf şifreleme kullanılır. Veri anahtarları `tbl_data_keys`'te ana anahtarla şifrelenmiş durur, ana anahtar veritabanının dışında durur. Anahtarların nerede durduğu ve nasıl değiştirildiği ADR 0009'da (karar 2026-12-10, #34).
- Arama servis içinde çözülerek yapılır (yalnızca o çalışma alanının verisi). Başlıklarda (#240) ve mesajların içinde (#812) ayrı uçlar arar. Ölçtüğümde ayrı bir arama indeksine gerek kalmadı. Aramalar sık sık yarım kalırsa indeksi bir ADR ile değerlendireceğim, çünkü o da mesajın kendisi kadar korunmalı.
- Başka servislerin kimlikleri (`workspace_id`, `created_by`, `model_id`, `reservation_id`, `media_job_id`) sütun olarak tutulur ama FK değildir. Her servisin veritabanı ayrıdır.
- Silme önce yumuşak silmedir (`deleted_at`), sonra kalıcı silme gelir.
- Çökmede yarım kalan cevabın metni saklanmaz; mesaj bekçi görevle `failed` (`interrupted`) olur, maliyet 0 ve tahmini olarak kaydedilir (karar 2026-12-09).
- Boş sohbet açılmaz: sohbet ilk mesajla birlikte oluşur (karar 2026-12-09, #12).
- Akış sırasında kullanıcının bağlantısı koparsa cevap arkada üretilmeye devam eder, bitince kaydedilir ve tam olarak ücretlendirilir. Arayüz mesajı kimliğiyle tekrar okur. Yalnızca kullanıcının "Durdur" demesi ya da sohbeti silmesi cevabı durdurur (karar 2026-12-09, #12).
- Bir sohbette aynı anda tek cevap akar; akan cevap varken yeni mesaj `409 answer_in_progress` alır (öneri).
- Yalnızca sohbetin son sırasındaki cevap yeniden üretilebilir (karar 2026-12-13, #164).
- Misafirin uçları ayrı bir yoldadır (`/v1/trial/...`); misafir mesaj gönderebilir, kendi sohbetini okuyabilir, cevabı durdurabilir ve hata veren cevabı yeniden deneyebilir (karar 2026-12-09, #12; 2026-12-15, ADR 0014).
