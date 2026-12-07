# billing servisi — veritabanı şeması

Durum: taslak v1, 1. bölüm (Faz 1). Veritabanı: PostgreSQL, yalnızca `billing` servisine ait (`billing_db`).

Bu belge `billing` servisinin kredi tablolarını anlatır: kredi girişleri, kredi hareketleri ve rezervler. Abonelik, plan, ödeme ve fatura tabloları 2. bölümde eklenecek. Başka hiçbir servis bu tablolara erişmez.

## Temel fikir

- Kredi tek bir "bakiye" sayısı olarak tutulmaz (ADR 0005).
- Hesaba kredi **girdiğinde** `tbl_credit_grants` tablosuna bir satır eklenir (+).
- Kredi **düştüğünde** `tbl_credit_transactions` tablosuna bir satır eklenir (−).
- Bu iki tablodaki satırlar hiçbir zaman silinmez ve değiştirilmez. Düzeltme gerekirse yeni bir satır eklenir.
- Mesajdan önce tahmini kredi `tbl_credit_reservations` tablosunda kenara ayrılır. Rezerv bir kredi hareketi değildir, geçici bir takip kaydıdır. Bu yüzden durumu değişebilir.

Örnek: Ayşe'nin hesabına 1 Aralık'ta abonelikten 1000 kredi girer (ay sonunda biter), 3 Aralık'ta 500'lük paket alır (3 Aralık 2027'ye kadar geçerli; paket süresi henüz kesinleşmedi, bkz. açık sorular). 5 Aralık'ta bir mesaj 32 kredi tutar ve abonelik kredisinden düşer. 31 Aralık'ta abonelik kredisinin kalan 968'i "süresi doldu" satırıyla düşer. Ayşe'nin elinde paketten gelen 500 kredi kalır.

## Genel çizim

```mermaid
erDiagram
    tbl_credit_grants ||--o{ tbl_credit_transactions : "düşülür"
    tbl_credit_reservations ||--o{ tbl_credit_transactions : "kesinleşince"

    tbl_credit_grants {
        uuid id PK
        uuid workspace_id
        text source
        uuid source_ref "NULL: düzeltme"
        bigint amount
        text note "NULL: açıklama yok"
        timestamptz granted_at
        timestamptz expires_at "NULL: süresiz"
    }
    tbl_credit_transactions {
        uuid id PK
        uuid workspace_id
        uuid grant_id FK
        text type
        bigint amount
        uuid reservation_id FK "NULL: harcama değil"
        text note "NULL: açıklama yok"
        timestamptz created_at
    }
    tbl_credit_reservations {
        uuid id PK
        uuid workspace_id
        uuid message_id
        bigint estimated_amount
        bigint actual_amount "NULL: henüz kesinleşmedi"
        text status
        timestamptz created_at
        timestamptz expires_at
        timestamptz closed_at "NULL: hâlâ açık"
    }
    tbl_outbox {
        uuid id PK "event_id"
        text event_type
        jsonb payload
        text trace_id
        timestamptz created_at
        timestamptz published_at "NULL: henüz gönderilmedi"
    }
    tbl_processed_events {
        uuid event_id PK
        text event_type
        timestamptz processed_at
    }
```

`tbl_outbox` ve `tbl_processed_events` iş tablosu değil, altyapı tablosudur. Diğer tablolara bağlı değildirler.

## Tablolar

### `tbl_credit_grants` — kredi girişleri (tahsisler)

Hesaba kredi her girdiğinde bir satır. Telefon hattındaki "kalan paketlerim" listesi gibi: her paketin kendi miktarı ve bitiş tarihi vardır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `workspace_id` | uuid | hayır | Kredinin sahibi olan çalışma alanı. `account` servisinin verisi olduğu için FK değildir. |
| `source` | text | hayır | Kredi nereden geldi: `subscription` (abonelik), `pack` (ek paket), `trial` (deneme), `adjustment` (düzeltme). |
| `source_ref` | uuid | evet | Krediyi doğuran kaydın kimliği (ör. abonelik dönemi ya da ödeme). İlgili tablolar 2. bölümde gelecek. `adjustment` satırında boştur. |
| `amount` | bigint | hayır | Giren kredi miktarı. Her zaman pozitiftir. Sonradan değişmez. |
| `note` | text | evet | Açıklama. `adjustment` satırında neden verildiği yazılır. |
| `granted_at` | timestamptz | hayır | Kredinin hesaba girdiği zaman. |
| `expires_at` | timestamptz | evet | Kredinin geçersiz olacağı zaman. Abonelik kredisinde dönem sonudur. Boşsa süresizdir. |

Kurallar:

- `amount > 0` (CHECK).
- `source` yalnızca yukarıdaki dört değerden biri olabilir (CHECK).
- `source` `adjustment` değilse `source_ref` dolu olmalıdır (CHECK).
- `(source, source_ref)` benzersizdir (UNIQUE). Aynı ödeme ya da aynı abonelik dönemi için iki kez kredi verilemez.
- `expires_at` doluysa `granted_at`'ten sonra olmalıdır (CHECK).

Bilinçli olarak tutulmayanlar:

- Kalan kredi: `amount` + o tahsise ait hareketlerin toplamıdır, istendiğinde hesaplanır. Ayrı bir sütunda tutulursa iki değer birbirini tutmayabilir.

### `tbl_credit_transactions` — kredi hareketleri (defter)

Kredi her düştüğünde bir satır. Banka dökümü gibi okunur. Her satır hangi tahsisten düştüğünü gösterir.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `workspace_id` | uuid | hayır | Çalışma alanı. Tahsisteki ile aynıdır, sorguları kolaylaştırmak için burada da tutulur. |
| `grant_id` | uuid | hayır | Kredinin düştüğü tahsis. FK → `tbl_credit_grants.id`. |
| `type` | text | hayır | `spend` (mesaj harcaması), `expire` (süresi doldu), `adjustment` (düzeltme). |
| `amount` | bigint | hayır | Düşen kredi. Her zaman negatiftir (ör. `-32`). |
| `reservation_id` | uuid | evet | Harcamanın ait olduğu rezerv. FK → `tbl_credit_reservations.id`. Yalnızca `spend` satırında doludur. |
| `note` | text | evet | Açıklama. `adjustment` satırında nedeni yazılır. |
| `created_at` | timestamptz | hayır | Hareketin zamanı. |

Kurallar:

- `amount < 0` (CHECK). Kredi eklemek bu tablonun işi değildir: geri verilecek kredi `tbl_credit_grants` tablosuna `adjustment` olarak yeni bir satırla girer.
- `type` yalnızca yukarıdaki üç değerden biri olabilir (CHECK).
- `type = spend` ise `reservation_id` dolu, değilse boş olmalıdır (CHECK).
- Bir tahsis için en fazla bir `expire` satırı olabilir (koşullu UNIQUE: `grant_id`, yalnızca `type = expire` olanlar).
- Bir tahsisin kalan kredisi sıfırın altına düşemez. Bu kural birden çok satıra baktığı için CHECK ile yazılamaz. Uygulama, harcamadan önce tahsis satırlarını kilitler (`SELECT ... FOR UPDATE`) ve kalanı kontrol eder.

Bir harcama iki tahsise bölünürse iki satır yazılır. Örnek: A tahsisinde 20, B'de 500 kredi var, mesaj 32 tutuyor. `A: -20` ve `B: -12` diye aynı `reservation_id` ile iki satır eklenir.

### `tbl_credit_reservations` — kredi rezervleri

Mesaj modele gitmeden önce tahmini kredi burada kenara ayrılır. Kartta otel provizyonu gibi çalışır: kredi henüz düşmemiştir ama başka bir mesaj kullanamaz.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. `chat` bu kimliği `tbl_messages.reservation_id` sütununda saklar. |
| `workspace_id` | uuid | hayır | Çalışma alanı. |
| `message_id` | uuid | hayır | Rezervin ait olduğu `assistant` mesajı. `chat` servisinin verisi, FK değildir. |
| `estimated_amount` | bigint | hayır | Kenara ayrılan tahmini kredi. |
| `actual_amount` | bigint | evet | Cevap bitince hesaplanan gerçek kredi. Yalnızca `settled` durumunda doludur. |
| `status` | text | hayır | `open` (açık), `settled` (kesinleşti), `cancelled` (iptal), `expired` (süresi doldu). |
| `created_at` | timestamptz | hayır | Rezervin açıldığı zaman. |
| `expires_at` | timestamptz | hayır | Bu zamana kadar haber gelmezse rezerv kendiliğinden düşer. |
| `closed_at` | timestamptz | evet | Rezervin kapandığı (kesinleştiği, iptal edildiği ya da süresinin dolduğu) zaman. Açıkken boştur. |

Kurallar:

- `message_id` benzersizdir (UNIQUE). Bir mesaj için tek rezerv olur. Aynı olay iki kez gelse bile ikinci kez kredi düşmez.
- `estimated_amount > 0`, `actual_amount >= 0` (CHECK).
- `status` yalnızca yukarıdaki dört değerden biri olabilir (CHECK).
- `status = settled` ise `actual_amount` dolu, değilse boş olmalıdır (CHECK).
- `status = open` ise `closed_at` boş, değilse dolu olmalıdır (CHECK).
- Durum yalnızca `open` iken değişebilir. Kapanmış rezerv tekrar açılmaz.

### `tbl_outbox` ve `tbl_processed_events`

Sütunları `chat` servisindekiyle aynıdır, bkz. [chat şeması](../chat/SCHEMA.md). `billing`, `tbl_outbox` üzerinden `credit.settled` (ve 2. bölümde ödeme olaylarını) yayınlar. Dinlediği `message.completed`, `message.failed` ve `payment.succeeded` olaylarını işledikten sonra `tbl_processed_events` tablosuna yazar.

## Bakiye nasıl hesaplanır

- **Bir tahsisin kalanı** = tahsisin `amount` değeri + o tahsise ait hareketlerin toplamı (hareketler negatif olduğu için toplam düşer).
- **Kredi (defter bakiyesi)** = süresi geçmemiş tahsislerin kalanlarının toplamı.
- **Kullanılabilir kredi** = kredi − açık ve `expires_at` zamanı geçmemiş rezervlerin `estimated_amount` toplamı.

Yeni bir mesaj kullanılabilir krediye göre kabul edilir ya da reddedilir. Süresi geçmiş tahsis ve rezervler, durumlarını güncelleyen gece işini beklemeden hesap dışında kalır.

## Index'ler

| Index | Hangi soru için |
| --- | --- |
| `tbl_credit_grants (workspace_id, expires_at)` | "Bu çalışma alanının kredileri hangileri, önce hangisi bitiyor?" |
| `tbl_credit_grants (source, source_ref)` (UNIQUE kuralı bunu zaten sağlar) | "Bu ödeme için kredi verildi mi?" |
| `tbl_credit_transactions (grant_id)` | "Bu tahsisten ne kadar düştü?" |
| `tbl_credit_transactions (workspace_id, created_at DESC)` | "Kredi hareketlerimi en yeniden eskiye göster" |
| `tbl_credit_reservations (workspace_id)`, yalnızca `status = open` olanlar | "Bu çalışma alanının açık rezervleri ne kadar?" |
| `tbl_credit_reservations (expires_at)`, yalnızca `status = open` olanlar | "Süresi dolan rezervler hangileri?" (gece işi) |
| `tbl_outbox (created_at)`, yalnızca `published_at IS NULL` olanlar | "Gönderilmeyi bekleyen olaylar hangileri?" |

## Akışlar

### Rezerv açma (chat → billing, HTTP)

1. `chat`, mesaj kimliği ve tahmini krediyle rezerv ister.
2. `billing` aynı çalışma alanı için aynı anda tek bir rezerv işlemi yürüsün diye çalışma alanına özel bir kilit alır. Böylece iki mesaj aynı krediyi birlikte ayıramaz.
3. Kullanılabilir kredi yetmezse rezerv açılmaz, `chat`'e "kredi yetersiz" döner ve model çağrılmaz.
4. Yetiyorsa `status = open` olan bir satır eklenir, rezerv kimliği `chat`'e döner.

### Kesinleştirme (`message.completed` olayı)

1. `billing` olayı dinler. `tbl_processed_events` tablosunda varsa durur.
2. Rezerv `open` değilse (zaten kesinleşmiş ya da iptal edilmişse) durur.
3. Gerçek kredi, süresi en erken dolan tahsisten başlanarak düşülür. Gerekirse birden çok `spend` satırı yazılır.
4. Rezerv `settled` olur, `actual_amount` ve `closed_at` dolar.
5. `credit.settled` olayı `tbl_outbox` tablosuna, olay da `tbl_processed_events` tablosuna yazılır.
6. 3–5. adımlar aynı transaction içindedir: ya hepsi olur ya hiçbiri.

### İptal (`message.failed` olayı)

Rezerv `cancelled` olur, `closed_at` dolar. Kredi düşülmez.

### Gece işi

- `expires_at` zamanı geçmiş `open` rezervler `expired` olur.
- `expires_at` zamanı geçmiş ve kalanı sıfırdan büyük tahsisler için kalan miktar kadar bir `expire` satırı yazılır.

## Verilen kararlar

- Kredi girişi ve kredi düşüşü ayrı tablolarda tutulur. Girişler her zaman pozitif, düşüşler her zaman negatiftir.
- Her düşüş, hangi tahsisten düştüğünü gösterir. Süresi en erken dolan tahsis önce harcanır.
- Kredi miktarları tam sayıdır (`bigint`). Float kullanılmaz.
- Mesajın hangi modelle üretildiği ve dolar maliyeti burada tutulmaz. Bunlar `usage` servisinin işidir. `billing` yalnızca kaç kredi düştüğünü bilir.
- Başka servislerin kimlikleri (`workspace_id`, `message_id`) sütun olarak tutulur ama FK değildir.

## Açık sorular

- 1 kredi neye eşittir (kredi birimi)? Şema bu karardan bağımsızdır.
- Gerçek kredi tutarı olaya nereden gelecek? `chat` yalnızca token sayılarını gönderiyor. Seçenekler: LiteLLM'in hesapladığı maliyet `model` → `chat` yoluyla olaya eklenir, ya da `billing` model fiyatlarının bir kopyasını tutar. Olay şemaları yazılırken karar verilecek.
- Gerçek kredi tahmini krediden fazla çıkar ve kullanılabilir kredi yetmezse ne olacak? (Öneri: kalan kadar düşülür, fark kayda geçer, açık kapatılmaz.)
- Süresi dolmuş bir rezerv için `message.completed` geç gelirse ne olacak? (Öneri: yine kesinleştirilir, çünkü sağlayıcıya ödeme yapılmıştır.)
- Rezervin geçerlilik süresi ne kadar olacak? (Öneri: en uzun cevap süresinden biraz fazla, ör. 5 dakika.)
- Ek paket kredisinin bir son kullanma tarihi olacak mı, yoksa süresiz mi?
- `trial` kaynağı ne için kullanılacak? Anonim ilk mesaj krediye dokunmuyor (deneme hakkı düşüyor). Bu kaynak üyelere hediye kredi için mi olacak?
- `tbl_processed_events` ve gönderilmiş `tbl_outbox` kayıtları ne kadar süre saklanacak?
