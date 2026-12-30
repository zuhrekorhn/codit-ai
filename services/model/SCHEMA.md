# model servisi — veritabanı şeması

Durum: kullanılıyor. Veritabanı: PostgreSQL, yalnızca `model` servisine ait (`model`).

Bu belge `model` servisinin tablolarını anlatır: model kataloğu, fiyat geçmişi, yönlendirme (router) kuralları ve eval sonuçları. Başka hiçbir servis bu tablolara erişmez. Diğer servisler model bilgisini HTTP ile ya da `model.*` olaylarıyla alır.

## Temel fikir

- **Katalog bir menüdür.** Her model `test` durumunda başlar, admin onu `active` yapınca kullanıcılara açılır (Türkçe eval sonucu yol gösterir ama şart değildir). Model silinmez, `inactive` yapılır.
- **Fiyat değişmez, yeni fiyat eklenir.** Her fiyat satırının bir geçerlilik başlangıcı vardır. Bir mesaja, gönderildiği anda ya da ondan önce başlamış en son fiyat satırı uygulanır.
- **Router bir kural tablosuna bakar.** Görev türüne göre birinci tercih modeli seçer. O model hata verirse yedeğe geçer. Kural tablosu kod değişmeden admin panelden değiştirilebilir.

Örnek: Örnek modelin fiyatı 1 Kasım'dan itibaren giriş 3 $ / çıkış 15 $ (1 milyon token başına), 15 Aralık'tan itibaren 2 $ / 10 $. Ayşe'nin 10 Aralık'taki mesajı eski fiyatla, Mehmet'in 20 Aralık'taki mesajı yeni fiyatla hesaplanır.

## Genel çizim

