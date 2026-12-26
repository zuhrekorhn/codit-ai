# usage servisi — veritabanı şeması

Durum: kullanılıyor. Veritabanı: PostgreSQL, yalnızca `usage` servisine ait (`usage`).

Bu belge `usage` servisinin tablolarını anlatır: her isteğin ham kullanım kaydı ve günlük özetler. Başka hiçbir servis bu tablolara erişmez. Admin paneli ve kullanıcı ekranı bu verileri HTTP ile alır.

`usage` mesaj içeriği görmez, yalnızca sayıları alır. Hiç olay yayınlamaz, yalnızca dinler.

## Temel fikir

- **Ham kayıt asıldır.** Tamamlanan ya da hata veren her istek (sohbet cevabı, görsel, video) için bir satır yazılır. Satırlar değiştirilmez.
- **Fiyat kayda kopyalanır.** Her satır o anki model fiyatının kopyasını taşır. Fiyat sonradan değişse de geçmiş maliyet bozulmaz.
- **Günlük özet hız içindir.** Her gün, çalışma alanı ve model için tek satır. Admin paneli milyonlarca ham satırı toplamak yerine özete bakar. Özet ham kayıttan üretilir; bozulursa silinip yeniden hesaplanır.

Örnek: Sonnet'in fiyatı 1 Kasım'dan itibaren 3 $ / 15 $, 15 Aralık'tan itibaren 2 $ / 10 $ (1 milyon token başına). Ayşe 8 Aralık'ta 1.000 giriş ve 500 çıkış token'lık bir cevap alır: maliyet 1.050.000 mikro-cent. 20 Aralık'ta aynı büyüklükte bir cevap 700.000 mikro-cent tutar. İki satır da kendi fiyatıyla kalır.

## Genel çizim

```mermaid
erDiagram
    tbl_usage_records }o--|| tbl_usage_daily : "toplanır"
    tbl_usage_records }o--o{ tbl_usage_daily_keys : "anahtarlara bölünür"

    tbl_usage_records {
        uuid id PK
        text source
        text purpose
        uuid ref_id
        uuid workspace_id "NULL: ücretsiz deneme; sabit: silinmiş hesap"
        uuid user_id "NULL: ücretsiz deneme; sabit: silinmiş hesap"
        uuid trial_session_id "NULL: üye isteği"
        uuid model_id "NULL: model seçilmeden hata"
        text status
        text error_code "NULL: başarılı"
        int input_tokens "NULL: token'lı değil"
        int output_tokens "NULL: token'lı değil"
        text unit "NULL: token'lı"
        int unit_count "NULL: token'lı"
        bigint input_per_mtok "kopya, NULL: token'lı değil"
        bigint output_per_mtok "kopya, NULL: token'lı değil"
        bigint unit_price "kopya, NULL: token'lı"
        bigint cost
        int latency_ms "NULL: ölçülmedi"
        int cached_input_tokens "NULL: token'lı değil"
        int cache_write_tokens "NULL: token'lı değil"
        bigint cache_read_per_mtok "kopya, NULL: önbellek fiyatı yok"
        bigint cache_write_per_mtok "kopya, NULL: önbellek fiyatı yok"
        text selection_mode "NULL: medya"
        uuid requested_model_id "NULL: elle seçilmedi"
        text task_type "NULL: tahmin edilmedi"
        text classifier_version "NULL: medya"
        text system_prompt_version "NULL: medya ya da bilinmiyor"
        text reasoning_effort "NULL: belirtilmedi, medya ya da bilinmiyor"
        int reasoning_tokens "NULL: bildirilmedi, hata ya da medya"
        uuid fallback_from_model_id "NULL: yedeğe geçilmedi"
        bigint fallback_from_cost
        text finish_reason "NULL: hata ya da medya"
        boolean usage_estimated
        bigint platform_cost
        bigint estimated_cost
        text[] cost_notes
        int web_search_calls
        bigint web_search_cost
        bigint web_search_per_call "kopya, NULL: arama yok"
        timestamptz occurred_at
        timestamptz recorded_at
    }
    tbl_usage_daily {
        uuid id PK
        date usage_date
        uuid workspace_id "NULL: ücretsiz deneme; sabit: silinmiş hesaplar ya da yönetici"
        uuid model_id "NULL: model seçilmeden hata"
        int request_count
        int failed_count
        bigint input_tokens
        bigint output_tokens
        bigint unit_count
        bigint total_cost
        bigint platform_cost
        bigint estimated_cost
        int unknown_cost_count
        int media_count
        int web_search_calls
        bigint web_search_cost
        bigint cacheable_input_tokens
        bigint cached_input_tokens
        bigint cache_write_tokens
        bigint cache_saving "eksi olabilir"
        timestamptz updated_at
    }
    tbl_usage_daily_keys {
        date usage_date PK
        uuid key_id PK
        bigint total_cost
        timestamptz updated_at
    }
    tbl_processed_events {
        uuid event_id PK
        text event_type
        timestamptz processed_at
    }
    tbl_deleted_accounts {
        uuid workspace_id PK
        uuid user_id
        timestamptz deleted_at
    }
```

