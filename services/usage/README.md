# usage servisi

Durum: `usage-worker` mesaj olaylarını dinliyor ve her cevabın kullanımını kaydediyor (#110). Yöneticinin panelden yaptığı denemeleri ("Dene") de kaydediyor (#406, #407). Hesap silinince o hesabın kayıtlarını isimsiz yapıyor (#197). Panelin Sistem sağlığı sayfası için bütün servislerin, RabbitMQ'nun, LiteLLM'in ve Keycloak'ın durumunu topluyor (#341). API'de panelin okuyacağı beş rapor var: harcama özeti (`GET /v1/admin/usage/summary`, #430), istek kayıtları (`GET /v1/admin/usage/requests`, #431), cevap süreleri (`GET /v1/admin/usage/performance`, #335), kullanıcıya göre kullanım (`GET /v1/admin/usage/workspaces`, #335) ve sağlayıcı anahtarlarının harcaması (`GET /v1/admin/usage/keys`, #908). Hepsini yalnızca admin çağırabilir.

## Sorumluluk
Kullanım olaylarını toplar, maliyet ve analiz özetlerini üretir, admin raporlarını sunar. Mesaj içeriği görmez.

## Sahip olduğu veri
ham kullanım kayıtları, günlük özetler, işlenmiş olaylar, silinmiş hesapların listesi. Ayrıntılar: [SCHEMA.md](SCHEMA.md)

## Yayınladığı olaylar
yok, sadece dinler

## Dinlediği olaylar
message.completed, message.failed, model.tried, media.completed, media.failed, user.deleted

Medya olaylarını `media-jobs` yayınlıyor. Kaynağı `media`, kimliği iş kimliği olan bir kayıt yazılıyor. Token fiyatlı görselde birim alanları boş kalıyor, birim fiyatlı modelde token alanları.

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.

## Çalıştırma

Kökte bir kez `uv sync --all-packages` çalıştırılır. Servis şu komutla açılır:

```
uv run uvicorn --factory usage_service.main:app_from_env --reload
```

`.env`'de `USAGE_DATABASE_URL`, `KEYCLOAK_URL`, `KEYCLOAK_ISSUER` ve sistem sağlığı için sorulan parçaların adresleri olmalı, örnekleri `.env.example`'da. Keycloak adresleri yöneticinin token'ını doğrulamak için gerekli. Worker ve migration Keycloak'ın ve parçaların adreslerini istemez. Windows'ta `--reload` gerekli. O olmadan uvicorn, psycopg'nin desteklemediği bir olay döngüsü açıyor.

Sonra `http://127.0.0.1:8000/health` adresi `{"status": "ok"}` döner. `/ready` adresi veritabanına ulaşılıp ulaşılmadığını söyler, ulaşılamıyorsa `503` döner. Testler kökte `uv run pytest` ile çalışır.

## Harcama özeti

`GET /v1/admin/usage/summary?from=2026-12-01&to=2026-12-18` seçilen günlerin toplamını, günlerini ve modellerini döner. Alanların anlamı [sözleşmede](../../contracts/openapi/usage.yaml) yazıyor.

- Günler İstanbul saatine göre ayrılır ve iki uç da aralığa dahildir. Aralık en fazla 92 gün olabilir. Kaydı olmayan günün sayıları 0 gelir.
- Sayılar günlük özet tablosundan (`tbl_usage_daily`) okunur. Toplam, günler ve modeller aynı satırlardan hesaplandığı için birbirini tutar. Yalnızca son kaydın zamanı ham kayıtlardan okunur.
- `exclude_model_id` ile verilen modeller hiçbir sayıya girmez. Panel sahte modelleri böyle ayırır, çünkü hangi modelin sahte olduğunu yalnızca `model` servisi bilir. İstek kayıtları listesi de aynı parametreyi alır.
- Yönetici denemeleri harcamaya girer, istek ve hata sayısına girmez. Onların sayısı `admin_count`'ta, tutarı `admin_cost`'tadır.

SQL'i `adapters/usage_reports.py`, hesabı `domain/usage_summary.py` dosyasında. `tests/test_usage_summary_api.py` özetin ham kayıtların toplamına eşit olduğunu gerçek PostgreSQL'de dener.

## Cevap süreleri ve hata nedenleri

`GET /v1/admin/usage/performance?from=2026-12-01&to=2026-12-18` panelin Analitik sayfası içindir (#335).

- Ortanca süreyi ve yavaş isteklerin süresini (p95) döner. Günlük özetten ortanca çıkmadığı için ham kayıtları okur.
- Sohbet ile görselin süresi ayrıdır. Görsel çok daha uzun sürdüğü için ikisinin ortancası bir şey anlatmazdı.
- Hata veren ve durdurulan istek süreye girmez. Yedeğe geçen istek genel süreye girer, modelin süresine girmez, çünkü içinde ilk modelin beklemesi de vardır.
- Her sorgunun 1,5 saniyelik sınırı var. Panel cevabı 5 saniye bekliyor, vazgeçtiği sorgunun veritabanında sürmesini istemiyorum. Sınır aşılırsa uç `range_too_slow` döner. Kayıtlar çoğalıp bu sık görülürse süreleri günlük özete almam gerekir.

SQL'i `adapters/performance_reports.py` dosyasında, denemeleri `tests/test_performance_api.py` dosyasında.

## Kullanıcıya göre kullanım

`GET /v1/admin/usage/workspaces?from=2026-12-01&to=2026-12-18` en çok istek yapan 50 üyeyi döner (#335). Geri kalan üyeler, misafirler ve silinmiş hesaplar birer toplamdır.

- Çalışma alanının kimliğini dönen tek uç budur. Adı `account` bilir, panel ona sorar.
- Sayılar günlük özetten okunur, bütün satırların toplamı harcama özetine eşittir.
- Silinen hesabın geç gelen kaydı en fazla bir saat kendi kimliğiyle durur. Sorgu `tbl_deleted_accounts`'a da baktığı için o kayıt burada hemen "silinmiş hesaplar" toplamına girer.

SQL'i `adapters/workspace_reports.py` dosyasında, denemeleri `tests/test_workspace_usage_api.py` dosyasında.

## Denemelerin dökümü

`GET /v1/admin/usage/trials?from=2026-12-01&to=2026-12-23` özetteki `admin_cost` tutarının nereye gittiğini döner (#849). Her işin bir satırı vardır: panelden yapılan denemeler, soru setleri, yönlendirme soruları, sohbet özetleri ve ölçüm betikleri. Ölçüm betiklerinde her ölçüm ayrı satırdır.

- Günlük özette işin türü ve ölçümün adı yok, bu yüzden ham kayıtlar okunur. Bu kayıtları yalnızca yönetici işleri oluşturur, sayıları azdır.
- Bir ölçümün isteklerini tek tek görmek için istek kayıtlarına `run_name` verilir.

SQL'i `adapters/trial_reports.py` dosyasında. `tests/test_trial_usage_api.py` toplamın özetle aynı olduğunu da dener.

## Sistem sağlığı

`GET /v1/admin/usage/system-health` panelin Sistem sağlığı sayfası içindir (#341). Öteki uçlardan farkı, kayıtlardan okumaması. Nedenleri [ADR 0023](../../docs/adr/0023-sistem-sagligi.md) belgesinde.

- İstek gelince altı servisin `/status` ucuna, RabbitMQ'ya, LiteLLM'e ve Keycloak'a aynı anda sorar. Cevabı saklamaz.
- Her soru en fazla 4 saniye sürer ve tekrar denenmez. Bir parça cevap vermese de uç `200` döner.
- Durumu çıkaran kurallar `domain/system_health.py` dosyasında, soruları soran kod `adapters/system_probes.py` dosyasında.
- Cevap vermeyen parça log'a `system_health.not_healthy` ya da `http_client.attempt_failed` olarak yazılır.

## İstek kayıtları

`GET /v1/admin/usage/requests?from=2026-12-18&to=2026-12-18&status=failed` ham kayıtları (`tbl_usage_records`) en yeniden eskiye listeler. Süzgeçlerin anlamı [sözleşmede](../../contracts/openapi/usage.yaml) yazıyor.

- Cevapta mesaj içeriği, kullanıcı, çalışma alanı ve mesaj kimliği yoktur. İsteği kimin yaptığını yalnızca türüyle söyler (`origin`): üye, misafir, silinmiş hesap ya da yönetici.
- Sayfa imleci son kaydın zamanını ve kimliğini taşır. Aynı anda biten kayıtları kimlik ayırır, bu yüzden sayfalar arasında kayıt atlanmaz ve tekrar etmez.
- Tarih aralığı İstanbul'da ilk günün başından son günün sonuna kadardır. Sorgu bu iki anı `occurred_at` ile karşılaştırır, böylece sütunun index'i kullanılabilir.

SQL'i `adapters/usage_requests.py` dosyasında. `tests/test_usage_requests_api.py` listenin özetle aynı toplamı verdiğini de dener.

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

Önbellek kazancını ekleyen migration (`4e8b1d7c2f60`) eski günleri ham kayıtlardan dolduruyor. Onu da `usage-worker` kapalıyken çalıştırıyorum. Açık kalan eski worker hata almaz, ama yazdığı kayıtların önbellek sayıları özete girmez.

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
- İki yılı dolan ham kullanım kayıtlarını siler. Kayıtlar 500'er 500'er silinir, bu yüzden tablo uzun süre kilitli kalmaz. Silinen kayıt sayısı log'a yazılır. Günlük özetler kalır, harcama sayfaları eski günleri de gösterir. İstek listesi ve cevap süreleri ham kayıttan okunduğu için iki yıldan geriye gitmez.
- 90 günden eski `tbl_processed_events` kayıtlarını siler.
- 3 yılı dolan `tbl_deleted_accounts` satırlarını siler.

Açılış ve kapanış düzeni bütün worker'larda aynı, `libs/platform` içindeki `run_worker` kurar.

## Docker

İmaj repo kökünden derlenir:

```
docker build -f services/usage/Dockerfile -t codit-usage .
```

İmaja yalnızca usage'ın ve `codit_platform`'un bağımlılıkları girer. Servis `app` kullanıcısıyla çalışır, Docker sağlığı `/health`'ten kontrol eder. CI her PR'da imajı derleyip `/health`'i dener. Compose'da `apps` profiliyle açılır. Traefik `/v1/admin/usage/` ile başlayan istekleri bu servise gönderir. Servisin portu bilgisayara açık değildir.

## Import kuralları

Bu klasördeki `ruff.toml` dosyası diğer servislerin paketlerini yasaklar. Katmanların kuralları `usage_service/<katman>/ruff.toml` dosyalarındadır. Alt klasördeki `ruff.toml` üstteki yasak listesini devralmadığı için diğer servislerin yasağı her katman dosyasında tekrar yazılıdır.