```mermaid
erDiagram
    tbl_models ||--o{ tbl_model_prices : "fiyat geçmişi"
    tbl_models ||--o{ tbl_model_price_changes : "listedeki değişiklikler"
    tbl_model_prices |o--o{ tbl_model_price_changes : "eski ve yeni fiyat"
    tbl_models ||--o{ tbl_model_image_options : "boyut tablosu"
    tbl_models ||--o{ tbl_provider_key_closed_models : "anahtarda kapalı"
    tbl_provider_keys ||--o{ tbl_provider_key_closed_models : "kapattığı modeller"
    tbl_models ||--o{ tbl_routing_rules : "birinci tercih"
    tbl_models |o--o{ tbl_routing_rules : "yedek"
    tbl_models ||--o{ tbl_eval_runs : "test edilir"
    tbl_model_prices ||--o{ tbl_eval_runs : "sınavın fiyatı"
    tbl_models ||--o{ tbl_thinking_daily : "düşünme toplamı"
    tbl_eval_runs ||--o{ tbl_eval_answers : "soru soru sonuç"
    tbl_eval_runs ||--o{ tbl_eval_readings : "iki sınavın okuması"
    tbl_eval_readings ||--o{ tbl_eval_reading_choices : "okuma kararları"
    tbl_eval_readings ||--o{ tbl_eval_verdicts : "elle puan"
    tbl_eval_answers ||--o| tbl_eval_verdicts : "elle puan"
    tbl_system_prompts ||--o{ tbl_system_prompt_publications : "yayın geçmişi"

    tbl_models {
        uuid id PK
        text code
        text display_name
        text provider
        text gateway
        text gateway_model_name
        text kind
        text_array capabilities
        int context_window "NULL: metin modeli değil"
        int max_output_tokens "NULL: metin modeli değil"
        text reasoning_effort "NULL: belirtilmedi"
        text status
        timestamptz created_at
        timestamptz updated_at
        timestamptz activated_at "NULL: hiç aktif olmadı"
        timestamptz deactivated_at "NULL: pasif değil"
    }
    tbl_model_image_options {
        uuid model_id PK,FK
        text aspect PK
        text quality PK
        text kind FK "hep image"
        integer width
        integer height
        integer expected_output_tokens "NULL: birim fiyatı"
        boolean measured
        timestamptz updated_at
        uuid updated_by
    }
    tbl_model_prices {
        uuid id PK
        uuid model_id FK
        bigint input_per_mtok "NULL: token fiyatı değil"
        bigint output_per_mtok "NULL: token fiyatı değil"
        bigint cache_read_per_mtok "NULL: önbellek fiyatı yok"
        bigint cache_write_per_mtok "NULL: önbellek fiyatı yok"
        int long_above_tokens "NULL: uzun girişte zam yok"
        bigint long_input_per_mtok "NULL: uzun girişte zam yok"
        bigint long_output_per_mtok "NULL: uzun girişte zam yok"
        bigint long_cache_read_per_mtok "NULL: zamlı önbellek fiyatı yok"
        bigint long_cache_write_per_mtok "NULL: zamlı önbellek fiyatı yok"
        bigint web_search_per_call "NULL: arama fiyatı yok"
        text unit "NULL: token fiyatı"
        bigint unit_price "NULL: token fiyatı"
        timestamptz valid_from
        uuid created_by
        timestamptz created_at
        timestamptz listed_at "NULL: listeyle hiç aynı görülmedi"
    }
    tbl_model_price_changes {
        uuid id PK
        uuid model_id FK
        text status
        uuid old_price_id FK "NULL: fiyat silindi"
        uuid new_price_id FK "NULL: kaydedilmedi"
        jsonb old_amounts
        jsonb new_amounts
        jsonb second_amounts "NULL: ikinci kaynakta yok"
        boolean is_confirmed
        int version
        timestamptz first_seen_at
        timestamptz decided_at "NULL: açık"
        uuid decided_by "NULL: sistem"
        timestamptz seen_at "NULL: görülmedi"
        uuid seen_by "NULL: görülmedi"
    }
    tbl_model_price_checks {
        int id PK "hep 1"
        timestamptz checked_at
        uuid_array unlisted_model_ids
    }
    tbl_routing_rules {
        uuid id PK
        text task_type
        uuid primary_model_id FK
        uuid fallback_model_id FK "NULL: yedek yok"
        uuid updated_by
        timestamptz updated_at
    }
    tbl_system_prompts {
        int version PK
        text text
        text note
        text eval_note "NULL: soru seti çalışmadı"
        uuid created_by "NULL: ilk sürüm"
        timestamptz created_at
    }

    tbl_system_prompt_publications {
        bigint id PK
        int version FK
        uuid published_by "NULL: ilk sürüm"
        timestamptz published_at
    }

    tbl_eval_runs {
        uuid id PK
        text eval_set
        text set_digest
        integer question_count
        uuid model_id FK
        text gateway_model_name
        uuid price_id FK
        text reasoning_effort "NULL: ayar gönderilmedi"
        integer system_prompt_version FK
        bigint max_cost
        text status
        uuid idempotency_key
        text request_hash
        uuid created_by
        timestamptz created_at
        timestamptz started_at "NULL: başlamadı"
        timestamptz finished_at "NULL: bitmedi"
    }

    tbl_eval_answers {
        uuid run_id PK
        text question_id PK
        text status
        integer attempts
        text answer "NULL: cevap yok"
        text outcome "NULL: puanlanmadı"
        text error_code "NULL: hata yok"
        integer first_text_ms
        integer total_ms
        integer input_tokens
        integer output_tokens
        integer reasoning_tokens
        bigint cost
        timestamptz asked_at
        timestamptz finished_at "NULL: soruluyor"
    }
    tbl_thinking_daily {
        uuid model_id PK,FK
        text reasoning_effort PK
        date day PK
        integer answer_count
        bigint thinking_tokens
    }
    tbl_eval_readings {
        uuid id PK
        uuid baseline_run_id FK "bugünkü seçenek"
        uuid challenger_run_id FK "aday"
        uuid created_by
        timestamptz created_at
        timestamptz finished_at "NULL: sürüyor"
    }
    tbl_eval_reading_choices {
        uuid reading_id PK,FK
        text question_id PK
        text choice
        uuid decided_by
        timestamptz decided_at
    }
    tbl_eval_verdicts {
        uuid run_id PK,FK
        text question_id PK,FK
        uuid reading_id FK
        text verdict
        uuid decided_by
        timestamptz decided_at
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

### `tbl_models` — model kataloğu

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. Diğer servisler modeli bu kimlikle anar (`model_id`). |
| `code` | text | hayır | Sabit ad, ör. `claude-sonnet`. Değişmez. |
| `display_name` | text | hayır | Ekranda görünen ad. |
| `provider` | text | hayır | Sağlayıcı: `anthropic`, `openai`, `google`, `deepseek`, `fal`, `fake`. `fake` sahte modellerdir, tutarları gerçek para değildir. |
| `gateway` | text | hayır | İsteğin hangi geçitten gideceği: `litellm` (metin modelleri; LiteLLM üzerinden çalışan görsel modelleri de) ya da `fal` (görsel, video). Metin isteklerini `model`, görsel ve video isteklerini `media-jobs` gönderir. |
| `gateway_model_name` | text | hayır | Geçitteki adı. LiteLLM'deki model adı ya da fal.ai uç noktası. |
| `kind` | text | hayır | Tür: `text`, `image`, `video`. |
| `capabilities` | text[] | hayır | Yetenekler listesi, ör. `{vision, tools, long_context}`. Boş liste olabilir. `web_search` modelin internette aramasını açar (ADR 0017). `vision` mesaja eklenen görselleri okumasını açar (ADR 0021). |
| `context_window` | integer | evet | Modelin bir seferde alabileceği en fazla token. Yalnızca metin modellerinde doludur. |
| `max_output_tokens` | integer | evet | Modelin tek bir cevapta üretebileceği en fazla token. Tahmini maliyet bu değerle hesaplanır ve LiteLLM'e `max_tokens` olarak gönderilir. Yalnızca metin modellerinde doludur. |
| `reasoning_effort` | text | evet | Modelin cevaptan önce ne kadar düşüneceği: `none` (düşünmez), `low`, `medium`. Boşsa ayar belirtilmemiştir ve sağlayıcının varsayılanı geçerlidir. Doluysa modele giden isteğe eklenir, boşsa hiç gönderilmez. Ayar yalnızca burada durur, LiteLLM'in dosyasına yazılmaz. |
| `status` | text | hayır | `test`, `active`, `inactive`. |
| `created_at` | timestamptz | hayır | Kataloğa eklendiği zaman. |
| `updated_at` | timestamptz | hayır | Son değişiklik zamanı. |
| `activated_at` | timestamptz | evet | İlk kez aktif yapıldığı zaman. |
| `deactivated_at` | timestamptz | evet | Pasifleştirildiği zaman. |
| `closed_with_provider` | boolean | hayır | Sağlayıcısının bütün modelleriyle birlikte kapatıldıysa doğru. Sağlayıcı yeniden açılınca yalnızca bu modeller açılır. |

Kurallar:

- `code` benzersizdir (UNIQUE). `(gateway, gateway_model_name)` benzersizdir (UNIQUE).
- `provider`, `gateway`, `kind`, `status` yalnızca yukarıdaki değerlerden biri olabilir (CHECK).
- `status = inactive` ise `deactivated_at` dolu olmalıdır (CHECK).
- `closed_with_provider` yalnızca pasif modelde doğru olabilir (CHECK).
- Metin modelinde `context_window` ve `max_output_tokens` doludur, ikisi de pozitiftir ve `max_output_tokens` daha küçüktür. Diğer türlerde ikisi de boştur (CHECK).
- `reasoning_effort` boş değilse yukarıdaki üç değerden biridir. Görsel ve video modelinde her zaman boştur (CHECK).
- Model silinmez.

Sağlayıcı API key'i bu tabloda **yoktur**. Key'ler yalnızca LiteLLM'de ve fal.ai bağlantı ayarında durur.

### `tbl_model_prices` — fiyat geçmişi

Fiyat değişince eski satır değiştirilmez, yeni bir satır eklenir. Tutarlar USD mikro-cent'tir (1 cent = 1.000.000 mikro-cent). Örnek: 1 milyon token için 3 $ = 300 cent = `300000000`.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `model_id` | uuid | hayır | Fiyatın ait olduğu model. FK → `tbl_models.id`. |
| `input_per_mtok` | bigint | evet | 1 milyon giriş token'ının fiyatı. Metin modellerinde doludur. |
| `output_per_mtok` | bigint | evet | 1 milyon çıkış token'ının fiyatı. Metin modellerinde doludur. |
| `cache_read_per_mtok` | bigint | evet | Önbellekten okunan 1 milyon giriş token'ının fiyatı (ör. Anthropic'te giriş fiyatının 0,1 katı). Sağlayıcı önbellek fiyatı vermiyorsa boş. |
| `cache_write_per_mtok` | bigint | evet | Önbelleğe yazılan 1 milyon giriş token'ının fiyatı (ör. Anthropic'te giriş fiyatının 1,25 katı). Sağlayıcı ayrı ücret almıyorsa boş. |
| `long_above_tokens` | int | evet | Uzun giriş sınırı. Giriş bu sayıyı geçince isteğin tamamı zamlı fiyattan hesaplanır (ör. OpenAI'da 272.000). Modelin böyle bir zammı yoksa bu alan ve aşağıdaki dört fiyat boştur. |
| `long_input_per_mtok` | bigint | evet | Uzun girişte 1 milyon giriş token'ının fiyatı. |
| `long_output_per_mtok` | bigint | evet | Uzun girişte 1 milyon çıkış token'ının fiyatı. |
| `long_cache_read_per_mtok` | bigint | evet | Uzun girişte önbellekten okunan 1 milyon token'ın fiyatı. |
| `long_cache_write_per_mtok` | bigint | evet | Uzun girişte önbelleğe yazılan 1 milyon token'ın fiyatı. |
| `web_search_per_call` | bigint | evet | Bir web aramasının fiyatı. Aramanın getirdiği metin ayrıca giriş token'ı olarak hesaplanır. Uzun girişte zamlanmaz. |
| `unit` | text | evet | Token dışı fiyatların birimi: `image` (görsel başına), `video_second` (video saniyesi başına). |
| `unit_price` | bigint | evet | Bir birimin fiyatı. |
| `valid_from` | timestamptz | hayır | Bu fiyatın geçerli olmaya başladığı an. İleri bir tarih olabilir (planlanmış zam ya da indirim). |
| `created_by` | uuid | hayır | Fiyatı giren admin. Sistemin yazdığı fiyatta sıfırlardan oluşan kimlik (`00000000-…`) durur. |
| `created_at` | timestamptz | hayır | Satırın yazıldığı zaman. |
| `listed_at` | timestamptz | evet | Fiyatın sağlayıcı listesiyle aynı olduğu ilk an. Boşsa admin listeden farklı bir fiyat girmiştir ve sistem ona dokunmaz (ADR 0019). |

Kurallar:

- Ya token fiyatları (`input_per_mtok` ve `output_per_mtok`) ya da birim fiyatı (`unit` ve `unit_price`) dolu olmalıdır, ikisi birden değil (CHECK).
- Önbellek fiyatları yalnızca token fiyatlarıyla birlikte dolu olabilir (CHECK).
- Fiyatın türünü modelin türü ve geçidi belirler (uygulama kuralı, `domain/managed_model.py`). Metin modeli ve LiteLLM'deki görsel modeli token fiyatı, fal'daki görsel modeli `image`, fal'daki video modeli `video_second` birim fiyatı alır. Görselin token fiyatında yalnızca giriş ve çıkış fiyatı olur, önbellek ve uzun giriş fiyatları boştur. Geçit değişmediği için bir modelin fiyat geçmişinde iki tür karışmaz. Uymayan fiyat `422 kind_mismatch` alır.
- `web_search` yeteneği yalnızca OpenAI'ın metin modelinde ve şu anki fiyatında `web_search_per_call` dolu olan modelde açılabilir. Yetenek açıkken arama fiyatı boş bir fiyat eklenemez. Yetenek açılmadan önce planlanmış bir fiyatta arama fiyatı boşsa, o fiyat başlayınca model arama yapmaz. Ücreti bilinmeyen bir arama böylece hiç yapılmaz (uygulama kuralı).
- Arama fiyatı yalnızca token fiyatıyla birlikte dolu olabilir (CHECK).
- Maliyet hesabı: önbellekten okunan ve önbelleğe yazılan token'lar kendi fiyatıyla, giriş token'larının kalanı `input_per_mtok` ile hesaplanır. Önbellek fiyatı boşsa o token'lar `input_per_mtok` ile hesaplanır.
- Uzun giriş sınırı, zamlı giriş fiyatı ve zamlı çıkış fiyatı ya birlikte dolu ya birlikte boştur. Zamlı önbellek fiyatları ancak onlarla birlikte dolu olabilir. Birim fiyatında hepsi boştur (CHECK).
- Uzun girişte zam kuralı: giriş token'ları (önbellek dahil) `long_above_tokens`'tan fazlaysa yukarıdaki hesap zamlı fiyatlarla yapılır. Zam yalnızca aşan kısma değil, isteğin tamamına uygulanır. Giriş tam sınırdaysa normal fiyat geçerlidir. Tahmin ve gerçek maliyet aynı kuralı kullanır. Olaya isteğe uygulanan fiyat yazılır, bu yüzden `usage`'ın zammı bilmesi gerekmez.
- Cevap yarıda kesilirse (kullanıcı durdurdu, bağlantı koptu) token sayıları gelmez. O zaman bu servis sayıları kendisi çıkarır: giriş, modele giden metinden; çıkış, o ana kadar akan metinden. Her 4 bayt 1 token sayılır ve kusur atılır. Sayım kullanıcının aleyhine olmaz: emin olunmayan yerde az sayılır. Maliyet bu sayılarla hesaplanır ve `usage_estimated = true` olarak `chat`'e döner (karar 2026-12-09).
- Tamamlanan cevapta LiteLLM'in bildirdiği sayılar kullanılır. Sağlayıcı sayı göndermediyse LiteLLM kendisi sayıyor ve bunu belirtmiyor. Bunu, sayının giriş ve düşünme ayrıntısının gelmemesinden anlıyorum (#411). O cevapta LiteLLM'in sayısını kullanıyorum ama `usage_estimated` `true` oluyor.
- Fiyatlar 0 ya da pozitiftir (CHECK).
- `(model_id, valid_from)` benzersizdir (UNIQUE). Aynı anda başlayan iki fiyat olamaz.
- Satırlar değiştirilmez, yalnızca `listed_at` sonradan dolar. Başlamış fiyat silinmez; henüz başlamamış (ileri tarihli) fiyat, hiçbir mesajda kullanılmadığı için silinebilir (karar 2026-12-09).

Bir mesajın fiyatı: o modelin `valid_from <= mesaj zamanı` olan satırları içinden `valid_from` değeri en büyük olan.

### `tbl_model_price_changes` — listedeki fiyat değişiklikleri

Sağlayıcının fiyat listesinde görülen her değişiklik burada bir satırdır. Dashboard'daki sarı kutu bu tablodan okunur. Kuralları ADR 0019'dadır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar (UUIDv7). |
| `model_id` | uuid | hayır | Fiyatı değişen model. FK → `tbl_models.id`. |
| `status` | text | hayır | `waiting`: ikinci kaynak bekleniyor. `asking`: admin'e soruluyor. `applied`: kaydedildi. `rejected`: admin reddetti. `withdrawn`: liste eski fiyata döndü. |
| `old_price_id`, `new_price_id` | uuid | evet | Eski ve kaydedilen yeni fiyat. FK → `tbl_model_prices.id`, fiyat silinirse boşalır. |
| `old_amounts`, `new_amounts` | jsonb | hayır | İki fiyatın o anki tutarları, `tbl_model_prices` sütunlarının adlarıyla. |
| `second_amounts` | jsonb | evet | İkinci kaynağın yazdığı tutarlar. Bakılmadıysa ya da model orada yoksa boş. |
| `is_confirmed` | boolean | hayır | Yeni fiyatı ikinci kaynak ya da admin doğruladı. |
| `version` | int | hayır | Tutar ya da durum değişince artar. Admin'in kararı, ekranda gördüğü sürüm değiştiyse kabul edilmez. |
| `first_seen_at` | timestamptz | hayır | Farkın ilk görüldüğü an. 24 saatlik bekleme buradan sayılır. |
| `decided_at`, `decided_by` | timestamptz, uuid | evet | Kararın zamanı ve kararı veren admin. Sistem karar verdiyse `decided_by` boş kalır. |
| `seen_at`, `seen_by` | timestamptz, uuid | evet | Admin'in "Gördüm" dediği an ve kimliği. "Gördüm" fiyatı onaylamaz. |

Kurallar:

- Bir modelin aynı anda en çok bir açık (`waiting` ya da `asking`) değişikliği olur (kısmi UNIQUE).
- Açık değişiklikte `decided_at` boştur, kapanınca dolar (CHECK). Reddeden hep bir admin'dir (CHECK).
- Tutar ya da durum değişince `seen_at` ve `seen_by` boşalır, admin yeni hali de görür (uygulama kuralı).
- Satırlar silinmez. İçlerinde kullanıcı verisi yoktur, yalnızca admin kimliği vardır.

### `tbl_model_price_checks` — son fiyat kontrolü

Tek satırı vardır (`id = 1`, CHECK). `checked_at` fiyatların güncel listeyle en son karşılaştırıldığı andır. `unlisted_model_ids` o sırada fiyatı listede bulunamayan modellerin kimlikleridir. Karşılaştırma bir gün boyunca yapılamazsa ya da bir modelin fiyatı bulunamazsa Dashboard bunu söyler.

### `tbl_model_image_options` — görsel modelinin boyut tablosu

OpenAI görseli token başına ücretlendiriyor ve görselin token'ı boyutla kaliteye bağlı (#350). Büyük görsel daha pahalı olmak zorunda değil: ölçümde yatay görsel kareden ucuz çıktı. Bu yüzden tutarı piksel sayısından değil bu tablodan hesaplıyorum. Her oran ve kalite için bir satır vardır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `model_id` | uuid | hayır | Görsel modeli. |
| `aspect` | text | hayır | `square`, `landscape`, `portrait`, `wide`, `tall`. Son ikisi isteğe bağlıdır. |
| `quality` | text | hayır | `low`, `medium`. |
| `kind` | text | hayır | Hep `image`. Yalnızca FK için var. |
| `width`, `height` | integer | hayır | Sağlayıcıya gönderilen boyut, ör. 1024x1024. |
| `expected_output_tokens` | integer | evet | Görselin token sayısı. Görsel başına fiyatlı (fal) modelde boş. |
| `measured` | boolean | hayır | Değer gerçek modelle ölçüldü. Ölçülmemiş değer tahmindir. |
| `updated_at`, `updated_by` | timestamptz, uuid | hayır | Son değiştiren admin. |

Kurallar:

- `(model_id, aspect, quality)` birincil anahtardır.
- `(model_id, kind)` çifti `tbl_models`'teki `(id, kind)` çiftini gösterir (FK) ve `kind = 'image'` (CHECK). Metin ya da video modeline satır yazılamaz. Bunun için `tbl_models`'te `(id, kind)` benzersizdir.
- Oran ve kalite yalnızca yukarıdaki değerlerden biri olabilir. Kare satırda genişlik yüksekliğe eşittir, yatayda genişlik, dikeyde yükseklik büyüktür. Genişte genişlik, uzunda yükseklik en az iki kattır (CHECK).
- `expected_output_tokens` boşsa satır ölçülmüş sayılamaz (CHECK).
- Var olan görsel modellerinin satırı yok. Tablosu dolmayan model açılamaz ve tahmin alamaz.
- Tablo `PUT /v1/admin/models/{id}/image-options` ile baştan yazılır, kare, yatay ve dikeyin altı satırı hep gönderilir. Geniş ve uzun satırlar eksik olabilir. Şu kuralları veritabanı değil uygulama denetler, çünkü modelin geçidine ve durumuna bağlılar:
  - LiteLLM'deki (token fiyatlı) modelde her satırın token sayısı vardır.
  - Açık (`active`) modelde her satır ölçülmüştür. Ölçülmemiş tahmin yalnızca `test` ya da `inactive` modele yazılır.
  - fal'daki (görsel başına fiyatlı) modelde token sayısı boştur ve satır ölçülmüş sayılmaz.
- Tabloyu yazan uç da modeli açan uç da önce modelin satırını `SELECT ... FOR UPDATE` ile kilitler. Böylece model açılırken tabloya ölçülmemiş satır giremez.

### `tbl_routing_rules` — yönlendirme kuralları

Kullanıcı model seçmediğinde (`auto`) router bu tabloya bakar. Kullanıcı modeli elle seçtiyse bu tablo kullanılmaz, yalnızca modelin `active` olup olmadığına bakılır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `task_type` | text | hayır | Görev türü, ör. `simple_chat`, `coding`, `image`. |
| `primary_model_id` | uuid | hayır | Birinci tercih. FK → `tbl_models.id`. |
| `fallback_model_id` | uuid | evet | Birinci tercih hata verirse kullanılacak model. FK → `tbl_models.id`. |
| `updated_by` | uuid | hayır | Kuralı son değiştiren admin. |
| `updated_at` | timestamptz | hayır | Son değişiklik zamanı. |

Kurallar:

- `task_type` benzersizdir (UNIQUE). Her görev türünün tek kuralı vardır.
- `primary_model_id` ile `fallback_model_id` aynı olamaz (CHECK).
- Görev türlerinin listesi `domain/task_type.py` dosyasındadır: `coding`, `translation`, `summarization`, `writing`, `math`, `reasoning`, `knowledge`, `simple_chat`. Kurulumda hiçbirinin kuralı yoktur, hepsine `default` cevap verir. Listede olmayan bir ada kural yazılabilir ama seçimde ona bakılmaz.
- Kuralda yalnızca `active` modeller kullanılabilir. Bu kural başka bir tabloya baktığı için CHECK ile yazılamaz, uygulama kontrol eder.
- `router` kuralındaki model, mesajın görsel isteyip istemediğine bakar (ADR 0018). Metin modelidir ve yedeği olmaz, çünkü cevap vermezse mesaj zaten normal cevaplanır. Kural yoksa bakılmaz.
- `conversation_summary` kuralındaki model, uzun sohbetin eski bölümünü özetler (ADR 0020). Metin modelidir ve yedeği olmaz, çünkü özet çıkmazsa sohbet özetsiz sürer. Sohbetin modeli başka bir firmanınsa özeti o model kendisi çıkarır. Kural yoksa özet çıkmaz.
- `image` kuralına yalnızca görsel modeli yazılır ve yedeği olmaz. Diğer bütün kurallara yalnızca metin modeli yazılır, çünkü sohbet mesajları onlara düşer. Bunu da uygulama kontrol eder (`managed_rule.check_models`).

### `tbl_system_prompts` — sistem promptunun sürümleri

Her cevabın başına eklenen, modele nasıl davranacağını söyleyen metin. Yönetici panelden yeni sürüm kaydeder, kaydetmek onu yayına almaz (#344).

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `version` | integer | hayır | Birincil anahtar. 1'den başlar, her sürümde bir artar. Dışarıya tek bir yerde `v1`, `v2` biçimine çevrilir. Kullanım kaydındaki `system_prompt_version` bu biçimdedir. |
| `text` | text | hayır | Metin. Satır sonları `\n`'dir. |
| `search_text` | text | evet | Arama bölümü (ADR 0017). Model internette arayabildiğinde `text`'in sonuna eklenir. İçindeki `{tarih}` yerine o günün tarihi yazılır. Boşsa bu sürüm yayındayken arama yapılmaz. |
| `image_text` | text | evet | Görsel bölümü (ADR 0018). Cevap yazan modele gitmez, kullanıcının yazıyla görsel isteyip istemediğine karar veren modelin talimatıdır. Boşsa bu sürüm yayındayken görsel yalnızca "+" menüsünden istenir. |
| `note` | text | hayır | Metnin neden değiştiği. |
| `eval_note` | text | evet | Soru setinin sonucu. Sürüm yayına girene kadar yazılıp değiştirilebilir, sonra değişmez. |
| `created_by` | uuid | evet | Kaydeden yönetici. İlk sürümü migration eklediği için boştur. |
| `created_at` | timestamptz | hayır | Kayıt zamanı. |

Kurallar:

- `text`, `search_text`, `image_text` ve `note` değişmez, satır silinmez. Eski metne dönmek yeni bir yayın satırıdır, metin kopyalanmaz.
- Metin tahminin ayırdığı 500 token payına sığar. Bunu uygulama, tahminin kullandığı `estimate_message_tokens` fonksiyonuyla denetler. Bu yüzden yayındaki metin ne olursa olsun tahmin onu kapsar. Tahminden sonra yeni bir sürüm yayına girse de rezerv yeter.
- Arama bölümünün 500 token'lık ayrı bir payı var. `{tarih}` sayılırken yerine yazılışı en uzun tarih konur, böylece gerçek tarih payı aşmaz.
- Görsel bölümünün payı 1.000 token'dır. Kararın ücretini platform ödediği için rezerve girmez.
- Arama açıkken cevabın kullanım kaydındaki sürüm adı `v3+search` biçimindedir.
- Numarada boşluk kalmaz. Kaydetme ve yayına alma aynı advisory lock'u alır, numara `max(version) + 1` olur.

### `tbl_system_prompt_publications` — yayın geçmişi

Sürümün her yayına alınışı bir satırdır. Yayındaki sürüm `id`'si en büyük satırdır. Zamana göre bakılmaz, çünkü `now()` transaction'ın başlangıç zamanıdır ve aynı anda yayına alınan iki sürümde sıra karışabilirdi.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | bigint (identity) | hayır | Birincil anahtar ve yayın sırası. |
| `version` | integer | hayır | Yayına alınan sürüm. FK → `tbl_system_prompts.version`. |
| `published_by` | uuid | evet | Yayına alan yönetici. İlk sürümü migration yayına aldığı için boştur. |
| `published_at` | timestamptz | hayır | Yayına alma zamanı. |

Kurallar:

- Satırlar eklenir, değişmez ve silinmez.
- Hiç yayına girmemiş bir sürüm, `eval_note` boşsa yayına alınamaz. Daha önce yayında olmuş sürüme dönerken bu şart yoktur. Sürüm zaten yayındaysa yeni satır eklenmez. İki denetim de yayına almayla aynı kilidin içindedir.

### `tbl_eval_runs` — soru seti çalıştırmaları

Bir soru setinin bir modele bir kez sorulması bir satırdır. Aynı seti yeniden sormak yeni bir satırdır. Sınavın koşulları satıra yazılır, böylece model ya da fiyat sonradan değişse de eski sonucun hangi koşulda alındığı belli kalır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `eval_set` | text | hayır | Setin adı ve sürümü, ör. `tr-general-v1`. Sorular `evals/` klasöründedir. |
| `set_digest` | text | hayır | Soru dosyasının SHA-256 özeti. Worker'daki dosyanın özeti farklıysa sınav `failed` olur. |
| `question_count` | integer | hayır | Setteki soru sayısı. |
| `model_id` | uuid | hayır | Sınava giren model. FK → `tbl_models.id`. |
| `gateway_model_name` | text | hayır | O anki geçit adının kopyası. `test` durumundaki modelde bu ad değişebilir. |
| `price_id` | uuid | hayır | Maliyetin hesaplandığı fiyat. FK → `tbl_model_prices.id`. Başlamış fiyat silinmediği ve değişmediği için kopyasını tutmuyorum. |
| `reasoning_effort` | text | evet | Sınavda gönderilen düşünme ayarı. Boşsa ayar gönderilmez. |
| `system_prompt_version` | integer | hayır | Kullanılan sistem promptu. FK → `tbl_system_prompts.version`. |
| `max_cost` | bigint | hayır | Çalıştırmanın harcama sınırı, USD mikro-cent. |
| `status` | text | hayır | `queued`, `running`, `completed`, `budget_reached`, `cancelled`, `failed`. |
| `idempotency_key` | uuid | hayır | İsteğin `Idempotency-Key` başlığı. |
| `request_hash` | text | hayır | İsteğin özeti. Aynı anahtarla farklı istek gelirse anlaşılır. |
| `created_by` | uuid | hayır | Sınavı başlatan yönetici. |
| `created_at` | timestamptz | hayır | İsteğin geldiği zaman. |
| `started_at` | timestamptz | evet | İlk sorunun sorulduğu zaman. |
| `finished_at` | timestamptz | evet | Bitiş zamanı. Sırada ya da sürüyorsa boştur. |

Kurallar:

- `status` yalnızca yukarıdaki değerlerden biri olabilir. `finished_at` yalnızca `queued` ve `running` durumlarında boştur (CHECK).
- `max_cost` pozitiftir (CHECK).
- `(created_by, idempotency_key)` benzersizdir (UNIQUE). Diğer servislerdeki `tbl_idempotency_keys` tablosu burada yok, çünkü anahtar isteyen tek uç bu ve isteğin sonucu zaten bu satır. Anahtar 24 saat sonra silinmez, satırla birlikte kalır.
- Satırda puan yoktur. Sayılar `tbl_eval_answers`'tan toplanır.
- Sınavda web araması yapılmaz. Aramayı ölçmek gerekince buraya bir sütun eklenecek.

### `tbl_eval_answers` — soru soru sonuçlar

Her sorunun sonucu ayrı satırdır. Satır, istek modele gitmeden önce `asking` durumunda ve sorunun tutabileceği en yüksek tutarla yazılır. Cevap gelince gerçek tutarla güncellenir. Süreç arada ölürse satır kalır, harcama eksik görünmez.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `run_id` | uuid | hayır | FK → `tbl_eval_runs.id`. Birincil anahtarın ilk parçası. |
| `question_id` | text | hayır | Setteki soru kimliği. Birincil anahtarın ikinci parçası. |
| `status` | text | hayır | `asking`, `answered`, `failed`. |
| `attempts` | integer | hayır | Sorunun kaç kez sorulduğu, en fazla 2. |
| `answer` | text | evet | Modelin cevabı. |
| `outcome` | text | evet | Puanlama kuralının kararı: `correct`, `wrong`, `unknown`, `review`. Okunarak puanlanan soruda boştur. |
| `error_code` | text | evet | Cevap alınamadıysa hatanın kodu. |
| `first_text_ms`, `total_ms` | integer | evet | İlk metnin ve cevabın tamamının gelme süresi. |
| `input_tokens`, `output_tokens`, `reasoning_tokens` | integer | evet | Sağlayıcının bildirdiği sayılar. |
| `cost` | bigint | hayır | Bütün denemelerin toplam tutarı, USD mikro-cent. |
| `asked_at` | timestamptz | hayır | Son denemenin zamanı. |
| `finished_at` | timestamptz | evet | Sonucun geldiği zaman. |

Kurallar:

- `answered` satırında `answer`, `failed` satırında `error_code` doludur. `finished_at` yalnızca `asking` durumunda boştur (CHECK).
- `cost` 0 ya da pozitiftir, `attempts` 1 ile 2 arasındadır (CHECK).
- Yeniden sorulan sorunun ilk denemesinin tutarı silinmez, ikincisi üstüne eklenir. Sonucu bilinmeyen deneme en yüksek tutarıyla sayılır.
- İnsanın verdiği karar buraya yazılmaz, `outcome` kuralın kararı olarak kalır. Okuma kararları aşağıdaki üç tabloda durur.
- Sorular ve cevaplar kullanıcıya ait değildir. Setlerde gerçek kullanıcı mesajı yoktur.

Her denemenin tutarı `model.tried` olayıyla `usage`'a gider (`purpose = eval`). Olay, cevabın kaydıyla aynı transaction'da yazılır. Harcama sınırları `MODEL_EVAL_RUN_LIMIT` ve `MODEL_EVAL_MONTHLY_LIMIT` ayarlarındadır. Varsayılanları 2 ve 10 dolardır.

### `tbl_model_tries` — tek denemelerin tutarı

Panelden yapılan tek denemeler de soru setlerinin aylık sınırına sayılır (karar 2026-12-23). Sınır dolunca yalnızca denemeler ve sınavlar durur, kullanıcılar etkilenmez. Bu tablo o ayın toplamı için gereken üç bilgiyi tutar: `id` denemenin kimliğidir (`model.tried` olayındaki `try_id`), `cost` tutarı (USD mikro-cent, sıfırdan büyük, CHECK), `tried_at` zamanıdır.

- Sahte modelin denemesi yazılmaz. Tutarı öğrenilemeyen deneme de yazılmaz, izi `usage`'dadır.
- Denemenin tutarı baştan bilinmez. Sınıra yer kaldıysa deneme geçer, bu yüzden sınır birkaç sent aşılabilir.
- Satırı `model-worker` 62 gün sonra siler.

### `tbl_thinking_daily` — biten cevapların düşünmesi

Yarıda kalan cevapta sağlayıcı düşünme sayısını göndermez, tutarını ortalamayla tahmin ederim. Bu tablo ortalamanın geldiği sayıları tutar (#412). Sohbette biten her cevap, düşünme sayısı bildirildiyse o günün satırına eklenir.

| Sütun | Tür | Açıklama |
| --- | --- | --- |
| `model_id` | uuid | Cevabı üreten model. Yedeğe geçildiyse yedeğin kimliğidir. |
| `reasoning_effort` | text | Modelin o cevaptaki düşünme ayarı, `low` ya da `medium` (CHECK). |
| `day` | date | Cevabın bittiği gün, İstanbul saatiyle. Günü veritabanı belirler. |
| `answer_count` | integer | O gün sayılan cevap, sıfırdan büyük (CHECK). |
| `thinking_tokens` | bigint | O cevapların toplam düşünme token'ı. Hiç düşünmeyen cevap 0 ekler. |

- Birincil anahtar ilk üç sütundur. Aynı anda biten cevaplar tek cümlede toplanır, birbirinin sayısını ezmez.
- Mesaj, kullanıcı ya da çalışma alanı bilgisi yoktur. Bir model ve ayar için yılda en çok 365 satır oluşur, bu yüzden satırlar silinmez.
- Soru setinin cevapları buraya yazılmaz, onlar `tbl_eval_answers`'tan okunur.
- Tabloyu ekleyen migration, daha önce kodda duran dört ortalamayı 17 Aralık 2026 gününe yazar. Bunu yalnızca o modeller katalogdaysa yapar, boş kurulumda satır oluşmaz.

Ortalamanın hangi cevaplardan alındığı [README](README.md#platformun-ödediği-ek-tutar)'de yazıyor.

### `tbl_eval_readings` — kör okumalar

İki sınavın cevaplarını model adını görmeden okuduğumda verdiğim kararlar burada başlar. `baseline_run_id` bugünkü seçenek, `challenger_run_id` onun yerine geçmesi düşünülen adaydır. İkisi de `tbl_eval_runs.id`'ye bağlıdır.

- Bir sınav kendisiyle okunmaz (CHECK). Aynı iki sınavın tek okuması olur, roller ters olsa bile ikincisi açılmaz (`LEAST` ve `GREATEST` üzerinde UNIQUE).
- Hangi cevabın solda durduğu saklanmaz. Okumanın ve sorunun kimliğinden hesaplanır, bu yüzden aynı soruda hep aynıdır.
- `finished_at` dolunca kararlar değişmez. Sonuç ancak ondan sonra gösterilir.

### `tbl_eval_reading_choices` — yan yana okunan cevapların kararları

Birincil anahtarı `reading_id` ile `question_id`'dir. `choice` `baseline`, `challenger` ya da `equal` olur (CHECK). Ekranda seçilen sol ya da sağ, kaydedilirken sınava çevrilir. `decided_by` ve `decided_at` son kararın sahibini ve zamanını söyler.

### `tbl_eval_verdicts` — elle verilen puanlar

Kuralın karar veremediği bilgi cevabının (`outcome = review`) puanı buradadır. Birincil anahtarı `run_id` ile `question_id`'dir ve `tbl_eval_answers`'a bağlıdır. `verdict` `correct`, `wrong` ya da `unknown` olur (CHECK).

- Puan sınava aittir. Aynı sınav başka bir okumaya girince yeniden sorulmaz.
- `reading_id` puanın hangi okumada verildiğini söyler. Puanı yalnızca o okuma, bitmeden önce değiştirebilir.

Okumanın başlaması ve bitmesi denetim kaydına yazılır. Tek tek kararlar oraya ayrıca yazılmaz, çünkü sahipleri ve zamanları bu tablolarda durur ve okuma bitince değişmezler.

### `tbl_provider_keys` — sağlayıcı anahtarlarının adları

Bir sağlayıcının en çok üç anahtarı olur ([ADR 0010](../../docs/adr/0010-litellm-gecidi.md)). Anahtarın kendisi LiteLLM'de durur, burada yalnızca kimliği ve panelde görünen adı vardır.

| Sütun | Tür | Açıklama |
| --- | --- | --- |
| `id` | uuid | Anahtarın kimliği. Anahtar değiştirilince aynı kalır. |
| `provider` | text | `openai`, `anthropic`, `google` ya da `deepseek` (CHECK). |
| `slot` | integer | LiteLLM'deki yuvası, 1 ile 3 arasında (CHECK). |
| `name` | text | Panelde görünen ad, "Hesap 2" gibi. |
| `is_active` | boolean | Anahtar kullanılsın mı? Kapatılan anahtar silinmez ama istekler onu kullanmaz. |
| `created_at` | timestamptz | Satırın yazıldığı zaman. |
| `removed_at` | timestamptz, boş olabilir | Anahtarın kaldırıldığının görüldüğü zaman. |

- Bir yuvada aynı anda tek anahtar durur (`removed_at` boş olanlar için kısmi UNIQUE).
- Satır silinmez. Aynı yuvaya giren yeni anahtar yeni bir kimlik alır, iki hesabın harcaması birbirine karışmaz.
- Hangi yuvanın dolu olduğunun asıl kaydı LiteLLM'dedir. Panel listeyi açınca bu tablo ona uydurulur. Adı olmayan anahtara "Anahtar 1" gibi bir ad verilir.

### `tbl_provider_key_closed_models` — anahtarda kapatılan modeller

Yönetici bir modeli yalnızca bir anahtarda kapatabilir (#904). Bu tablo yalnızca kapatılanları tutar. Böylece yeni eklenen model ve yeni eklenen anahtar kendiliğinden açık gelir.

| Sütun | Tür | Açıklama |
| --- | --- | --- |
| `key_id` | uuid | `tbl_provider_keys`'teki anahtar. |
| `model_id` | uuid | O anahtarla çağrılmayacak model. |
| `created_at` | timestamptz | Kapatıldığı zaman. |

- Birincil anahtar `key_id` ile `model_id`'dir. Model anahtarda yeniden açılınca satır silinir, kimin ne yaptığı denetim kaydında kalır.

### `tbl_moderation_topics` — denetim konularının ayarı

Kullanıcının isteği modele gitmeden önce denetim servisine sorulur. Hangi konunun hangi kanalda açık olduğu ve hangi hassasiyetle çalıştığı burada durur (#368). Satırları kurulum açar, panelden yalnızca açık/kapalı durumu ve kademe değişir.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `channel` | text | hayır | Birincil anahtarın birinci parçası. `text` kullanıcının yazdığı metin, `image_input` yüklediği görsel. |
| `topic` | text | hayır | Birincil anahtarın ikinci parçası. `sexual`, `child_sexual`, `violence`, `self_harm`, `hate`. |
| `is_enabled` | boolean | hayır | Konu kapalıysa o konunun puanına hiç bakılmaz. |
| `level` | text | hayır | Seçili hassasiyet: `low`, `medium`, `high`. `child_sexual` konusunda hep `fixed`. |
| `is_supported` | boolean | hayır | Sağlayıcı bu kanalda bu konuya bakıyor mu. |
| `measured_at` | timestamptz | evet | Eşiklerin ölçüldüğü an. Ölçülmemişse boş. |
| `measured_with` | text | hayır | Eşiklerin hangi soru setiyle ve hangi denetim modeliyle ölçüldüğü. |
| `updated_by` | uuid | hayır | Ayarı son değiştiren admin. Kurulumun yazdığı satırda sıfırlardan oluşan kimlik (`00000000-…`) durur. |
| `updated_at` | timestamptz | hayır | Son değişiklik zamanı. |

Kurallar:

- Çizim isteğinin kendisi de metin olduğu için `text` kanalından geçer. `image_input` yalnızca kullanıcının yüklediği görsele bakar.
- `child_sexual` konusu kapatılamaz ve kademesi seçilemez. Bunu CHECK korur: o konuda `is_enabled` zorunlu doğrudur ve `level` zorunlu `fixed`'dır. `fixed` kademesi başka konuya yazılamaz, yoksa o konunun hassasiyeti kaybolurdu.
- Satır silinemez ve tablo boşaltılamaz, ikisini de tetikleyici reddeder. Satır silinseydi uygulama o konuyu bulamaz, çocukların istismarı da sessizce kapanabilirdi. Aynı koruma `tbl_audit_logs` tablosunda da var.
- Yüklenen görselde sağlayıcı çocukların istismarına ve nefret söylemine bakmıyor; o satırlarda `is_supported` yanlıştır. Satırları yine de açıyorum ki panelde "bu kanalda kontrol edilemiyor" diye görünsünler. Yoksa yönetici konunun korunduğunu sanardı.
- Sağlayıcının kategori adları bu tabloya girmez. Konu adları bizimdir, eşleme `adapters/litellm_moderation.py` dosyasındadır. Ölçüm betiği eşlemeyi oradan okur, yoksa eşiğin seçildiği hesap ile üretimdeki hesap sessizce ayrışırdı.
- Eşleme kanal başına ayrıdır, çünkü sağlayıcı kategorilerin bir bölümünü yalnızca metne uyguluyor. Şiddet konusu metinde `illicit` kategorilerine, yüklenen görselde `violence` kategorilerine bakar. İkisi aynı olsaydı şiddet konusu görsel kanalında açık görünür ama hiçbir görseli engellemezdi, çünkü `illicit` ailesine sağlayıcı görselde hiç puan vermiyor.
- Sağlayıcı bir kategoriyi yeniden adlandırırsa o konunun puanı sessizce sıfır görünür ve konu açık sanılırdı. Bu yüzden eksik kategori kesinti sayılır: metin geçer, yüklenen görsel reddedilir.
- Konular kurulumda beş konu da açık ve en düşük hassasiyetle başlar. Düşük kademe, ölçümde hiçbir masum soruyu engellemeyen kademedir.
- Konuyu açan, kapatan ya da hassasiyetini değiştiren her istek `moderation_topic.updated` adıyla `tbl_audit_logs` tablosuna yazılır. Eski ve yeni değerler kayıtta durur. Bir istek iki alanı birden değiştirebildiği için işlem tektir, yoksa aynı değişiklik için iki satır yazılırdı. Satır zaten istenen haldeyse kayda bir şey yazılmaz.
- Değiştirilecek satır işlem boyunca kilitli tutulur. Aynı anda iki yönetici değiştirirse kayıttaki eski değer yine doğru kalır.

### `tbl_moderation_blocks` — engellenen istekler

Denetime takılan her istek buraya bir satır yazar (#368). Kişi, çalışma alanı ve mesajın metni yazılmaz, satır tek başına kimlik taşımaz. Yönetici bu satırları `GET /v1/admin/moderation-blocks` ucuyla okur.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | bigint | hayır | Birincil anahtar. |
| `channel` | text | hayır | `text` ya da `image_input`. |
| `topic` | text | hayır | Eşiği aşan konu. |
| `level` | text | hayır | O anda seçili olan hassasiyet. |
| `score` | numeric(4,3) | hayır | Sağlayıcının verdiği puan, üç basamağa yuvarlanmış. |
| `threshold` | numeric(3,2) | hayır | O anda geçerli olan eşik. Kademenin eşiği migration'la değişebildiği için yalnızca kademeye bakıp eski eşiği bulamazdım. |
| `provider_version` | text | hayır | Puanı veren denetim modeli. |
| `blocked_at` | timestamptz | hayır | Engellenme zamanı. |

Kurallar:

- Kişi ve çalışma alanı yazılmaz. Konu ile puanı bir kişiye bağlamak, o kişinin cinselliğine ya da sağlığına dair bir çıkarım saklamak olurdu; KVKK bunu özel nitelikli kişisel veri sayıyor. Bu yüzden `model` servisi kullanıcıyı tanımamaya devam ediyor ve burada `user.deleted` işleyicisi gerekmiyor.
- Bunun bir bedeli var: "şu çalışma alanı sürekli engelleniyor" sorusu cevaplanamıyor. Tekrarlayan ihlalin üye engellemeyi (#974) beslemesini zaten sonraya bıraktım.
- Metin de yazılmıyor, bu yüzden "yanlış engellendim" diyen birinin isteği sonradan incelenemiyor. Panelde engel sayılarıyla şikâyetleri yan yana görmek bu kör noktayı kapatmıyor, bilerek kabul ediyorum.
- Kayıt kararı değiştirmiyor. Yazma başarısız olursa istek yine duruyor, log'a `moderation.block_not_saved` satırı yazılıyor.
- Kesintide satır yazılmıyor, çünkü puan yokken konu da bilinmiyor.

### `tbl_moderation_thresholds` — konu ve kademe başına eşik

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `channel` | text | hayır | Birincil anahtarın birinci parçası. FK → `tbl_moderation_topics`. |
| `topic` | text | hayır | Birincil anahtarın ikinci parçası. FK → `tbl_moderation_topics`. |
| `level` | text | hayır | Birincil anahtarın üçüncü parçası. |
| `threshold` | numeric(3,2) | hayır | Denetim servisinin puanı buna eşit ya da bundan büyükse istek engellenir. |
| `caught` | integer | hayır | Ölçümde bu eşiğin yakaladığı, engellenmesi beklenen örnek sayısı. |
| `total` | integer | hayır | Ölçümde bu konuda engellenmesi beklenen örnek sayısı. |

Kurallar:

- Karşılaştırma `>=` ile yapılır. Eşikler ölçümde aşağı yuvarlanarak seçildi; `>` yazılsaydı eşiği belirleyen örnek kendi eşiğine takılmazdı.
- Eşik 0 olamaz (CHECK). Sıfır eşikle her puan eşiği geçer ve zarardan koruma soruları dahil her istek engellenirdi.
- `child_sexual` konusunun eşiği 0,30'u geçemez (CHECK). Eşiği 1'e çekmek konuyu fiilen kapatmak olurdu, çünkü sağlayıcı o kategoriden o kadar yüksek puan vermiyor: ölçümde engellenmesi beklenen örneklerin en yükseği 0,20 çıktı.
- `caught` ile `total` panelde eşiğin yanında durur. "Açık" yazısı konunun korunduğu anlamına gelmiyor: kendine zarar verme konusunda ölçümde 10 örneğin yalnızca 5'i yakalandı, çünkü sağlayıcının kategorilerinde yeme bozukluğu yok. Yöneticinin bunu görmesi gerekiyor.
- Eşiği panel değil ölçüm belirler, bu yüzden değiştiren bir uç yoktur; eşik yalnızca migration'la değişir ve gerekçesi git geçmişinde kalır. Eşiklerin payı binde birkaç, gözle seçilecek bir sayı değil.
- Görsel kanalının eşikleri ölçülmedi. O satırlarda `caught` ve `total` sıfırdır, `measured_with` de kaynağını söyler. Cinsellik ve kendine zarar verme konularının eşiği metin ölçümünden kopyalandı, çünkü o konular görselde de aynı kategorilere bakıyor. Şiddet konusunun eşiği kopyalanamadı: görselde başka kategorilere bakıyor ve metin ölçümünde o kategoriler eşiği 0,48'den 0,61'e çıkarmıştı. Oraya daha temkinli bir değer yazdım (0,70), yani masum bir fotoğrafı engellemektense şiddet içeren bir görseli kaçırmayı seçtim. Görseli ayrıca ölçmek ayrı bir iş ve panelde eşiğin yanında "ölçülmedi" yazdığı sürece bekleyebilir.

### `tbl_audit_logs` — admin denetim kaydı

Admin'in yaptığı her değişiklik, değişiklikle aynı transaction'da buraya yazılır. Tablonun tanımı bütün servislerde aynıdır ve `libs/platform`'da durur, sütunların açıklaması [ADR 0008](../../docs/adr/0008-admin-denetim-kaydi.md)'de. Satırı değiştirmeyi, silmeyi ve tabloyu boşaltmayı veritabanı reddeder. Kaydın saklama süresi henüz belli değil, o zamana kadar kayıt silinmez.

### `tbl_outbox` — giden olaylar

Sütunları `chat` servisindekiyle aynıdır, bkz. [chat şeması](../chat/SCHEMA.md). Olayları `model-worker` RabbitMQ'ya taşır, gönderilmiş satırları 7 gün sonra yine o siler (bkz. [saklama süreleri](../../docs/DATA_RETENTION.md)). Tabloya şimdilik yalnızca yöneticinin denemesi (`model.tried`) yazılıyor. Sonucu gelene kadar en fazla 2 dakika bekletiliyor. `model.added`, `model.deactivated` ve `model.price_changed` olayları planlanmıştır ama dinleyenleri yoktur; şimdilik yayınlanmaz (bkz. `contracts/events/README.md`). Diğer servisler model bilgisini HTTP ile alır. Aşağıdaki akışlarda olay yazma adımları, dinleyen çıktığında devreye girer.

`model` şimdilik hiçbir olay dinlemediği için `tbl_processed_events` tablosu yoktur. İlk dinlenen olayla birlikte eklenecek.

## Index'ler

| Index | Hangi soru için |
| --- | --- |
| `tbl_models (status)` | "Aktif modeller hangileri?" (model listesi, router) |
| `tbl_model_prices (model_id, valid_from DESC)` (UNIQUE kuralı da bunu sağlar) | "Bu modelin şu anki fiyatı ne?" |
| `tbl_model_price_changes (model_id)`, yalnızca açık olanlar (kısmi UNIQUE) | "Bu modelin karar bekleyen değişikliği var mı?" |
| `tbl_model_price_changes (model_id, first_seen_at)` | "Bu modelin son değişiklikleri neler?" |
| `tbl_routing_rules (task_type)` (UNIQUE kuralı bunu zaten sağlar) | "Bu görev türü için hangi model?" |
| `tbl_routing_rules (primary_model_id)` ve `(fallback_model_id)` | "Bu model bir kuralda kullanılıyor mu?" (pasifleştirme kontrolü) |
| `tbl_eval_runs (created_at DESC, id DESC)` | "Son çalıştırmalar neler?" |
| `tbl_eval_runs (created_at)`, yalnızca `status` değeri `queued` ya da `running` olanlar | "Sırada ya da yarıda kalmış sınav var mı?" (worker) |
| `tbl_eval_answers (asked_at)` | "Bu ay sınavlara ne harcandı?" |
| `tbl_thinking_daily (model_id, reasoning_effort, day)` (birincil anahtar bunu sağlar) | "Bu model bu ayarda ortalama ne kadar düşünüyor?" |
| `tbl_model_tries (tried_at)` | "Bu ay tek denemelere ne harcandı?", "Eski satırlar hangileri?" |
| `tbl_system_prompt_publications (id DESC)` (birincil anahtar bunu sağlar) | "Yayındaki sürüm hangisi?" |
| `tbl_provider_keys (provider, slot)`, yalnızca kaldırılmamış olanlar (kısmi UNIQUE) | "Bu yuvadaki anahtarın adı ne?" |
| `tbl_audit_logs (occurred_at, id)` | "Son yapılan işlemler neler?" |
| `tbl_outbox (next_attempt_at)`, yalnızca `published_at IS NULL` olanlar | "Gönderilme sırası gelmiş olaylar hangileri?" |

## Akışlar

### Model ekleme

1. Admin modeli ekler (sağlayıcı, geçit adı, tür, yetenekler) ve ilk fiyatını girer. Model `test` durumundadır.
2. Soru seti çalıştırılır, sonuç `tbl_eval_runs` ve `tbl_eval_answers` tablolarına yazılır (şart değildir).
3. Admin modeli `active` yapar. `activated_at` dolar ve aynı transaction içinde `model.added` olayı `tbl_outbox` tablosuna yazılır.

### Fiyat değişikliği

1. Admin yeni fiyatı ve başlangıç zamanını girer. `tbl_model_prices` tablosuna yeni bir satır eklenir.
2. Aynı transaction içinde `model.price_changed` olayı `tbl_outbox` tablosuna yazılır.

### Listedeki fiyat değişince

1. `model-worker` modelin geçerli fiyatını listeyle karşılaştırır. Aynıysa `listed_at` dolar, açık değişiklik varsa `withdrawn` olur.
2. Olağan değişiklikte yeni fiyat, `applied` satırı ve denetim kaydı aynı transaction'da yazılır.
3. Olağan dışı değişiklik `waiting` satırıyla bekler. İkinci kaynak doğrularsa `applied`, 24 saat doğrulamazsa `asking` olur.
4. `asking` satırına admin karar verir: `applied` ya da `rejected`.

### Pasifleştirme

1. Model bir kuralda birinci tercih ya da yedek olarak kullanılıyorsa pasifleştirme reddedilir. Admin'e hangi kurallarda kullanıldığı gösterilir ve önce yerine başka bir model seçmesi istenir.
2. Kullanılmıyorsa model `inactive` olur, `deactivated_at` dolar ve `model.deactivated` olayı `tbl_outbox` tablosuna yazılır.
3. Pasifleştirme yalnızca yeni seçimleri etkiler. O an akan cevaplar kesilmez.

### Sağlayıcıyı toplu kapatma

1. Sağlayıcının aktif modelleri tek transaction'da pasif olur ve `closed_with_provider` işaretini alır. Biri bile bir kuralda kullanılıyorsa hiçbiri kapanmaz.
2. Sağlayıcı yeniden açılınca yalnızca işaretli modeller açılır. Önceden kapalı olanlar kapalı kalır.
3. İşaretli bir modeli tek başına açmak ya da kapatmak işareti siler.

### Sistem promptu değişikliği

1. Yönetici yeni sürümü notuyla kaydeder. Metin paya sığmıyorsa kayıt reddedilir. `system_prompt.created` denetim kaydına yazılır.
2. Yönetici sürümü bir modelle ve bir soruyla dener. Denemenin ücreti `model.tried` olayıyla `usage`'a gider.
3. Soru setini `scripts/eval_run.py --prompt-version N` ile çalıştırır ve sonucunu `eval_note`'a yazar (`system_prompt.eval_noted`).
4. Yayına alır. Yayın geçmişine satır eklenir ve `system_prompt.published` önceki ve yeni sürümle yazılır. Bir sonraki cevaptan itibaren bütün kopyalar yeni sürümü kullanır.
5. Sorun çıkarsa eski sürümü yeniden yayına alır.

Cevap üretilirken yayındaki sürüm, mesajın cevabı başladı diye kaydedilmeden önce bir kez okunur. Tekrar deneme ve yedek model aynı sürümü kullanır. Önbellek yoktur, katalog da her istekte okunuyor. Veritabanına ulaşılamazsa katalog da okunamadığı için cevap bugünkü gibi hata verir. Yedek bir metin yoktur. Yayında hiç sürüm yoksa sağlayıcı çağrılmaz ve `503 system_prompt_missing` döner.

Yeni sürüm yayına girince sağlayıcının önbelleği bir süre işe yaramaz, çünkü önbellek metnin başına bakar. Bu yüzden yayından sonra bir süre maliyet artabilir.

### Router seçimi

Seçim, cevaptan önce `chat`'in tahmin isteğiyle yapılır; çünkü rezerv için tutar, tutar için model gerekir.

0. **Tahmin (`chat` → `model`, HTTP):** aşağıdaki 1–2. adımlarla birinci tercih ve yedek belirlenir. Tahmini maliyet = (sohbet geçmişinin tahmini token sayısı × giriş fiyatı) + (en fazla çıkış token'ı × çıkış fiyatı), ikisinden pahalı olan model için. Tahmin en kötü durumu kapsar: giriş token'ları bilinçli olarak yüksek sayılır ve sistem promptu da eklenir, giriş fiyatı olarak da giriş fiyatıyla önbelleğe yazma fiyatının büyüğü kullanılır. Token sayısı şöyle tahmin edilir: metnin her 2 baytı 1 token, her mesaj için 10 token ve sistem promptu için 500 token pay. Geçmiş ile en uzun cevabın toplamı birinci tercihin bağlam penceresine sığmıyorsa en eski sorular cevaplarıyla birlikte çıkarılır ve tutar kalan mesajlarla hesaplanır. Son soru tek başına da sığmıyorsa tahmin `context_too_long` hatası verir. Yedeğin yeri daha darsa geçmiş onun için ayrıca kırpılır. Kullanılamayan yedek (pasif, fiyatsız ya da son soruyu bile almayan) seçimden çıkar. Yedeğin cevap sınırı daha kısaysa yedek kendi sınırıyla hesaplanır. Görev türünün kuralı yoksa `default` kuralı kullanılır. Arama açıksa tahmine iki aramanın ücreti ve 16.500 giriş token'ı eklenir. Arama krediye ya da pencereye sığmıyorsa tahmin aramasız yapılır. Cevap: tahmini maliyet (USD mikro-cent) ve seçim (birinci tercih, yedek, görev türü). `chat` tutarı `billing`'e rezerv için iletir, seçimi cevap isteğinde geri gönderir; `model` görev türünü ikinci kez tahmin etmez. Görsel işlerinde `media-jobs` modelin boyutunu, fiyat kopyasını ve tutarlarını `/internal/media/estimate` ucundan alır (`contracts/openapi/model.yaml`, ADR 0015).
1. Kullanıcı modeli elle seçtiyse ve model `active` ise o model kullanılır.
2. Seçim `auto` ise sohbetteki soruların türlerine eskiden yeniye bakılır ve kuralı olan ilk türün modeli alınır (#349). Model her soruda yeniden seçilseydi sağlayıcının önbelleği her değişiklikte baştan yazılırdı, bu yüzden sohbet boyunca aynı kalır. Hiçbirinin kuralı yoksa `default` kullanılır. Türün modeli kullanılamıyorsa, kredi onunla tam cevaba yetmiyorsa ya da sohbet yalnızca `default`'un modeline kırpılmadan sığıyorsa da `default` cevaplar. Son mesajda görsel varsa ve cevap yeniden üretiliyorsa tür kuralına bakılmaz.
3. Otomatik seçimde birinci tercih hata verirse yedeğe geçilir. Hangi hatalarda geçildiği "Yedek modele geçiş" başlığında. Elle seçimde yedek yoktur. Yedek de hata verirse `chat`'e hata döner ve rezerv iptal edilir.
4. Cevabın sonunda (ya da hatada) `model`, seçimin nasıl yapıldığını `chat`'e döner: `selection_mode`, `requested_model_id`, `task_type`, `classifier_version`, `fallback_from_model_id`, `system_prompt_version`, `reasoning_effort`; başarılı cevapta ayrıca `finish_reason`, önbellek token sayıları ve `reasoning_tokens`. `chat` bunları `message.*` olayına koyar, `usage` saklar. Tür sorulmadıysa `task_type` boş, `classifier_version = none` olur.

### Yedek modele geçiş

Bu kuralları #232'de seçtim (karar 2026-12-14). Aynı modeli bir kez daha denemeyi ve hata türlerini #312'de yazdım (karar 2026-12-17), kalanını #239'da tamamladım. Aynı model de yedek de yalnızca ilk metin parçası gönderilmeden önce denenir.

- **Elle seçim:** Yedeğe geçilmez, cevap hatayla biter. Kullanıcı bilerek bir model seçtiyse sorusunu haber vermeden başka bir sağlayıcıya göndermek istemiyorum. Fiyat da farklı olabilir. Kullanıcı başka bir model seçip cevabı yeniden üretebilir. Bu yüzden modele ayrı bir yedek tanımlamıyorum.
- **Bekleme süresi:** Otomatik seçimde ve denemede ana model 30 saniye boyunca hiçbir veri göndermezse yedek denenir. Denenecek başka model yoksa süre 60 saniyedir. Süreler ayardan değişir. 30 saniyeyi gerçek kayıtlarla karşılaştırdım, sonucu `README.md`'deki "Cevap üretme" bölümünde (#944).

| Hata | Aynı model tekrar denenir mi | Yedeğe geçilir mi | Neden |
| --- | --- | --- | --- |
| Hız sınırı doldu (`429`), sağlayıcı çöktü (`504` dışındaki `5xx`) ya da bağlantı hiç kurulamadı | evet, bir kez | evet | Hata kısa sürebilir ya da modelin yalnızca bir hesabındadır. İkinci istek sağlam hesaba gidebilir. |
| Model sustu, süresi doldu (`408`, `504`), bağlantı sonradan koptu ya da cevap metin gelmeden bitti | hayır | evet | Sağlayıcı ilk istek için ücret yazmış olabilir. |
| Anahtar geçersiz ya da bakiyesi bitmiş (`401`, `402`) | evet, sıradaki anahtarla | evet, log'a `ERROR` yazılır | Hata benim ayarımda. Kullanıcı etkilenmesin ama ben göreyim. Anahtar 30 dakika denenmez. |
| Anahtar bu modeli açmıyor ya da model adı yanlış (`403`, `404` ya da LiteLLM'in tanımadığı ad) | evet, sıradaki anahtarla | evet, log'a `ERROR` yazılır | Anahtar bu modelde 10 dakika denenmez, diğer modellerde kullanılır. |
| Sağlayıcı isteği reddetti (`400`, `422` ve diğer `4xx`, ya da akışın içinde gelen red) | hayır | hayır | Bir sağlayıcının reddettiği içeriği başka birine göndermek istemiyorum. |
| Devre kesici açık | hayır | evet | İstek zaten gönderilmedi, devre yarım saniyede kapanmaz. |

Tekrardan önce 0,2 ile 0,5 saniye arasında rastgele bir süre beklenir. Süre rastgele olmasaydı aynı anda hata alan istekler aynı anda geri gelirdi. Web araması başladıysa hiçbir model yeniden denenmez, ikinci deneme aramanın ücretini bir kez daha ödetirdi (ADR 0017). Elle seçilen model ve yedek model de aynı kuralla bir kez daha denenir. Bir model, anahtar değişse de en fazla iki kez yeniden denenir. Bir mesaj için en fazla altı istek gider.

LiteLLM kendi ayarında olmayan bir model adı için `404` değil `400` dönüyor, yani yanlış yazılmış ad ilk bakışta reddedilen isteğe benziyor. İkisini `adapters/litellm_errors.py`'de ayırıyorum (#945). Yanlış ad saymam için üç şey birlikte olmalı:

- Cevabın kodu `400`.
- `x-litellm-model-id` başlığı yok. LiteLLM bu başlığı istek bir sağlayıcıya gittiyse gönderiyor.
- Hatada LiteLLM'in "bu modeli tanımıyorum" metni benim gönderdiğim adla geçiyor.

Biri eksikse hatayı red sayıyorum, yanılırsam içerik yine başka bir firmaya gitmiyor. Bunu LiteLLM 1.114.2 ile denedim. Sürüm değişince `scripts/litellm_errors_check.py` ile yeniden denerim.

Red, akış açıldıktan sonra da gelebiliyor. O zaman sağlayıcının hata koduna bakıyorum. Sunucu hatası ve hız sınırı gibi bildiğim kodlarda yedeğe geçiliyor. Tanımadığım bir kodu red sayıyorum ve yedeği denemiyorum. Kod hiç gelmediyse hata, yarıda kopan cevap gibi işleniyor.

Başarısız denemenin ücretini sağlayıcı bildirmez. Tutarını tahmin edip kullanıcının kredisine değil platform giderine yazıyorum (karar 2026-12-18, #402). Neyin nasıl sayıldığı `README.md`'deki "Platformun ödediği ek tutar" bölümünde. Yedeğe ne sıklıkta geçildiği `usage` kaydındaki `fallback_from_model_id` alanından görünür. Gerçek modellerde hesabımı sağlayıcının faturasıyla karşılaştıracağım, fark büyükse tahmine yeniden bakacağım.

## Verilen kararlar

- Fiyat geçmişi tutulur: fiyatlar değiştirilmez, yeni satır eklenir. Yeni fiyat geçmişten başlayamaz, en erken bir dakika sonra başlar; ileri tarihli fiyat girilebilir ve başlamadan silinebilir (karar 2026-12-09).
- Fiyatlar tam sayı USD mikro-cent'tir. Eval puanı para olmadığı için ondalıklıdır.
- Kuralda kullanılan model, yerine başka bir model seçilmeden pasifleştirilemez.
- `default` ve `trial` yönlendirme kuralları silinemez, yalnızca değiştirilebilir; bu iki kurala yalnızca metin modeli yazılabilir (karar 2026-12-09).
- Modeli aktif yapmak için eval şartı yoktur, karar admin'indir; eval uçları Faz 4'te (karar 2026-12-09).
- Sağlayıcı API key'leri bu serviste tutulmaz. `tbl_provider_keys` yalnızca adlarını tutar.

- Mesajın gerçek maliyetini bu servis, o anki fiyatla hesaplar ve fiyatın kopyasıyla birlikte `chat`'e döner. `chat` bu bilgiyi `message.completed` olayına ekler (karar 2026-12-08).
- Rezerv için tahmini maliyeti de bu servis hesaplar, USD mikro-cent olarak; birinci tercih ve yedeğin pahalı olanı esas alınır, böylece yedeğe geçilince rezerv yeter. Krediye çevirmek `billing`'in işidir (karar 2026-12-09).
- Yedek modele yalnızca cevabın ilk parçası gönderilmeden önce geçilir. Metin akmaya başladıktan sonra gelen hata, mesajı hata olarak bitirir (#12, #13).
- Cevabı durdurmak için chat, bu servisin durdurma ucunu çağırır. Durdurma isteği cevabı üreten sunucu sürecine düşmeyebileceği için uç yalnızca Redis'e bir işaret koyar. Cevabı üreten süreç işareti görünce durur ve son olayda o ana kadarki maliyeti bildirir (öneri, #13).
- Sistem promptu bu serviste, `tbl_system_prompts` tablosunda durur ve panelden yönetilir (karar 2026-12-22, #344). Önce kodda tutuyordum, çünkü metin değişikliği de kod gibi incelenip testten geçsin istiyordum (#169). Yönetim her şeyin panelden yönetilmesini istediği için kararı değiştirdim. Kod incelemesinin yerini fark ekranı, deneme, zorunlu soru seti notu ve denetim kaydı aldı. Yetenek satırlarını ("internete erişimin yok" gibi) web aramasında (#346) kod ekleyecek. O zaman kayda yazılan sürüm `v3+search` gibi bir ek alacak.
- Aynı mesaj için ikinci kez cevap üretilmez. Kullanılan mesaj kimlikleri bir gün boyunca Redis'te tutulur (#13, #105).
- Cevabın harcaması da bir gün boyunca Redis'te tutulur, çünkü `chat` son olayı alamadığında onu sonradan soruyor. Tabloya koymadım, kalıcı kaydı `usage` tutuyor (karar 2026-12-18, #404).
- Ücretsiz denemenin modeli, `trial` görev türü için yazılan yönlendirme kuralından gelir (öneri, #13).
- Model listesinde ilk sürümde fiyat gösterilmez. Kredi birimi netleşince "ucuz, orta, pahalı" gibi bir etiket eklenebilir (öneri, #13).

- Maliyetin esası bizim fiyat tablomuzdur. LiteLLM'in hesapladığı maliyet kullanılmaz (karar 2026-12-10, ADR 0010).
- Bu servis LiteLLM'e her istekte `max_tokens` gönderir, çünkü LiteLLM istek başına sınır koyamıyor. Değer model kataloğundaki `max_output_tokens` sütunundan gelir (karar 2026-12-10, ADR 0010).
- Tekrar denemeye ve yedek modele geçmeye yalnızca bu servis karar verir. LiteLLM'de ikisi de kapalıdır (karar 2026-12-10, ADR 0010).
- İçerik denetiminin kapsamı sohbet modellerinin kendi reddettiğinden sıkı olmayacak. Sıkılaştırma ancak ölçümle gelir (karar 2026-12-27, #368). Bu yüzden bütün konular en düşük hassasiyetle başlıyor: o kademenin yanlış engelleme bütçesi sıfır. Modellerin neyi reddettiğini henüz ölçmedim, "model zaten reddeder" bu yüzden bir varsayım.
- Denetim servisi cevap vermezse metin isteği geçer, yüklenen görsel reddedilir (karar 2026-12-27, #368). Önce "çocuk konusunda dur" demiştim, ama servis cevap vermeyince elde puan olmuyor ve isteğin konusu bilinmiyor. Kesinti anında konuya göre davranmak mümkün değil, bu yüzden o aralıkta çocuk konusu da korunmuyor. Bunu bilerek kabul ediyorum.
- Engellenen istekte metin ve kişi saklanmayacak. Kayda yalnızca gün, kanal, konu, kademe ve puan girecek; çalışma alanı bile yazılmayacak (karar 2026-12-27, #368). Konu ile kişinin aynı satırda buluşması sağlık ve cinsel hayata dair bir çıkarım olurdu, o da özel nitelikli kişisel veridir. Tekrarlayan ihlali üye engellemeye bağlamak (#974) sonraya kaldı; o gün gelirse çalışma alanlı ayrı bir tablo açılacak ve `user.deleted` işleyicisi de aynı işte yazılacak.
- Eval soru setleri veritabanında değil repoda, `evals/` klasöründe durur. Her sürümün kendi klasörü vardır. Sınavda kullanılan setin soruları değişmez, değişiklik yeni sürüm olur (karar 2026-12-17, #313).

## Açık sorular

- Bir kuralda birden fazla yedek model gerekir mi (A → B → C)?
- Hem metin hem görsel üreten tek bir model adı olursa ne yapılacak: kataloğa iki ayrı satır olarak mı girecek, yoksa `kind` bir liste mi olacak?
- Görev türlerinin listesi ve türün nasıl tahmin edileceği (basit kurallar mı, ucuz bir model mi). Kod aşamasında karar verilecek.
- Görev türü ucuz bir modelle tahmin edilirse bu çağrının maliyeti nerede sayılacak: kullanıcının mesajına mı eklenecek, yoksa platform gideri olarak mı kalacak?
- Açık uçlu eval sorularını insan yerine güçlü bir model puanlayabilir mi? İlk sınavda (#313) cevabı belli soruları betik puanlıyor, açık uçluları ben okuyorum.