Çizimdeki bağlantı FK değildir: özet satırı, ham satırların toplamıdır. `tbl_processed_events` altyapı tablosudur. `tbl_deleted_accounts` silinen hesapların listesidir.

## Tablolar

### `tbl_usage_records` — ham kullanım kayıtları

Her `message.completed`, `message.failed`, `model.tried`, `media.completed` ve `media.failed` olayı için bir satır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `source` | text | hayır | Kaydın kaynağı: `chat` (sohbet cevabı), `media` (görsel, video) ya da `admin` (yöneticinin panelden yaptığı deneme ya da soru seti). |
| `purpose` | text | evet | Yönetici kaydının nedeni: `try` (tek deneme) ya da `eval` (soru setinin bir sorusu) ya da `route` (mesajın görsel isteyip istemediğine ve görev türüne bakan küçük istek) ya da `summary` (uzun sohbetin özeti) ya da `script` (ölçüm betiğinin isteği). Diğer kayıtlarda boştur. |
| `run_name` | text | evet | Ölçümün adı. Yalnızca `purpose = script` iken doludur (CHECK). |
| `key_costs` | jsonb | hayır | `cost`'un sağlayıcı anahtarlarına bölünmüş hali: `[{key_id, cost}]`. Başarısız denemenin tutarı o denemenin anahtarındadır. Anahtar bilinmiyorsa boş listedir, 25 Aralık 2026'dan önceki kayıtlar da böyledir. |
| `ref_id` | uuid | hayır | Kaynaktaki kimlik: `chat` için `message_id`, `media` için iş kimliği, `admin` için denemenin kimliği. FK değildir. |
| `workspace_id` | uuid | evet | İsteğin ait olduğu çalışma alanı. Ücretsiz deneme mesajında boştur. Hesap silinince "silinmiş hesap" sabitidir (bkz. [Hesap silme](#hesap-silme)). Yönetici denemesinde "yönetici" sabitidir (bkz. [Yönetici denemesi](#yönetici-denemesi)). FK değildir. |
| `user_id` | uuid | evet | İsteği yapan kullanıcı. Ücretsiz deneme mesajında ve yönetici denemesinde boştur. Hesap silinince "silinmiş hesap" sabitidir. FK değildir. |
| `trial_session_id` | uuid | evet | Ücretsiz deneme oturumu. Üye isteğinde boştur. FK değildir. |
| `model_id` | uuid | evet | İsteği karşılayan model. Yalnızca `status = failed` ise ve model seçilmeden hata olduysa boştur. FK değildir. |
| `status` | text | hayır | `completed` ya da `failed`. |
| `error_code` | text | evet | `status = failed` ise hatanın kodu. |
| `input_tokens` | integer | evet | Giriş token sayısı. Metin modellerinde doludur. |
| `output_tokens` | integer | evet | Çıkış token sayısı. Metin modellerinde doludur. |
| `unit` | text | evet | Token dışı birim: `image` ya da `video_second`. |
| `unit_count` | integer | evet | Üretilen birim sayısı (ör. 2 görsel, 8 saniye video). |
| `input_per_mtok` | bigint | evet | O anki giriş fiyatının kopyası (1 milyon token, USD mikro-cent). |
| `output_per_mtok` | bigint | evet | O anki çıkış fiyatının kopyası (1 milyon token, USD mikro-cent). |
| `unit_price` | bigint | evet | O anki birim fiyatının kopyası (USD mikro-cent). |
| `cost` | bigint | hayır | Bu isteğin bize toplam maliyeti, USD mikro-cent. Olaydaki `cost` ile `platform_cost`'un toplamıdır. |
| `platform_cost` | bigint | hayır | `cost`'un kullanıcıdan alınmayan kısmı. Hata veren istekte, misafirin isteğinde ve yönetici denemesinde tamamıdır, üyenin biten isteğinde olaydaki `platform_cost`'tur. |
| `estimated_cost` | bigint | hayır | `cost`'un tahmine dayanan kısmı. `usage_estimated` doğruysa olaydaki `cost`, buna olaydaki `platform_cost` eklenir. |
| `cost_notes` | text[] | hayır | Tutarın neden tahmini ya da eksik olduğu. Değerleri [olayların README'sinde](../../contracts/events/README.md#maliyet-notları). Boşsa tutar kesindir. |
| `web_search_calls` | integer | hayır | Cevapta ücreti alınan web araması sayısı. Varsayılan 0. |
| `web_search_cost` | bigint | hayır | Aramaların ücreti, USD mikro-cent. `cost`'un içindedir, ona eklenmez. |
| `web_search_per_call` | bigint | evet | O anki arama fiyatının kopyası. Arama yapılmadıysa boş. |
| `latency_ms` | integer | evet | İstekten cevabın bitmesine kadar geçen süre, milisaniye. |
| `cached_input_tokens` | integer | evet | Giriş token'larının önbellekten okunan kısmı. Yalnızca metin modellerinde. |
| `cache_write_tokens` | integer | evet | Giriş token'larının önbelleğe yazılan kısmı. Yalnızca metin modellerinde. |
| `cache_read_per_mtok` | bigint | evet | O anki önbellekten okuma fiyatının kopyası. Modelin önbellek fiyatı yoksa boş. |
| `cache_write_per_mtok` | bigint | evet | O anki önbelleğe yazma fiyatının kopyası. Modelin önbellek fiyatı yoksa boş. |
| `selection_mode` | text | evet | Modeli kim seçti: `auto` (router), `manual` (kullanıcı), `trial` (ücretsiz deneme). Medya kaydında ve yönetici denemesinde boş. |
| `requested_model_id` | uuid | evet | Kullanıcının elle seçtiği model; `auto` ve `trial`'da boş. FK değildir. |
| `task_type` | text | evet | Mesajın görev türü (ör. `coding`). Sorulmadıysa ya da cevap alınamadıysa boş. Yeniden üretilen cevap sorunun türünü taşır, bu yüzden bir soru birden çok kez sayılabilir. Tekrarsız sayım `chat`'te `variant = 1` ile yapılır. |
| `classifier_version` | text | evet | Görev türünü tahmin eden yöntemin sürümü: sorunun sürümü, sorulan model ve düşünme ayarı, ör. `llm-v1/gpt-6-luna/low`. `none`, türün hiç sorulmadığını söyler. |
| `system_prompt_version` | text | evet | Cevap üretilirken kullanılan sistem promptunun sürümü (ör. `v1`). Metni `model` servisindedir. Medya kaydında, sonucu `model`'den gelmeyen hatada ve bu sütun eklenmeden önceki kayıtlarda boştur. |
| `reasoning_effort` | text | evet | Cevabı üreten modelin katalogdaki düşünme ayarı (`none`, `low`, `medium`). Yedeğe geçildiyse yedeğin ayarıdır. Ayar belirtilmediyse, medya kaydında, sonucu `model`'den gelmeyen hatada ve bu sütun eklenmeden önceki kayıtlarda boştur. |
| `reasoning_tokens` | integer | evet | Çıkış token'larının düşünmeye giden kısmı. `0` modelin düşünmediğini, boş değer miktarın bilinmediğini söyler. Durdurulan ve hata veren cevapta boştur, çünkü sayıları sağlayıcı göndermez. |
| `fallback_from_model_id` | uuid | evet | Yedeğe geçildiyse hata veren ilk model. FK değildir. |
| `fallback_from_cost` | bigint | hayır | `platform_cost`'un ilk modele ait kısmı. Yedeğe geçilmediyse 0. 26 Aralık 2026'dan önceki kayıtlarda da 0'dır, orada iki modelin tutarını ayıramıyorum. |
| `finish_reason` | text | evet | Cevap neden bitti: `stop`, `length`, `cancelled`, `content_filter`. Yalnızca başarılı metin kaydında. |
| `usage_estimated` | boolean | hayır | Token sayıları sağlayıcıdan gelmedi, tahmindir (durdurma, kopan bağlantı, çökme). Varsayılan `false`. Ay sonu sağlayıcı faturasıyla karşılaştırmada bu kayıtlar ayrı gösterilir. |
| `occurred_at` | timestamptz | hayır | İsteğin bittiği zaman (olaydaki zaman). Özetin günü buna göre belirlenir. |
| `recorded_at` | timestamptz | hayır | Satırın bu tabloya yazıldığı zaman. |

Kurallar:

- `(source, ref_id)` benzersizdir (UNIQUE). Aynı mesaj ya da iş iki kez kaydedilemez.
- `source` ve `status` yalnızca yukarıdaki değerlerden biri olabilir (CHECK).
- `workspace_id` ya da `trial_session_id` sütunlarından en az biri dolu olmalıdır (CHECK).
- `source = admin` olan kaydın `workspace_id` değeri "yönetici" sabitidir, başka bir kayıt o sabiti taşıyamaz (CHECK).
- `purpose` yalnızca `source = admin` olan kayıtta doludur ve o kayıtta boş olamaz (CHECK).
- `status = completed` ise `model_id` doludur (CHECK).
- `error_code` yalnızca `status = failed` ise doludur ve o zaman boş olamaz (CHECK).
- `selection_mode`, `finish_reason` yalnızca yukarıdaki değerlerden biri olabilir (CHECK).
- `platform_cost` ve `estimated_cost`, `cost`'u geçemez (CHECK).
- `fallback_from_cost`, `platform_cost`'u geçemez ve 0'dan büyükse `fallback_from_model_id` doludur (CHECK). Olaydaki değer bu kurala uymazsa kaydı düşürmüyorum. Değeri 0 sayıp log'a hata yazıyorum.
- `web_search_cost`, `cost`'u geçemez. `web_search_per_call` yalnızca arama yapıldıysa doludur (CHECK).
- Yönetici denemesindeki aramanın ücreti `cost`'tadır, ama sayısı kayda yazılmaz. `model.tried` olayı onu taşımıyor.
- `cost_notes` için CHECK yok. `usage`'ın tanımadığı yeni bir not kaydı reddettirmemeli.
- Bu üç sütunun varsayılan değeri yok. Onları bilmeyen eski bir worker kayıt yazarsa hata alır, tutarı sessizce "kesin" yazmaz.
- `cost_notes` taşımayan eski olaylarda notu `usage` çıkarır. Migration eski kayıtlara aynı kuralı uyguladı. Aynı modelde yeniden denenen eski isteklerin ilk denemesi hiçbir yerde kayıtlı değil, o harcama geri getirilemez.
- `reasoning_tokens`, `output_tokens`'ın içindedir. İkisi toplanmaz ve maliyete ayrıca eklenmez.
- `reasoning_effort` için CHECK yok. Ayarın değerlerini `model` belirler, yeni bir değer eklenince `usage` kaydı reddetmemeli.
- Luna ve Terra'nın ayarı 18 Aralık 2026'ya kadar LiteLLM'in dosyasında duruyordu. Bu iki modelin o günden önceki kayıtlarında `reasoning_effort` boştur, ama Luna `none`, Terra `low` ile çalışıyordu.
- Router alanları (`selection_mode` … `finish_reason`) Faz 7'de router'ı ayarlamak için toplanır: "bu görev türünde hangi model seçildi, yedeğe ne sıklıkla geçildi, kullanıcı hangi modeli elle seçiyor?" Değerleri `model` servisi üretir, `chat` olayla iletir.
- Ya token alanları (`input_tokens`, `output_tokens`, `input_per_mtok`, `output_per_mtok`) ya da birim alanları (`unit`, `unit_count`, `unit_price`) dolu olur (CHECK). Model şemasındaki fiyat kuralıyla aynıdır. İstisna: `status = failed` ise ikisi de boş olabilir (sağlayıcıya hiç ulaşılmadan oluşan hata). Yönetici denemesinde de boş olabilir, çünkü model cevap verip token sayısını göndermeyebilir. Bir grup doluysa grubun bütün alanları doludur. Medya hatasının olayında fiyat dolu, sayı boş gelebilir. O zaman grubun hepsini boş yazar ve bunu `usage.partial_quantity` olarak log'a yazarım.
- Sayılar ve tutarlar 0 ya da pozitiftir (CHECK).
- Satırlar değiştirilmez. Tek istisna hesap silmedir, o zaman yalnızca kimlikler değişir (bkz. [Hesap silme](#hesap-silme)).

Bilinçli olarak tutulmayanlar:

- Mesaj içeriği ve sohbet başlığı. `usage` içerik görmez.
- Düşülen kredi. Kredi `billing`'in işidir; bu tablo yalnızca bize maliyetini (dolar) tutar.

### `tbl_usage_daily` — günlük özet

Her gün, çalışma alanı ve model için tek satır. Admin panelindeki "modele, kullanıcıya ve güne göre kullanım ve maliyet" ekranları bu tabloya bakar.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `usage_date` | date | hayır | Gün (İstanbul saatine göre). |
| `workspace_id` | uuid | evet | Çalışma alanı. Boşsa o günün bütün ücretsiz deneme istekleri bu satırda toplanır. "Silinmiş hesap" sabitiyse o gün için silinmiş bütün hesapların kullanımı bu satırdadır. "Yönetici" sabitiyse o günün denemeleridir. |
| `model_id` | uuid | evet | Model. Boşsa o gün model seçilmeden oluşan hatalar bu satırda toplanır. |
| `request_count` | integer | hayır | O gün yapılan istek sayısı (hata verenler dahil). Yönetici satırında denemelerin sayısıdır, kullanıcıların istek sayısına katılmaz. |
| `failed_count` | integer | hayır | Hata veren istek sayısı. Hata oranı = `failed_count / request_count`. |
| `input_tokens` | bigint | hayır | Toplam giriş token'ı. |
| `output_tokens` | bigint | hayır | Toplam çıkış token'ı. |
| `unit_count` | bigint | hayır | Toplam birim (görsel, video saniyesi). |
| `total_cost` | bigint | hayır | Toplam maliyet, USD mikro-cent. |
| `platform_cost` | bigint | hayır | Kayıtlardaki `platform_cost` toplamı. `total_cost`'un içindedir. |
| `estimated_cost` | bigint | hayır | Kayıtlardaki `estimated_cost` toplamı. `total_cost`'un içindedir. |
| `unknown_cost_count` | integer | hayır | `cost_unknown` notu taşıyan kayıt sayısı. Yedeğe geçilen istekte eksik tutar ilk modele ait olsa da not yedeğin satırında sayılır. 0'dan büyükse gerçek harcama `total_cost`'tan yüksek olabilir. |
| `media_count` | integer | hayır | Tamamlanan görsel ve video kayıtlarının sayısı. Token fiyatlı görselde `unit_count` boş kaldığı için Dashboard görsel sayısını buradan okur. |
| `web_search_calls` | integer | hayır | Kayıtlardaki arama sayısının toplamı. |
| `web_search_cost` | bigint | hayır | Kayıtlardaki arama ücretinin toplamı. `total_cost`'un içindedir. |
| `cacheable_input_tokens` | bigint | hayır | Önbellek sayısını sağlayıcının bildirdiği kayıtların giriş token'ları. `cached_input_tokens` boşsa ya da `usage_estimated` doğruysa kayıt girmez. Önbellek oranı = `cached_input_tokens / cacheable_input_tokens`. |
| `cached_input_tokens` | bigint | hayır | Aynı kayıtlarda önbellekten okunan token'lar. |
| `cache_write_tokens` | bigint | hayır | Aynı kayıtlarda önbelleğe yazılan token'lar. |
| `cache_saving` | bigint | hayır | Önbelleğin net kazancı, USD mikro-cent. Okunan her token giriş ve okuma fiyatının farkı kadar kazandırır, yazılan her token yazma ve giriş fiyatının farkı kadar maliyet ekler. Her kayıtta aşağı yuvarlanır. |
| `updated_at` | timestamptz | hayır | Satırın son güncellendiği zaman. |

Kurallar:

- `(usage_date, workspace_id, model_id)` benzersizdir. `workspace_id` boş olan satırlar da birbirinin aynısı sayılır (UNIQUE `NULLS NOT DISTINCT`), böylece bir gün ve model için tek bir deneme satırı olur. Aynı şekilde boş `model_id` için de günde tek satır olur. Bu üçlü birincil anahtar yapılmaz, çünkü birincil anahtarda boş değer olamaz; bu yüzden ayrı bir `id` vardır.
- `failed_count <= request_count`, `platform_cost <= total_cost`, `estimated_cost <= total_cost`, `unknown_cost_count <= request_count`, `media_count <= request_count - failed_count` (CHECK). `unknown_cost_count` kuralı yönetici satırında aranmaz, çünkü sohbet özeti istek sayılmaz ama tutarı eksik kalabilir.
- Sayılar ve tutarlar 0 ya da pozitiftir (CHECK). Tek istisna `cache_saving`, yazılan metin sonra okunmazsa eksi olur.

Örnek (8 Aralık, Ayşe'nin alanı):

| usage_date | workspace_id | model | request_count | failed_count | total_cost |
| --- | --- | --- | --- | --- | --- |
| 8 Aralık | `w-A` | sonnet | 2 | 0 | 3.150.000 |
| 8 Aralık | `w-A` | deepseek | 1 | 0 | 50.000 |

### `tbl_usage_daily_keys` — anahtarların günlük harcaması

Her gün ve sağlayıcı anahtarı için tek satır. Paneldeki sağlayıcı sayfası anahtarın ne harcadığını buradan okur (#908).

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `usage_date` | date | hayır | Gün (İstanbul saatine göre). `key_id` ile birlikte birincil anahtar. |
| `key_id` | uuid | hayır | `model` servisindeki anahtarın kimliği. Anahtarın kendisi burada yoktur. |
| `total_cost` | bigint | hayır | Kayıtlardaki `key_costs` listesinde bu anahtara düşen tutarların toplamı, USD mikro-cent. |
| `updated_at` | timestamptz | hayır | Satırın son güncellendiği zaman. |

Satırda kullanıcı ya da çalışma alanı yazmaz, bu yüzden hesap silinince değişmez. Anahtar silinse de satırları kalır. Anahtarı bilinmeyen istekler buraya girmez, toplam bu yüzden `tbl_usage_daily`'dekinden küçük olabilir.

### `tbl_processed_events` — işlenmiş olaylar

Sütunları `chat` servisindekiyle aynıdır, bkz. [chat şeması](../chat/SCHEMA.md). Satırlar 90 gün sonra silinir. `usage` şu olayları dinler: `message.completed`, `message.failed`, `model.tried`, `media.completed`, `media.failed`, `user.deleted`.

`usage` olay yayınlamadığı için `tbl_outbox` tablosu yoktur.

### `tbl_deleted_accounts` — silinmiş hesaplar

`user.deleted` olayındaki her çalışma alanı için bir satır. Silmeden sonra gelen kayıtlar bu listeyle bulunur. Satır aynı zamanda silmenin bu serviste yapıldığının kaydıdır, 3 yıl sonra silinir. Sütunları bütün servislerde aynıdır, tanımı `libs/platform` içindedir.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `workspace_id` | uuid | hayır | Birincil anahtar. Silinen hesabın çalışma alanı. |
| `user_id` | uuid | hayır | Silinen kullanıcı. |
| `deleted_at` | timestamptz | hayır | Olayın bu serviste işlendiği zaman. Aynı hesap için ikinci bir olay gelirse değişmez. |

## Index'ler

| Index | Hangi soru için |
| --- | --- |
| `tbl_usage_records (source, ref_id)` (UNIQUE kuralı bunu zaten sağlar) | "Bu mesaj zaten kaydedildi mi?" |
| `tbl_usage_records (workspace_id, occurred_at DESC)` | "Bu çalışma alanının son kullanımları" (kullanıcı ekranı) |
| `tbl_usage_records (occurred_at)` | "Şu günün ham kayıtları" (özetin yeniden hesaplanması) |
| `tbl_usage_daily (usage_date, workspace_id, model_id)` (UNIQUE kuralı bunu zaten sağlar) | "Bu ay modellere göre maliyet" |
| `tbl_usage_daily (workspace_id, usage_date)` | "Bu kullanıcının günlük kullanımı" |

## Akışlar

### Olay geldiğinde

1. `message.completed` (ya da `user.deleted` dışındaki diğer olaylardan biri) gelir. `tbl_processed_events` tablosuna bakılır; olay daha önce işlenmişse durur.
2. Olaydaki sayılar ve fiyat kopyasıyla `tbl_usage_records` tablosuna bir satır eklenir. Aynı mesaj için farklı kimlikli ikinci bir olay gelirse ilk kayıt geçerlidir. İkinci olay sayılmaz ve log'a hata olarak yazılır.
3. `tbl_usage_daily` tablosunda o gün, çalışma alanı ve model satırı yoksa açılır, varsa sayıları artırılır. `fallback_from_cost` 0'dan büyükse o kısım cevabı veren modelin satırına değil, ilk modelin satırına eklenir. İlk modelin satırında istek sayısı artmaz. Kayıtta `key_costs` doluysa `tbl_usage_daily_keys`'teki anahtar satırlarına da eklenir.
4. Olay `tbl_processed_events` tablosuna yazılır.
5. 2–4. adımlar aynı transaction içindedir: ya hepsi olur ya hiçbiri. Böylece özet ham kayıtla hep tutarlı kalır.

### Özetin yeniden hesaplanması

Özette bir hata fark edilirse ilgili günün özet satırları silinir ve `tbl_usage_records` tablosundan yeniden toplanır. Toplarken `fallback_from_cost` 3. adımdaki gibi ilk modelin satırına yazılmalıdır. Ham kayıt asıl olduğu için bilgi kaybolmaz. Bunu yalnızca son iki yılın günleri için yapabilirim. Daha eski günlerin ham kaydı silindiği için özetleri yeniden hesaplanamaz ve bu günlerin özet satırlarına dokunmamalıyım.

### Ücretsiz deneme mesajı

Deneme mesajı da kaydedilir, çünkü bize maliyeti vardır. `workspace_id` ve `user_id` boş, `trial_session_id` doludur. Özette `workspace_id` boş satıra toplanır. Admin panelinde "ücretsiz denemenin bize maliyeti" bu satırlardan okunur.

### Yönetici denemesi

Yönetici panelde "Dene"ye basınca gerçek modele ücretli bir istek gider. Bu istek kullanıcının değildir ama parasını biz öderiz, bu yüzden `source = admin` ile kaydedilir (#406). Kimin denediği olayda da kayıtta da yazmaz.

Yöneticinin başlattığı soru setinin her sorusu da böyle kaydedilir, `purpose` alanı `eval` olur. Bir sınav 60 ile 200 arası kayıt ekler. Tek denemeler aralarında kaybolmasın diye istek kayıtlarında ikisi ayrı süzülür.

Kullanıcının mesajı görsel istiyor mu diye küçük bir modele sorulan istek de buraya yazılır, `purpose` alanı `route` olur (ADR 0018). Yöneticinin isteği değildir, ama parasını platform öder. Her mesaj için bir tane olduğundan özette yalnızca tutarı ve token'ları toplanır. İstek, hata ve eksik tutar sayılarına girmez.

Uzun sohbetin eski bölümünü özetleyen istekte `purpose` alanı `summary` olur (ADR 0020). O da kullanıcının isteği sayılmaz, istek ve hata sayılarına girmez. Tutarı yönlendirmeninkinden büyük olduğu için, tutarı öğrenilemeyen özet eksik tutar sayısına girer.

Geliştiricinin bilgisayarında çalışan ölçüm betikleri LiteLLM'e doğrudan sorar. Harcamalarını ölçüm bitince `model` bildirir, `purpose` alanı `script` olur (#847). `run_name` hangi ölçüm olduğunu söyler. Bu istekler de yönetici denemesi sayılır.

`workspace_id` boş bırakılmaz, yoksa denemeler özette misafirlerin satırına karışırdı. Onun yerine sabit bir "yönetici" kimliği yazılır: `eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee`. Silinmiş hesap sabiti gibi bu kimlik de gerçek bir alana ait değildir.

Denemeler toplam harcamaya girer. İstek sayısını ve hata oranını hesaplayan sorgu ise yönetici satırını ayırmak zorundadır.

### Hesap silme

Hesap silinince sayılar kalır, kişiyle bağlantı kopar. Kimlik alanları boşaltılmaz (boş `workspace_id` ücretsiz deneme demektir; boşaltmak hem CHECK kuralını bozar hem de üye harcamasını deneme maliyetine karıştırır). Onun yerine sabit bir "silinmiş hesap" kimliği yazılır: `ffffffff-ffff-ffff-ffff-ffffffffffff`. Bu kimlik gerçek bir hesaba ait değildir, `account` onu hiçbir zaman üretmez; kodda adlı bir sabit olarak durur.

`user.deleted` olayı gelince tek bir transaction içinde:

1. `tbl_usage_records`: `user_id` olaydaki kullanıcıya eşit olan ve `workspace_id` olaydaki alanlardan biri olan kayıtlarda iki alan da sabite çevrilir. Sayılar, maliyet ve fiyat kopyaları değişmez.
2. `tbl_usage_daily`: o alanların her (gün, model) satırı, aynı gün ve modelin "silinmiş hesaplar" satırına eklenir (yoksa açılır): istek, hata, token, birim, bütün sayılar ve tutarlar toplanır. Sonra alanın kendi satırı silinir.
3. Silinen çalışma alanı `tbl_deleted_accounts`'a, olay `tbl_processed_events`'e yazılır.

Kullanım olayı `user.deleted`'den sonra da gelebilir. Temizlik görevi her turunda `tbl_deleted_accounts`'taki alanlara bakar ve kimliği duran kayıt bulursa aynı kuralı ona da uygular. Tablo ve nedeni [saklama süreleri](../../docs/DATA_RETENTION.md#silmeden-sonra-gelen-veri) belgesinde. Görev saatte bir çalışır, yani geç gelen kayıt en fazla bir saat kadar kimliğiyle durur.

Admin panelinde silinmiş hesapların harcaması ayrı bir satır olarak görünür; ücretsiz deneme maliyeti temiz kalır. Sayıların da silinmesi gerekirse (KVKK danışmanı, #19) değişiklik yalnızca bu işleyicidedir.

## Verilen kararlar

- Ham kayıt asıldır, günlük özet ondan üretilir ve aynı transaction içinde güncellenir.
- Her ham kayıt o anki model fiyatının kopyasını taşır (mimari kural).
- Maliyet USD mikro-cent, tam sayıdır.
- Mesaj içeriği ve düşülen kredi bu serviste tutulmaz.
- Gün sınırı İstanbul saatine göredir.
- Yöneticinin denemesi ayrı bir kaynakla ve sabit bir alan kimliğiyle kaydedilir. Harcamaya girer, kullanıcıların istek sayısına ve hata oranına girmez (karar 2026-12-18).
- Ham kayıtlar 2 yıl saklanır, sonra saatlik temizlik görevi siler. Süre kaydın `occurred_at` zamanından sayılır. Günlük özetler süresiz saklanır.
- Hesap silinince bu servisteki sayılar isimsiz olarak kalır: `user_id` ve `workspace_id` boşaltılmaz, sabit "silinmiş hesap" kimliğine çevrilir; günlük özet satırları "silinmiş hesaplar" satırına eklenir (karar 2026-12-09, bkz. [Hesap silme](#hesap-silme)). KVKK danışmanıyla teyit edilecek (#19).

- Fiyat kopyası olaydan olduğu gibi yazılır, `usage` token sayısından maliyet hesaplamaz. Yalnızca olaydaki iki tutarı toplar ve platform giderini ayırır (karar 2026-12-18). Ücretsiz deneme mesajı olayda `workspace_id` boş, `trial_session_id` dolu gelir (karar 2026-12-08).

## Açık sorular

- Admin "kredi geliri ile maliyet" karşılaştırması isterse kredi bilgisi nereden gelecek: `usage` `credit.settled` olayını da mı dinleyecek, yoksa admin paneli iki servisi ayrı ayrı mı çağıracak?
