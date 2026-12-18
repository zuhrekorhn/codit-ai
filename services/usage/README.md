# usage servisi

Durum: `usage-worker` mesaj olaylarını dinliyor ve her cevabın kullanımını kaydediyor (#110). Yöneticinin panelden yaptığı denemeleri ("Dene") de kaydetmeye hazır (#406), `model` bu olayı #407'de göndermeye başlayacak. Hesap silinince o hesabın kayıtlarını isimsiz yapıyor (#197). API'de şimdilik yalnızca `GET /health` ve `GET /ready` uçları var. Dashboard ve istek kayıtlarının uçlarını [sözleşmede](../../contracts/openapi/usage.yaml) tanımladım (#15), kodlarını #333'te yazacağım. O zamana kadar bu adresler `404` döner.

## Sorumluluk
Kullanım olaylarını toplar, maliyet ve analiz özetlerini üretir, admin raporlarını sunar. Mesaj içeriği görmez.

## Sahip olduğu veri
ham kullanım kayıtları, günlük özetler, işlenmiş olaylar, silinmiş hesapların listesi. Ayrıntılar: [SCHEMA.md](SCHEMA.md)

## Yayınladığı olaylar
yok, sadece dinler

## Dinlediği olaylar
message.completed, message.failed, model.tried, media.completed, media.failed, user.deleted

Medya olaylarının işleyicisi henüz yok, onları Faz 8'de yazacağım. Şu an hiçbir servis medya olayı yayınlamıyor.

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.

## Çalıştırma

Kökte bir kez `uv sync --all-packages` çalıştırılır. Servis şu komutla açılır:

```
uv run uvicorn --factory usage_service.main:app_from_env --reload
```

`.env`'de `USAGE_DATABASE_URL` olmalı, örneği `.env.example`'da. Windows'ta `--reload` gerekli. O olmadan uvicorn, psycopg'nin desteklemediği bir olay döngüsü açıyor.

Sonra `http://127.0.0.1:8000/health` adresi `{"status": "ok"}` döner. `/ready` adresi veritabanına ulaşılıp ulaşılmadığını söyler, ulaşılamıyorsa `503` döner. Testler kökte `uv run pytest` ile çalışır.

## Tutar nasıl ayrılıyor?

Kodu `domain/cost.py` dosyasında. Her kayıtta üç tutar var: toplam maliyet, onun kullanıcıdan alınmayan kısmı (`platform_cost`) ve tahmine dayanan kısmı (`estimated_cost`). Hatanın, misafirin ve yönetici denemesinin tamamı platform gideridir. `cost_notes` tutarın neden tahmini ya da eksik olduğunu söyler. Bu notları taşımayan eski olaylarda notu `usage` kaydın kendisinden çıkarıyor. Emin olamadığım tutarı "bilinmiyor" sayıyorum, çünkü fazladan bir uyarı gizli kalan bir harcamadan iyidir.

## Veritabanı ve migration

usage kendi `usage` veritabanına `USAGE_DATABASE_URL` adresiyle bağlanır. Örneği kökteki `.env.example` dosyasında. Ayar `usage_service/config.py` içindeki `UsageSettings` sınıfında.

Tablolar `usage_service/adapters/tables.py` dosyasında tanımlanır, migration dosyaları `migrations/versions/` klasöründe durur. Dört tablo var: ham kayıtlar, günlük özet, işlenmiş olaylar ve silinmiş hesaplar. Kuralları [SCHEMA.md](SCHEMA.md)'de yazıyor, `tests/test_tables.py` onları gerçek PostgreSQL'de deniyor. Komutlar ve kurallar chat'tekiyle aynı ([services/chat/README.md](../chat/README.md), "Veritabanı ve migration"), yalnızca yol değişir:

```
uv run alembic -c services/usage/pyproject.toml upgrade head
```

Servisi `docker compose` ile açınca bu komutu elle çalıştırmam gerekmez. Compose'daki `usage-migrate` adımı aynı komutu servisin imajıyla çalıştırır ve servis bu adım bitince açılır (`infra/README.md`, "Traefik" bölümü).

Platform giderini ekleyen migration (`e8a4c2d71b96`) çalışırken eski `usage-worker` açık kalmamalı. Önce `docker compose stop usage-worker` ile durduruyorum, olaylar bu sırada kuyrukta bekliyor. Yeni sütunların varsayılan değeri yok. Unutulan eski bir worker bu yüzden hata alır, tutarı kesinmiş gibi yazmaz. Migration sonunda özet ile ham kayıtların toplamını karşılaştırıyor, fark varsa kendini geri alıyor.

`tests/test_migrations.py` migration'ları boş bir veritabanına uygular, geri alır, yeniden uygular ve sonucu `tables.py` ile karşılaştırır.

## Worker

Kullanımı `usage-worker` adlı arka plan süreci kaydeder. `usage.events` kuyruğunu dinler. Bir mesaj ya da deneme olayı gelince şu adımlar tek bir transaction içinde olur:

1. Olayın kimliği `tbl_processed_events` tablosuna yazılır. Kimlik zaten varsa olay atlanır.
2. Olaydaki sayılar `tbl_usage_records` tablosuna bir satır olarak eklenir.
3. O günün özet satırı (`tbl_usage_daily`) yoksa açılır, varsa sayıları artırılır.

Bir adım hata verirse üçü de geri alınır. Bu yüzden özet ham kayıtlarla hep aynı toplamı gösterir.

| Dosya | Görevi |
| --- | --- |
| `worker.py` | Hangi olayı hangi kodun işlediğini söyler ve kuyruğu dinler. |
| `adapters/message_events.py` | Mesaj olayının içeriğini kontrol eder ve kullanım kaydına çevirir. |
| `adapters/try_events.py` | Aynısını yöneticinin denemesi için yapar. |
| `domain/usage_record.py` | Kullanım kaydı. Günü İstanbul saatine göre bulur, hata veren kaydın maliyetini kayıp sayar. |
| `application/record_usage.py` | Önce ham kaydı, sonra günlük özeti yazdırır. |
| `adapters/usage_records.py` | İki yazmanın SQL'i. |
| `application/delete_account.py` | Silinen hesabı listeye yazdırır ve kayıtlarını isimsiz yaptırır. |
| `adapters/deleted_accounts.py` | İsimsizleştirmenin SQL'i. |
| `adapters/cleanup.py` | Saatte bir çalışan temizlik adımları. |

İçeriği sözleşmeye uymayan bir olay tekrar denenmez, doğrudan ölü mektup kuyruğuna gider. Log'a yalnızca uymayan alanların adı yazılır.

Worker'ın `USAGE_DATABASE_URL` ve `RABBITMQ_URL` ayarlarına ihtiyacı var. Yerelde şu komutla açılır:

```
uv run python -m usage_service.worker
```

`user.deleted` gelince worker o hesabın ham kayıtlarındaki kullanıcı ve çalışma alanı kimliğinin yerine sabit bir "silinmiş hesap" kimliği yazar. Günlük özet satırlarını da silinmiş hesapların ortak satırına ekler. Sayılar ve maliyet değişmez. Kural [SCHEMA.md](SCHEMA.md#hesap-silme)'de.

Worker saatte bir temizlik de yapar:

- Hesap silindikten sonra gelmiş kayıtları bulur ve onları da isimsiz yapar. Son 90 günde silinen hesaplara bakar.
- 90 günden eski `tbl_processed_events` kayıtlarını siler.
- 3 yılı dolan `tbl_deleted_accounts` satırlarını siler.

Açılış ve kapanış düzeni bütün worker'larda aynı, `libs/platform` içindeki `run_worker` kurar.

## Docker

İmaj repo kökünden derlenir:

```
docker build -f services/usage/Dockerfile -t codit-usage .
```

İmaja yalnızca usage'ın ve `codit_platform`'un bağımlılıkları girer. Servis `app` kullanıcısıyla çalışır, Docker sağlığı `/health`'ten kontrol eder. CI her PR'da imajı derleyip `/health`'i dener. Compose'da `apps` profiliyle açılır. Traefik'te yolu yok, servis dışarıdan çağrılmıyor. Admin raporlarının uçları yazılınca yolu da eklenecek.

## Import kuralları

Bu klasördeki `ruff.toml` dosyası diğer servislerin paketlerini yasaklar. Katmanların kuralları `usage_service/<katman>/ruff.toml` dosyalarındadır. Alt klasördeki `ruff.toml` üstteki yasak listesini devralmadığı için diğer servislerin yasağı her katman dosyasında tekrar yazılıdır.
