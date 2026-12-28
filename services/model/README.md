# model servisi

Durum: `POST /internal/completions/estimate` (#104), `POST /internal/completions` (#105) ve `POST /internal/completions/{message_id}/cancel` (#163) çalışıyor. İlki model seçip en kötü durumdaki maliyeti dönüyor, ikincisi cevabı akıtıp gerçek maliyeti bildiriyor, üçüncüsü akan cevabı durduruyor. Üçünü de yalnızca `chat` çağırabiliyor. `/v1/models` uçları kullanıcıya seçebileceği modelleri gösteriyor. `/v1/admin/` altındaki uçlarla admin katalogu, fiyatları ve yönlendirme kurallarını yönetiyor. Katalogda şimdilik yalnızca sahte modeller var.

## Sorumluluk
Model kataloğu ve fiyatları, router kuralları, metin modelleri için LiteLLM adaptörü, eval sonuçları. Görsel ve video sağlayıcılarını `media-jobs` çağırır.

## Sahip olduğu veri
modeller, fiyatlar, yönlendirme kuralları, eval çalışmaları. Ayrıntılar: [SCHEMA.md](SCHEMA.md)

Modelleri karşılaştırdığım soru setleri veritabanında değil repoda, [evals/](evals/README.md) klasöründe duruyor.

## Yayınladığı olaylar
`model.tried`: yönetici panelden bir modeli denedi. `usage` bunu yönetici harcaması olarak kaydeder. Planlanan diğerleri: `model.added`, `model.deactivated`, `model.price_changed`.

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.

## Çalıştırma

Kökte bir kez `uv sync --all-packages` çalıştırılır. Servis şu komutla açılır:

```
uv run uvicorn --factory model_service.main:app_from_env --reload
```

`.env`'de `MODEL_DATABASE_URL`, `MODEL_REDIS_URL`, `LITELLM_URL`, `LITELLM_MODEL_KEY`, `LITELLM_PROVIDER_KEYS_KEY`, `KEYCLOAK_URL` ve `KEYCLOAK_ISSUER` olmalı, örnekleri `.env.example`'da. Windows'ta `--reload` gerekli. O olmadan uvicorn, psycopg'nin desteklemediği bir olay döngüsü açıyor ve veritabanı isteyen uçlar `500` dönüyor.

Sonra `http://127.0.0.1:8000/health` adresi `{"status": "ok"}` döner. `/ready` adresi veritabanına ve Redis'e ulaşılıp ulaşılmadığını söyler, ulaşılamıyorsa `503` döner. Testler kökte `uv run pytest` ile çalışır.

## Veritabanı ve migration

model kendi `model` veritabanına `MODEL_DATABASE_URL` adresiyle bağlanır. Örneği kökteki `.env.example` dosyasında. Ayar `model_service/config.py` içindeki `ModelSettings` sınıfında.

Tablolar `model_service/adapters/tables.py` dosyasında tanımlanır, migration dosyaları `migrations/versions/` klasöründe durur. Komutlar ve kurallar chat'tekiyle aynı ([services/chat/README.md](../chat/README.md), "Veritabanı ve migration"), yalnızca yol değişir:

```
uv run alembic -c services/model/pyproject.toml upgrade head
```

Servisi `docker compose` ile açınca bu komutu elle çalıştırmam gerekmez. Compose'daki `model-migrate` adımı aynı komutu servisin imajıyla çalıştırır ve servis bu adım bitince açılır (`infra/README.md`, "Traefik" bölümü).

`tests/test_migrations.py` migration'ları boş bir veritabanına uygular, geri alır, yeniden uygular ve sonucu `tables.py` ile karşılaştırır. Admin'in yapacağı değişikliklerin kaydı `tbl_audit_logs` tablosunda duracak (ADR 0008). Tabloyu ve korumalarını `codit_platform.audit` açıyor. Kaydı admin uçları yazar, ör. model ekleme `model.created` satırını yazar. Kayıtları `GET /v1/admin/model/audit-logs` ucu döner, yalnızca admin okuyabilir.

`tests/test_tables.py` veritabanının bozuk kaydı reddettiğini dener, ör. fiyatı eksi olan ya da cevap sınırı yazılmamış bir model.

### Worker

model'in bir de arka plan süreci var: `model-worker`. Giden kutusundaki (`tbl_outbox`) olayları RabbitMQ'ya taşıyor ve gönderileli 7 gün olan olayları saatte bir siliyor. Kod `model_service/worker.py` dosyasında, ayarları `config.py` içindeki `ModelWorkerSettings` sınıfında. `MODEL_DATABASE_URL`, `MODEL_REDIS_URL`, `RABBITMQ_URL`, `LITELLM_URL` ve `LITELLM_MODEL_KEY` ayarlarına ihtiyacı var. Yöneticinin başlattığı soru setlerini de bu süreç sorar (aşağıda, "Soru setini çalıştırmak"). Docker'da API'yle aynı imajı kullanır, yalnızca komutu farklıdır. Elle şöyle açılır:

```
uv run python -m model_service.worker
```

Açılışı, kapanışı ve hata alınca yeniden başlaması chat'in worker'ıyla aynı ([services/chat/README.md](../chat/README.md), "Worker").

### Başlangıç verisi

Boş bir kataloğu şu komut doldurur:

```
uv run python -m model_service.seed
```

Komut LiteLLM'deki yedi sahte metin modelini, fiyatlarını, `default` ve `trial` kurallarını ekler. İki kural da `fake-chat`'i gösterir. Bir de açık gelen sahte görsel modeli `fake-image` ekler: 1 milyon token için 5 $ giriş ve 30 $ çıkış fiyatı, altı satırlık ölçülmüş boyut tablosu (sayılar sahte sağlayıcınınkiyle aynı) ve onu gösteren `image` kuralı. Hataları denemek için yedi sahte görsel modeli daha (`fake-image-no-usage`, `-reject`, `-slow`, `-error`, `-busy`, `-cut`, `-hang`) aynı fiyat ve tabloyla kapalı gelir. Birini denemek için önce panelden açılır, sonra görsel kuralına seçilir. `fake-chat` ve `fake-detailed` açık gelir. Diğerleri kapalı gelir, yoksa kullanıcının model listesinde görünürlerdi. Modellerin ne yaptıkları `infra/README.md`'de yazıyor. Var olan kayda dokunmaz, yani tekrar çalıştırmak zararsızdır. `docker compose` ile açınca `model-seed` adımı onu kendisi çalıştırır. Komutu migration'a koymadım, çünkü migration canlıda da çalışacak ve sahte modeller canlıya gitmemeli. Fiyatları gerçek değil, maliyet hesabını deneyebilmek için yazdım.

### Gerçek modeller

Gerçek modelleri `seed` eklemez, onları panelden eklerim. Yeni bir kurulumda şu değerleri girerim:

| Model | Geçitteki adı | Bağlam penceresi | En uzun cevap | Düşünme ayarı |
|---|---|---|---|---|
| Terra (`gpt-6-1-terra`) | `openai/gpt-6.1-terra` | 280.000 | 16.000 | Kısa (`low`) |
| Luna (`gpt-6-luna`) | `gpt-6-luna` | 280.000 | 16.000 | Düşünmesin (`none`) |
| Sol (`gpt-6-2-sol`) | `openai/gpt-6.2-sol` | 280.000 | 16.000 | Kısa (`low`) |

En uzun cevabı 16.000 token'da tutuyorum, çünkü kredi mesajdan önce en uzun cevaba göre ayrılıyor. Pencere 280.000 olunca girişe 264.000 token kalıyor. OpenAI 272.000 token'ı geçen girişte zamlı fiyat alıyor, üç modelde de bu sınırın altında kalıyorum.

Panel düşünme ayarı seçilmeden model eklemez, ayar bu yüzden unutulup boş kalmaz. `default` ve `trial` kurallarında birinci tercih Terra, yedek Luna. Sol hiçbir kuralda yok, onu yalnızca üye elle seçer. Sol `none` ayarını desteklemiyor.

## Kullanıcının gördüğü modeller

`GET /v1/models` sohbette seçilebilen modelleri döner. Listeyi ada göre site sıralar, çünkü tarayıcı Türkçe alfabeyi biliyor. Listede yalnızca aktif metin modelleri olur. `GET /v1/models/{model_id}` tek bir modeli döner ve sonradan kapatılmış modeli de bulur. Site eski bir cevabın hangi modelle yazıldığını bu uçtan öğrenir. Hiç açılmamış model `404` alır, çünkü onunla yazılmış bir cevap olamaz.

İki uç da yalnızca kullanıcıya gösterilecek alanları döner. Fiyat, geçit adı ve durum cevapta yoktur. Uçlar `api/models.py` dosyasında, kurallar `application/browse_models.py` dosyasında.

## Katalog uçları

Admin modelleri `GET /v1/admin/models` ile listeler, `GET /v1/admin/models/{model_id}` ile tek tek okur. Uçlar `api/admin_models.py` dosyasında, sorgular `adapters/managed_models.py` dosyasında. Test, aktif ve pasif bütün modeller döner. Cevapta modelin şu anki fiyatı ve kullanıldığı kurallar da bulunur.

`POST /v1/admin/models` yeni model ekler. Model `test` durumunda başlar ve kullanıcılara görünmez. Model, ilk fiyatı ve denetim kaydı tek transaction'da yazılır. Aynı `code` ya da aynı geçit adı varsa uç `409` döner. Buna önceden bakmıyorum, benzersizlik kuralını veritabanı uyguluyor. Böylece aynı anda gelen iki istekten yalnızca biri modeli ekleyebiliyor.

`PATCH /v1/admin/models/{model_id}` gönderilen alanları değiştirir. `/activate` ve `/deactivate` uçları modeli açar ve kapatır. Neyin değişebileceğini söyleyen kurallar `domain/model_change.py` dosyasında. Kuralda kullanılan model kapatılamaz, uç `409 model_in_use` döner.

`POST /v1/admin/providers/{provider}/deactivate` bir sağlayıcının bütün aktif modellerini birlikte kapatır, `/activate` yalnızca birlikte kapatılanları geri açar. Uçlar `api/admin_providers.py`, kuralları `domain/provider_change.py` dosyasında. Modellerden biri bile kuralda kullanılıyorsa hiçbiri kapanmaz ve uç `409 provider_in_use` döner. Boyut tablosu hazır olmayan görsel modeli açılmaz ama diğerlerini durdurmaz.

`GET /v1/admin/providers` sağlayıcıların kayıtlı anahtarlarını adlarıyla döner. `POST /v1/admin/providers/{provider}/keys` yeni bir anahtar ekler, bir sağlayıcının en çok üç anahtarı olur. `PUT /v1/admin/providers/{provider}/key` ilk anahtarı kaydeder ya da değiştirir, `DELETE` sağlayıcının modellerini kapatıp bütün anahtarlarını siler. `PATCH /v1/admin/providers/{provider}/keys/{key_id}` tek bir anahtarın adını, kendisini ya da açık olup olmadığını değiştirir, `DELETE` yalnızca onu siler. Açık bir modeli başka anahtar açmıyorsa ikisi de `409 models_would_close` ile modelleri sayar ve yönetici `close_models` gönderene kadar bekler. `GET /v1/admin/providers/{provider}/key-models` her anahtarın hangi modelleri açtığını söyler. İsteğin hangi anahtarla gittiği aşağıda, "Anahtarın seçimi" bölümünde. Anahtar LiteLLM'in veritabanında şifreli durur, bizim veritabanımıza yazılmaz ve hiçbir cevapta geri dönmez. Kaydetmeden önce onu sağlayıcının ücretsiz model listesi ucunda deniyorum. Geçersiz anahtar çalışanın yerine geçmez. Adresler `adapters/provider_key_check.py` içinde sabittir. Yeni bir sağlayıcı eklemek için oraya, `domain/provider_key.py` listesine ve `infra/litellm/keys.py`'deki izinli uçlara satır eklenir.

`GET /v1/admin/known-models` sağlayıcıların modellerini fiyatlarıyla döner, panel model ekleme formunu bununla dolduruyor. `adapters/litellm_known_models.py` LiteLLM'in iki listesini birleştirir: anahtarın açtığı modeller ve LiteLLM'in fiyat listesi. Fiyatlar float okunmaz ve yuvarlanmaz. Bilinmeyen ya da fiyat alanlarımıza sığmayan fiyat boş gelir. Sağlayıcının kapattığı modeller kapanış tarihiyle (`closes_at`) döner, panel onları önermez. Duyurulan fiyat günü gelince burada uygulanır, çünkü LiteLLM liste her yenilendiğinde eski fiyata dönebiliyor. `reasoning_efforts` modelin kabul ettiği düşünme ayarlarını söyler, panel yalnızca onları gösterir. Yeni Gemini modellerinde `none` yer almaz, çünkü LiteLLM onu reddetmeden en kısa düşünmeye çeviriyor ve düşünme kapanmıyor. DeepSeek'te de `medium` yok, çünkü DeepSeek onu en uzun düşünmeye çeviriyor.

`GET /v1/admin/known-models/second-price` bir modelin fiyatını OpenRouter'ın herkese açık listesinden okur. LiteLLM'in listesinde hata olabildiği için fiyatı iki kaynaktan karşılaştırıyorum. OpenRouter aynı modeli birçok barındırıcıdan sunar, ben yalnızca sağlayıcının kendi satırına bakıyorum. O satır yoksa ya da fiyat bizim alanlarımıza çevrilemiyorsa cevap boş gelir. Kodu `adapters/openrouter_prices.py` dosyasında. OpenRouter'a anahtar, kullanıcı bilgisi ya da iz numarası gitmez, yalnızca modelin adı gider.

Modelin düşünme ayarı `reasoning_effort` alanında durur. `PATCH`'te `null` gönderilirse ayar boşalır, alan hiç gönderilmezse aynı kalır. Ayarın modele nasıl gittiği aşağıda, "Düşünme ayarı" bölümünde yazıyor.

Değiştirilebilen bir alan eklerken onu `adapters/managed_models.py` dosyasındaki `_AUDITED` listesine de yazmak gerekir. Listede olmayan alan kaydedilmez ve uç hata da vermez.

Bu üç uç önce modelin satırını kilitler, sonra modeli ve kurallarını okur. Kilitlemeden okusaydım, kontrolden hemen sonra yazılan bir kural pasif modeli gösterebilirdi. Kural yazan uç da aynı satırı kilitler. Hiçbir şey değişmediyse denetim kaydı da yazılmaz.

### Fiyatlar

`GET /v1/admin/models/{model_id}/prices` modelin bütün fiyatlarını en yeniden eskiye döner. Her fiyatın yanında durumu yazar: geçmiş, şu anki ya da planlanmış. Durum saklanmaz, istek geldiğinde hesaplanır.

`POST` aynı adrese yeni bir fiyat ekler, eski fiyat değişmez. Yeni fiyat en erken bir dakika sonra başlar. Başlangıç gönderilmezse de bir dakika sonrası yazılır. Kurallar `domain/price_history.py` dosyasında, sorgular `adapters/managed_prices.py` dosyasında.

2100 yılı ve sonrası reddedilir. PostgreSQL 10000 yılını saklayabiliyor ama Python okuyamıyor. Böyle bir fiyat kaydedilseydi o modelin cevap istekleri de hata verirdi.

`DELETE /v1/admin/models/{model_id}/prices/{price_id}` yalnızca henüz başlamamış fiyatı siler. Başlamış fiyat bir mesajda kullanılmış olabilir, bu yüzden uç `409 price_already_effective` döner. Fiyatın başlayıp başlamadığına silme komutunun kendisi bakar. Önce okuyup sonra silseydim fiyat tam arada başlayabilirdi.

Denetim kaydında fiyatın kimliği, başlangıcı ve tutarları bulunur. Kaydın hedefi modeldir, böylece bir modelin bütün geçmişi tek kimlikle aranır.

#### Listedeki fiyat değişince

`model-worker` saatte bir katalogdaki fiyatları LiteLLM'in listesiyle karşılaştırır (#337). Kodu `application/update_prices.py` dosyasında, kuralları [ADR 0019](../../docs/adr/0019-fiyatlarin-kendiliginden-guncellenmesi.md)'dadır. Olağan değişikliği kendisi kaydeder. Bir ücret iki kattan çok arttıysa, yarıdan çok düştüyse ya da sıfır olduysa önce OpenRouter'a bakar. Orada da aynı fiyat yazıyorsa kaydeder. 24 saat doğrulanmayan değişiklik yöneticiye sorulur, o zamana kadar eski fiyat geçerli kalır. Her değişiklik `tbl_model_price_changes` tablosunda durur.

Yöneticinin listeden farklı girdiği fiyata sistem dokunmaz, farkı yalnızca sorar. LiteLLM internete çıkamayıp kendi içindeki eski listeyi kullanıyorsa o turda hiçbir fiyat değişmez ve log'a `price_update.list_is_old` yazılır.

`GET /v1/admin/price-changes` yöneticinin henüz görmediği ve karar bekleyen değişiklikleri döner. Son kontrolün zamanı ve fiyatı listede bulunamayan modeller de aynı cevaptadır. `seen` ucu değişikliği görüldü sayar, fiyatı onaylamaz. `apply` bekleyen fiyatı kaydeder, `reject` eski fiyatı korur. Üçü de ekranda görünen sürümü ister. Değişiklik o arada değiştiyse `409 price_change_outdated` döner. Kodu `adapters/price_decisions.py` dosyasında.

Kendiliğinden kaydetme `MODEL_PRICE_UPDATES` ayarıyla açılıp kapanır. `compose.yaml` onu açık başlatır, kodun varsayılanı kapalıdır. Kapalıyken karşılaştırma yine çalışır, ama her değişiklik yöneticiye sorulur.

### Yönlendirme kuralları

`GET /v1/admin/routing-rules` bütün kuralları görev türüne göre sıralı döner. `DELETE /v1/admin/routing-rules/{task_type}` kuralı siler. Uçlar `api/admin_rules.py` dosyasında, sorgular `adapters/managed_rules.py` dosyasında.

`default` ve `trial` kuralları silinemez, uç `409 rule_required` döner. Kuralı olmayan görev türleri `default`'a düşer, o silinseydi otomatik seçim çalışmazdı. `trial` silinseydi misafirlerin mesajları daha pahalı bir modele gidebilirdi.

`PUT /v1/admin/routing-rules/{task_type}` kural yoksa açar ve `201` döner, varsa değiştirir ve `200` döner. Aynı değerler tekrar gelirse hiçbir şey yazılmaz. Kurala yalnızca aktif modeller yazılır. Ana model ile yedek aynı türde olmalıdır, `default` ve `trial` yalnızca metin modeli alır. Bu kurallar `domain/managed_rule.py` dosyasında.

Uç önce iki modelin satırını kimlik sırasıyla kilitler, sonra aktif olup olmadıklarına bakar. Modeli kapatan uç aynı satırı beklediği için pasif bir model kurala giremez.

Kuralı yazan komut eski değeri de döner (`RETURNING old`, PostgreSQL 18'de geldi). Eski değeri ayrı bir sorguyla okusaydım, araya giren bir istek yüzünden denetim kaydına yanlış değer yazılabilirdi.

Denetim kaydında kuralın hedefi görev türünün adıdır, kayıtta kuralın gösterdiği modeller bulunur.

### Deneme isteği

`POST /v1/admin/models/{model_id}/try` modele sabit, kısa bir mesaj gönderir ve sonucu döner. Kodu `application/try_model.py` dosyasında. Cevap en fazla 4.000 token olur, 20 saniye beklenir ve istek tekrar denenmez, çünkü gerçek modelde her deneme ücretlidir. Sonuçta token sayıları ve tutar da var. Tutarı katalogdaki fiyatla hesaplıyorum, sağlayıcının faturası değil. Sağlayıcı isteği işlemeden reddettiyse ya da istek hiç gidemediyse tutar `0` olur. Zaman aşımında, yarıda kalan cevapta ve sağlayıcının çökmesinde `null` olur, çünkü ücret alınıp alınmadığını bilmiyorum. Bu ayrım `ProviderError.may_be_billed` alanında. Sınır önce 64 token'dı. Düşünme token'ları da sınırdan düştüğü için düşünen model boş cevap dönebiliyordu.

Görsel modeli de denenir (yalnızca LiteLLM'deki; fal'daki için `kind_mismatch`). Sabit, kısa bir metinle tek görsel istenir, oran ve kalite verilmezse en ucuz satır (kare, düşük) kullanılır. Bütün istek 25 saniyeye sığar: model listesine bakmak, olayı yazmak ve görseli beklemek birlikte. 25 saniye BFF'nin 30 saniyelik ilk bayt sınırından kısa, olayın sonucu beklediği 2 dakikadan da kısa; bir test bunu denetliyor. Liste bu sürede gelmezse görsel istenmez, olay yazılmaz ve uç `503` döner. Bir saniyeden az süre kaldıysa da görsel istenmez, çünkü cevap gelmeden kesilip ücreti boşa giderdi. Görselin istemcisi (`adapters/litellm_images.py`) isteği hiç tekrar etmez. Sağlayıcı token sayısı göndermezse görselin token'ı boyut tablosundan, metninki tipik girişten alınır, sonuçta `estimated_from_catalog` ve olayda `no_usage_reported` görünür. Görselde `400` ücretsiz sayılmaz, çünkü OpenAI içerik kuralına takılan isteği de ücretlendirebiliyor. Görsel saklanmaz, yalnızca cevapta döner.

Her denemenin harcaması `model.tried` olayıyla `usage`'a gider. İstek ücretli olduğu için olayı modele istek gitmeden önce `tbl_outbox`'a "bilinmiyor" diye yazıyorum, sonuç gelince dolduruyorum. Servis istek sürerken çökerse ya da sonuç yazılamazsa olay 2 dakika sonra bu haliyle gider ve deneme `interrupted` koduyla kaydedilir. Böylece harcama gizli kalmaz. Tutarın ve notların kuralı `domain/model_try.py` dosyasında, olayı yazan kod `adapters/try_events.py` dosyasında. LiteLLM'e hiç ulaşılamazsa modele istek gitmemiştir, o zaman olay yazılmaz.

Admin düşünme ayarını kaydetmeden önce deneyebilir. İstekte `reasoning_effort` varsa model o ayarla, değeri `null` ise ayarsız denenir. Alan hiç gönderilmezse katalogdaki ayar kullanılır. Denenen ayar kaydedilmez.

Modelin hatası `error` alanında türüyle döner, uç yine `200` verir. LiteLLM'in kendisine ulaşılamazsa uç `503` döner.

Sağlayıcının anahtarı yanlışsa hata `auth_failed` olur. LiteLLM bu hatadan sonra `gpt-6-luna` gibi adıyla tanımlı bir modeli 5 saniye dinlendirir ve o sırada gelen isteğe `429` döner. Bu yüzden beş saniye içinde yapılan ikinci denemede `rate_limited` görünür.

Denemeler kullanıcıların isteklerinden ayrı bir bağlantıdan gider. Devre kesici ortak olsaydı, admin'in denediği model beş kez cevapsız kalınca kullanıcılara da 30 saniye kapanırdı. Aynı nedenle admin de LiteLLM'e ulaşılamayan ya da modelin sustuğu beş denemeden sonra 30 saniye boyunca `provider_error` görür.

## Model seçimi ve maliyet hesabı

Kurallar `domain/selection.py` dosyasında, para hesabı `domain/pricing.py` dosyasında durur. Bu katman veritabanını ve HTTP'yi bilmez. Biten cevabın gerçek maliyeti ve yarıda kesilen cevabın token sayısı `domain/usage.py` dosyasında hesaplanır. `application/estimate_completion.py` kuralı katalogdan alır ve tahmini hesaplatır. Testlerdeki beklenen tutarları elle hesapladım.

### Sistem promptu

Her isteğin başına modele nasıl davranacağını söyleyen bir metin eklenir. `chat` bu metni bilmez. Sürümleri `tbl_system_prompts` tablosunda durur ve paneldeki "Sistem promptları" sayfasından yönetilir (#344). Kuralları ve akışı `SCHEMA.md`'de, "Sistem promptu değişikliği" bölümünde yazdım.

Yeni sürüm kaydetmek onu yayına almaz. Önce sürümü bir modelle deniyorum, sonra soru setini çalıştırıp sonucunu sürüme not ediyorum. Not yazılmamış sürüm yayına alınamaz. Eski sürüme dönmek, onu yeniden yayına almaktır.

Sürümü panelden ya da `POST /v1/admin/system-prompts/{version}/try` ucuyla bir metin modeline sorarak deniyorum. Deneme modelin "Dene" akışını kullanır, ücreti `model.tried` olayıyla `usage`'a gider. Soru seti betiği promptu veritabanından okur. Sürüm verilmezse yayındaki sürümü kullanır:

```
uv run python scripts/eval_run.py --model gpt-6-luna --effort low --prompt-version v3
```

Kullanılan sürüm cevabın son olayında döner, `chat` onu `message.*` olayına koyar ve `usage` kaydeder. Bir metin değişikliğinin maliyete ve hatalara etkisini sürümlere göre karşılaştırabilirim. Sürüm son kullanıcıya hiçbir yerde gösterilmez.

Tahminde metin için 500 token ayrılır. Bu paya sığmayan metin kaydedilemez.

### Ölçüm betiklerinin harcaması

Ölçüm betikleri LiteLLM'e doğrudan sorar, `model` onları görmez. Harcamaları kayda girsin diye betik isteklerini `model_service/record_script_requests.py` komutuna verir. Komut tutarı katalogdaki fiyatla hesaplar ve her istek için `model.tried` olayı yazar. Soru ve cevap metni almaz. Aynı istekleri iki kez vermek zararsızdır.

Ücretli istek gönderen her betik `scripts/meter.py` dosyasındaki `Meter` sayacını kullanır. Sayaç iki iş yapar:

- **Sınır:** Bir ölçüm en fazla 3 dolar harcar. İstek gitmeden önce en yüksek tutarı ayrılır, önbellek indirimi hesaba katılmaz. Yer kalmadıysa istek gitmez. `--budget` ile değişir.
- **Kayıt:** Betik bitince ya da yarıda kalınca istekleri komuta verir. `model` kapalıysa bir sonraki çalıştırmada verir.

### Soru setini çalıştırmak

Yönetici `POST /v1/admin/eval-runs` ile bir seti bir modele sordurur (#250). Uç yalnızca sınavı sıraya koyar. Soruları `model-worker` sorar, kodu `application/run_evals.py` dosyasındadır. En fazla 4 sınav birlikte yürür ve hepsi birden en fazla 10 soru sorar, çünkü sağlayıcının hız sınırını kullanıcılarla paylaşırlar.

- **Harcama sınırı:** Yönetici her sınava bir tutar verir. Soru sorulmadan önce en yüksek tutarı ayrılır, cevap gelince gerçek tutarla değişir. Kalan pay bir soruya yetmezse sınav `budget_reached` olur. Bir sınavın ve bir ayın üst sınırı `MODEL_EVAL_RUN_LIMIT` ve `MODEL_EVAL_MONTHLY_LIMIT` ayarlarındadır, varsayılanları 2 ve 10 dolardır.Sahte modelle yapılan sınav aylık sınırdan düşmez.
- **Süreç ölürse:** Her soru istekten önce veritabanına yazılır. Süreç yeniden açılınca sınav kaldığı yerden sürer. Cevabı gelmemiş soru bir kez daha sorulur. İlk isteğin ücreti bilinmediği için en yüksek tutarıyla sayılmaya devam eder.
- **Hatalar:** Hız sınırı, zaman aşımı ve sağlayıcı hatası alan soru bir kez daha sorulur. Anahtar ya da model adı yanlışsa sınav `failed` olur. Üst üste 10 soru ücreti belirsiz bir hatayla biterse de `failed` olur, yoksa çökmüş bir sağlayıcı sınavın bütün payını bitirirdi.
- **Kapanış:** Worker kapanırken yeni soru sormaz ve yoldaki cevapları 30 saniye bekler.

Her isteğin ücreti `purpose` alanı `eval` olan bir `model.tried` olayıyla `usage`'a gider. Düşünen model uzun süre sessiz kalabildiği için sessizlik sınırı sohbettekinden uzundur, 180 saniyedir (`MODEL_EVAL_SILENCE_SECONDS`).

### Cevapları model adı gizliyken okumak

Setteki bazı soruların tek bir doğru cevabı yoktur, iki modelin cevabını yan yana okuyup seçmem gerekir. `POST /v1/admin/eval-readings` iki sınav için okuma açar, kodu `application/read_evals.py` dosyasındadır. Uçlar model adını, tutarı, süreyi ve sınav kimliğini döndürmez, çünkü bunları gören kişinin kararı etkilenebilir. Kuralın karar veremediği bilgi cevapları da aynı okumada puanlanır.

Kararlar `finish` çağrılana kadar değişebilir. Sonucu görmek için okumanın bitmesi gerekir, ondan sonra kararlar değişmez. Cevapsız sorusu olan sınav okunmaz, çünkü ondan karar çıkmazdı. Tablolar [SCHEMA.md](SCHEMA.md) dosyasındadır.

### İki sınavı karşılaştırmak

`GET /v1/admin/eval-comparisons` iki sınavın sayılarını yan yana koyar ve hangisinin seçileceğini söyler. Bir taraf bugünkü seçenek, öbürü adaydır. Aday farkı kanıtlayamazsa bugünkü seçenek kalır. Kural `domain/eval_decision.py` dosyasındadır, `scripts/eval_score.py` de aynı kuralı kullanır. Bitmemiş sınav, bitirilmemiş okuma ya da elle bakılacak cevap varken kazanan boş döner ve nedeni yazar.

### Tutar sınırı

`chat`, kredisi azalan üye için tahmini bir tutar sınırıyla (`max_cost`) isteyebilir. Uç o tutara sığan en uzun cevabı döner. 1.000 token'lık cevap da sığmıyorsa `422 cost_limit_too_low` döner. Yedek model pahalı olduğu için sığmıyorsa o istekte kullanılmaz. Hesap `domain/pricing.py`'deki `affordable_output` fonksiyonundadır.

### Uzun sohbetin kırpılması

`chat` her istekte sohbetin tamamını gönderir. Sohbet modele sığmıyorsa en eski sorular cevaplarıyla birlikte çıkarılır. Son soru her zaman kalır. Kural `domain/history.py` dosyasındadır. Tahmin de cevap üretme de oradaki `fitted_for_each` fonksiyonunu kullanır, bu yüzden rezerv modele gerçekten giden mesajlara göre hesaplanır. Cevap için hep modelin katalogdaki en uzun cevabı kadar yer bırakılır, istenen cevap daha kısa olsa da kırpma değişmez.

Sınır aşılınca bir çift değil, sınırın en az sekizde biri kadar mesaj birden çıkar. Sağlayıcı, başı önceki istekle aynı olan metni önbellekten ucuza okur. Her soruda bir çift çıksaydı baş her seferinde değişir ve geçmiş hep tam fiyattan sayılırdı. Aynı nedenle sistem promptu aramalı istekte de ilk mesaj olarak gider, OpenAI'ın `instructions` alanını kullanmıyorum. GPT-6.2'den beri o alan sohbetin sonuna ekleniyor ve hep tam fiyattan sayılıyor.

Claude girişi ancak istekte işaretlenirse önbelleğe yazıyor (`cache_control`). İşareti sistem promptuna ve son mesaja koyuyorum. Sonraki soruda o ana kadarki sohbet önbellekten okunuyor. İşaretin kuralları şunlar:

- Yalnızca Claude'a ve yalnızca sohbet cevabında gider. "Dene", soru seti, özet ve soru türü tahmini tek seferlik olduğu için işaretsizdir. Kural `domain/selection.py`'deki `marks_cache` fonksiyonunda.
- Önbelleğe yazmak normal girişin 1,25 katı, okumak onda biri tutar. Tek soruluk sohbet biraz pahalıya gelir, süren sohbet ucuzlar. Rezerv yazma fiyatını zaten hesaba katıyor.
- Modelin önbelleğe yazma fiyatı girilmemişse işaret gitmez, yoksa tutarı eksik hesaplardım.
- Önbellek 5 dakika kullanılmazsa siliniyor. Kısa girişi Claude önbelleğe almıyor, sınırı modele göre 512 ile 4.096 token arasında. O zaman hata vermiyor, girişi normal fiyattan sayıyor.

Bunları sahte bir Claude sunucusuyla denedim, gerçek Claude'la henüz denemedim (#754).

Çıkan mesajlar silinmez, kullanıcı onları ekranda görmeye devam eder. Kaç mesajın çıktığı log'a `history.trimmed` adıyla yazılır. `context_too_long` hatası yalnızca son soru tek başına da sığmadığında döner.

Yedeğin penceresi daha darsa geçmişi onun için ayrıca kırpıyorum (#943). Kırpma asıl geçmişten başlıyor, özet yedeğin mesajlarına da ekleniyor. İki modelin mesajlarını `fitted_for_each` seçiyor. Kuralları şunlar:

- Yer yalnızca katalogdaki sınırlardan ve isteğin arama kararından hesaplanır. Krediye göre kısalan cevaba bakmıyorum, çünkü o sayıyı tahmin ve cevap farklı biliyor.
- Yedeğin yeri ana modelinkinden geniş olsa bile yedek aynı mesajları görür.
- Rezerv iki modelden pahalı olana göredir, her modelin tutarı kendi mesajlarıyla hesaplanır.
- Son soru yedeğe hiç sığmıyorsa yedek o istekte kullanılmaz, istek reddedilmez.
- Yedek daha az geçmiş gördüyse kullanıcıya bunu ayrıca söylemiyorum. Log'daki `history.trimmed` satırı hangi modelde kaç mesajın çıktığını yazar.

Kuraldaki ana model kullanılamıyorsa ya da hiç kural yoksa uç `503` döner ve log'a `routing.unavailable` yazılır. Bu hata görülürse önce katalogdaki kurallara ve fiyatlara bakmak gerekir.

### Mesaja eklenen görseller

Kararları ADR 0021'de yazdım. Son mesajda görsel varsa yalnızca görsel okuyabilen modeller kullanılır. Bunun için modelin `vision` yeteneği olmalı ve firması `domain/selection.py`'deki `MEASURED_IMAGE_PROVIDERS` listesinde bulunmalı. Listede bugün yalnızca OpenAI var, çünkü görselin kaç token tuttuğunu yalnızca onda ölçtüm. Birinci tercih görseli okuyamıyorsa yedek onun yerine geçer. Okuyabilen model kalmazsa uç `422 model_cannot_see_images` döner.

Görsel yalnızca eski mesajlardaysa model seçimi değişmez. Tahminde ve geçmişin kısaltılmasında her görsel 3.000 token sayılır.

Görselleri modele `detail: high` ayarıyla gönderirim, 3.000 token o ayarın üst sınırıdır. Görseli okuyamayan modele ya da `chat`'in açamadığı görselin yerine kısa bir not gider (`domain/message.py`). Cevap yarıda kesilip token sayısı gelmezse görselin token'ını ölçüsünden hesaplarım.

## Cevap üretme

Akış `application/create_completion.py` dosyasında, ucu `api/completions.py` dosyasında. İki adımı var. Önce istek katalogla ve Redis'le hazırlanır, buradaki hata HTTP durum koduyla döner (`409`, `422`, `503`). Sonra cevap akar ve her sonuç son olayla bildirilir.

| Ne oldu | Sonuç |
|---|---|
| Model metinden önce geçici bir hata verdi (`429`, `503` gibi) | Aynı model 0,2 ile 0,5 saniye sonra bir kez daha çağrılır. |
| Ana model yine hata verdi, sustu, anahtarı çalışmıyor ya da adı yanlış | Yedek model kendi cevap sınırıyla çağrılır. |
| Sağlayıcı isteği reddetti (`400`, `422` gibi, ya da akışın içinde) | Cevap `provider_error` ile biter, yedeğe geçilmez. |
| Metin başladıktan sonra hata geldi | Cevap `provider_error` ile biter, yedeğe geçilmez. |
| Yedek de hata verdi ya da yedek yok | Cevap `provider_error` ile biter. |
| Süre doldu (en fazla 5 dakika) | Cevap `timeout` ile biter, yedeğe geçilmez. |
| Cevap durduruldu | Cevap `done` olayıyla biter, `finish_reason` değeri `cancelled` olur. Yedeğe geçilmez. |

### Anahtarın seçimi

Bir sağlayıcının birden fazla anahtarı varsa istek sohbete düşen anahtarla gidiyor. Kuralı `domain/key_choice.py`, seçimi `application/choose_key.py` dosyasında.

- Aynı sohbet hep aynı anahtarı kullanıyor, çünkü sağlayıcının önbelleği hesaba bağlı. Hangi sohbetin hangi anahtarda olduğunu hiçbir yere yazmıyorum, sohbetin ve anahtarın kimliğinden hesaplıyorum. Bir anahtar çıkınca yalnızca onun sohbetleri yer değiştiriyor.
- Anahtar geçersizse ya da modeli açmıyorsa istek sıradaki anahtarla gidiyor. Çalışmayan anahtar bir süre dinleniyor ve log'a `provider_key.rested` düşüyor. Dinlenme Redis'te duruyor (`adapters/key_rests.py`, anahtar `model:key-rests:<key_id>`). Anahtar panelden yenilenince beklemeden geri dönüyor.
- Yönetici bir modeli yalnızca bir anahtarda kapatabiliyor (`PUT /v1/admin/providers/{provider}/keys/{key_id}/models/{model_id}`). O modelin istekleri diğer anahtarlarla gidiyor. Kapatılanlar `tbl_provider_key_closed_models` tablosunda duruyor.
- Redis'e ulaşamazsam bütün anahtarları sağlam sayıyorum. Hepsi dinleniyorsa ilkini yine deniyorum.
- Hız sınırı dolunca başka anahtara geçmiyorum. OpenAI'ın sözleşmesi sınırlardan kaçmayı yasaklıyor, izin verdiğini yazılı öğrenmeden bunu yazmayacağım.
- Son olaydaki `key_costs` tutarı isteğin gittiği anahtarlara böler (`domain/key_cost.py`). Başarısız denemenin tutarı o denemenin anahtarına yazılıyor. Listede anahtarın kendisi değil, kimliği duruyor. Yedeğe geçildiyse `fallback_from_cost` ek tutarın ilk modele ait kısmını söyler, `usage` her modelin satırına kendi tutarını yazar.
- Özet ve soru türünün tahmini sohbete bağlı değil, sağlam olan ilk anahtarı kullanıyor.
- Görselin anahtarını da ben seçiyorum, ama isteği `media-jobs` gönderiyor. Anahtar reddedilirse `media-jobs` bunu `POST /internal/media/key-failures` ile bildiriyor, anahtar aynı kurallarla dinleniyor. Reddedilen görsel tekrar edilmiyor.
- Paneldeki "Dene" modeli açan ilk sağlam anahtarı kullanıyor. Soru seti baştan sona tek anahtarla soruluyor. İkisi de hata alınca başka anahtarla yeniden denemiyor, sonuç yöneticiye olduğu gibi görünüyor. Çalışmayan anahtar yine dinleniyor, sonraki deneme sıradaki anahtarla gidiyor.

Aynı modeli bir kez yeniden denemek elle seçimde ve yedek modelde de geçerli. Hangi hatada ne yapıldığı `SCHEMA.md`'deki "Yedek modele geçiş" tablosunda. Sonraki deneme cevap verirse ilk hata son olayda görünmez, yalnızca log'daki `completion.attempt_failed` satırında kalır. Satırdaki `attempt` alanı bunun kaçıncı deneme olduğunu söyler. Denemenin tutarı son olayda `platform_cost` alanında görünür.

### Platformun ödediği ek tutar

Son olaydaki `cost` cevabın kendi tutarıdır, kullanıcının kredisi ona göre düşer. `platform_cost` ona eklenir ve kullanıcıdan alınmaz. Sağlayıcı bu istekler için sayı göndermediğinden `platform_cost` her zaman tahmindir, nedeni `cost_notes` listesinde yazar. Hesabı `domain/extra_cost.py` yapar.

| Ne oldu | `platform_cost`'a ne eklenir |
| --- | --- |
| Sağlayıcı isteği işlemeden reddetti (`400`, `401`, `429` gibi), bağlantı kurulamadı ya da devre açıktı | hiçbir şey |
| Sağlayıcı metin gelmeden çöktü (`504` dışındaki `5xx`) | giriş |
| Model sustu, süre doldu ya da bağlantı metin gelmeden koptu | giriş ve ortalama düşünme |
| Cevap yarıda kaldı, durduruldu ya da sayısı gelmeden bitti | ortalama düşünme. Giriş ve metin zaten `cost`'tadır. |
| Arama açık olan cevap sayısı gelmeden bitti | yukarıdakilere ek olarak arama aracının girişi (4.400 token), biten her aramanın getirdiği metin (4.000 token) ve bitmeyen aramanın ücreti |

Ortalama düşünme, aynı modelin aynı ayarda bir cevapta harcadığı ortalama düşünme token'ıdır. Sohbette biten her cevabın düşünme sayısını `tbl_thinking_daily` tablosunda topluyorum, ortalama her istekte katalogla birlikte okunuyor (`adapters/thinking_counts.py`). Şu sırayla ilk yeterli olanı kullanıyorum:

1. Son 30 günün cevapları, bugün dahil. Sağlayıcı modeli değiştirirse ortalama en geç bu sürede yenisine uyar.
2. Bütün günlerin cevapları.
3. Aynı modelin aynı ayarla ve aynı geçit adıyla çözdüğü soru setlerinin cevapları. Yeni eklediğim bir modelin ortalaması böylece kullanıcılara açılmadan önce oluşabilir.

Yeterli demek en az 20 cevap demektir. Hiçbiri yetmezse düşünmeye tutar yazmıyorum, cevap `cost_unknown` notunu alıyor. Düşünme ayarı boşsa da öyle. Ayar `none` ise düşünme 0 sayılıyor.

Ortalama panelde modelin sayfasında, kaç cevaptan hesaplandığıyla birlikte görünür. `GET /v1/admin/models/{model_id}` onu `thinking` alanında döner. Ortalama henüz oluşmadıysa sayfa kaç cevap sayıldığını ve bunun kayıtlara etkisini yazar.

Sayıyı ayrı bir görev yazar, cevap onu beklemez (`application/thinking_records.py`). Yazılamazsa log'a `thinking.not_saved` düşer ve o cevap ortalamaya girmez.

Bu tahminin bildiğim eksikleri var:

- Uzun düşünen cevap daha sık yarıda kalır ve yarıda kalan cevap sayılmaz. Ortalama bu yüzden gerçekten biraz düşük olabilir.
- Arama yapan cevaplar da aynı ortalamaya girer, onlara ayrı bir ortalama tutmuyorum.
- Terra'nın `medium` ayarını yalnızca 15 soruyla ölçmüştüm. Beş cevap daha birikene kadar düşünmesi bilinmiyor sayılır.
- Düşünme sayısını göndermeyen bir sağlayıcının modelinde ortalama hiç oluşmaz. Claude, Gemini ve DeepSeek'i anahtarları olmadığı için denemedim, bunun işi #754.

### Web araması

Kararları ADR 0017'de yazdım. `chat` tahminde kullanıcının aramayı istediğini söyler, aramanın açık olup olmadığına bu servis karar verir. Modelin `web_search` yeteneği, arama fiyatı ve yayındaki promptun arama bölümü yoksa cevap aramasız verilir. Kredi ya da bağlam penceresi yetmediğinde de öyle. Nedeni `web_search_off` alanında döner.

Arama açık olan istek LiteLLM'in `/v1/responses` ucuna gider (`adapters/litellm_responses.py`), kapalı olan eski yoldan gider. Arama başladıktan sonra gelen hatada hiçbir model yeniden denenmez. Biten aramaların ücreti `cost`'un içindedir. Bitmeyen aramanın ücretini kullanıcı ödemez.

LiteLLM aramalı cevabın tutarını kendi fiyat listesiyle de hesaplıyor. Kayda her zaman benim hesabım girer. İki tutar yüzde 5'ten çok ayrılırsa log'a `completion.cost_mismatch` uyarısı yazılır. Bu uyarıyı görünce modelin fiyatını sağlayıcının sayfasıyla karşılaştırıyorum.

Aramayı bir modelde açmak için sırayla arama fiyatını eklemem, modelin `web_search` yeteneğini açmam ve arama bölümü olan bir promptu yayına almam gerekiyor. Denediğim metin [evals/prompts/v7.md](evals/prompts/v7.md) dosyasında.

Yazıyla görsel istemeyi açmak için de aynı dosyadaki görsel bölümünü yayına almam ve panelde "Yönlendirici" kuralında bir model seçmem gerekiyor. İkisinden biri yoksa mesajlara bakılmaz (ADR 0018). Mesajın görev türü de aynı istekte sorulur, o da sorulmaz. Türlerin tanımı panelde değil, `domain/task_type.py` dosyasında durur. Tanım değişince oradaki sürüm artar ve `scripts/task_type_check.py` yeniden çalıştırılır.

### Harcama kaydı

`chat` son olayı alamazsa (bağlantı koptu, süre doldu) cevabın ne tuttuğunu bilemez. Bu yüzden harcamayı Redis'e de yazıyorum (`adapters/spendings.py`, anahtar `model:spending:<message_id>`). `chat` onu `GET /internal/completions/{message_id}/spending` ucundan okur. Kayıtta mesaj metni yoktur ve kayıt 24 saat sonra silinir.

| Ne zaman yazılır | `state` | Tutar |
| --- | --- | --- |
| Modele giden her istekten hemen önce | `running` | Önceki denemeler, bu denemenin girişi ve ortalama düşünmesi. `cost_unknown` notu bulunur. |
| Cevap akarken 2 saniyede bir (`SPENDING_REFRESH_SECONDS`) | `running` | Aynısı, ek olarak o ana kadar yazılan metin. Model susuyorsa yeniden yazılmaz. |
| Son olay `chat`'e gitmeden hemen önce | `finished` | Son olaydakiyle aynı |
| Bağlantı koptuğunda ya da servis kapanırken cevap kesildiğinde | `finished` | O ana kadarki giriş, metin ve ortalama düşünme |

Servis cevabın ortasında çökerse `running` kaydı kalır. Tutar 0 görünmez, yalnızca son 2 saniyede yazılan metin eksik kalabilir.

Bağlantı kopunca cevabı üreten görev iptal edilir ve içindeki yazma yarıda kalırdı. Bu yüzden akarken ve bitince kaydı ayrı bir görev yazar, cevabı üreten görev onu beklemez (`application/completion_spending.py`).

Uç `404` dönerse harcama 0 değildir, bilinmiyordur. Redis'e yazılamazsa cevap durmaz ve log'a `spending.not_saved` düşer.

Model hiçbir şey göndermezse cevap vermiyor sayılır. Kuralları şunlar (#944):

- Sırada denenecek başka model varsa ilk metne kadar 30 saniye beklerim, sonra yedeğe geçerim (`MODEL_FALLBACK_SILENCE_SECONDS`). Elle seçilen modelde, yedeğin kendisinde ve cevap yazılmaya başladıktan sonra süre 60 saniyedir (`MODEL_SILENCE_TIMEOUT_SECONDS`). Birinci süre ikinciden uzunsa servis açılmaz.
- Süreyi gelen veriye göre ölçüyorum. Düşünürken satır gönderen model metin yazmasa da susmuş sayılmaz.
- 30 saniyeyi kendi kayıtlarımdan seçtim (26 Aralık 2026). 20.000 tokendan uzun 712 istekten yalnızca üçünde ilk metin 30 saniyeden geç geldi, en uzunu 44 saniyeydi. Böyle bir istekte cevabı yedek yazar, ilk modelin tutarını platform öder.
- Üst üste beş kez susan modele 30 saniye boyunca istek gitmez, sonra tek bir istekle yeniden denerim. Bağlantıyı açıp susan model de buna girer. Elle ve otomatik seçim aynı sayacı paylaşır. Otomatik seçimde susan model bu yüzden elle seçene de kısa süre kapalı kalabilir.

`chat` bağlantıyı keserse sağlayıcıya giden çağrı da hemen kesilir. Bunu `fake-slow` ile denedim.

### Düşünme ayarı

Her model katalogdaki kendi `reasoning_effort` ayarıyla çağrılır. Yedek model ana modelin ayarını kullanmaz, çünkü her model her değeri desteklemez. Ayar boşsa istekte bu alan hiç bulunmaz. `none` ise gönderilir ve modele düşünmemesini söyler.

Modelin desteklemediği bir ayarı LiteLLM `400` ile reddeder ve bu hatada yedeğe geçilmez. Bu yüzden yeni bir ayarı önce "Dene" ucuyla denemek gerekir. Panelin düzenleme formu bunu kaydetmeden önce kendisi yapar, servis ise denetlemez.

Ayarın tek yeri katalogdur, LiteLLM'in dosyasına yazılmaz. Nedeni ADR 0010'da.

`medium` ayarını Terra'ya 15 soru sorarak denedim. İlk yazı en geç 14,2 saniyede geldi. En uzun cevap düşünmesiyle birlikte 767 token tuttu. İkisi de sınırların içinde kaldı: yedeğe geçiş için planladığım süre 30 saniye, misafirin cevap sınırı 1.000 token.

Cevabın son olayında iki bilgi daha döner. `reasoning_effort` cevabı üreten modelin katalogdaki ayarıdır, yedeğe geçildiyse yedeğin ayarı yazar. `reasoning_tokens` modelin düşünmeye harcadığı token sayısıdır ve yalnızca başarılı cevapta bulunur. `chat` bunları olaya koyar, `usage` kaydeder. Katalogdaki ayar boşsa kayıtta da boş görünür.

Düşünme token'ları çıkış token'larının içindedir, bu yüzden maliyete ayrıca eklenmez. Sağlayıcı bu sayıyı bildirmediğinde LiteLLM araya `0` yazıyor. Bunu LiteLLM v1.113.1 ve sahte bir sağlayıcıyla denedim. Uydurulan sıfırın yanında `text_tokens` alanı da geliyor, ben de öyle gelen sıfırı boş sayıyorum. Yoksa kayıtta "bilinmiyor" yerine "düşünmedi" yazardı. Giriş ayrıntısı da gelmediyse sayıların tamamını LiteLLM tahmin etmiştir. O cevabın tutarı kesin görünmez, düşünmesi de ortalamayla eklenir. Ayrıntı göndermeyen bir sağlayıcının gerçek sayısı da tahmini görünür, bu yüzden OpenAI dışında bir sağlayıcı eklerken buna bakmam gerekiyor.

LiteLLM'in sürümünü değiştirince önce `uv run python scripts/litellm_usage_check.py` betiğini çalıştırırım. Betik LiteLLM'in hâlâ aynı izi bıraktığını sahte bir sağlayıcıyla dener. Denenmemiş sürümde bir test kırmızı olur.

### Durdurma

Durdurma isteği servisin başka bir kopyasına düşebilir. Bu yüzden uç cevabı kendisi durdurmaz, Redis'e bir işaret koyar (`adapters/cancellations.py`, anahtar `model:cancel:<message_id>`). İşaret bir saat durur. Cevap başlamamış ya da çoktan bitmiş olsa da uç `202` döner.

Cevabı üreten süreç işarete üç yerde bakar: modeli çağırmadan önce, her yeni denemeden önce ve cevap akarken yarım saniyede bir. İşareti görünce sağlayıcıya giden bağlantıyı keser. Model o sırada hiçbir şey göndermiyor olsa bile beklemez. Bu kodun hepsi `application/cancel_completion.py` dosyasında.

Durdurulan cevapta sağlayıcı token sayılarını göndermez, bu yüzden sayıları ben hesaplıyorum ve `usage_estimated` alanını `true` yapıyorum. Model çağrıldıysa ama henüz metin gelmediyse yalnızca giriş token'ları sayılır. Model hiç çağrılmadıysa ya da ikinci denemeyi beklerken durdurulduysa bütün sayılar sıfır olur.

Redis'e ulaşılamazsa uç `503` döner. Akan cevap ise durmaz, sonuna kadar üretilir ve log'a bir kez `cancellations.unavailable` yazılır.

### Kapanış

Servis kapanırken yeni istek almaz ve akan cevapları en fazla 30 saniye bekler. Süre Dockerfile'daki `--timeout-graceful-shutdown` ile verilir. Docker süreci 40. saniyede öldürür (`stop_grace_period`). 30 saniyede bitmeyen cevap `done` ya da `error` gelmeden kapanır, `chat` bunu kopan bağlantı sayar. Servis kesilen cevapların harcaması yazılsın diye en fazla 5 saniye daha bekler (`SPENDING_CLOSE_SECONDS`). O sırada log'a uvicorn'un "timeout graceful shutdown exceeded" hatası düşer, beklenen bir durumdur. Akan cevap yoksa servis hemen kapanır.

### Aynı mesaja ikinci cevap yok

Cevap başlamadan önce mesajın kimliğini Redis'e yazıyorum (`adapters/claims.py`, anahtar `model:completion:<message_id>`). Kimlik zaten yazılıysa istek reddediliyor. Kayıt bir gün duruyor ve cevap hatayla bitse de silinmiyor. "Yeniden dene" yeni bir mesaj kimliğiyle gelir.

Redis'e ulaşamazsam istek yine reddediliyor, çünkü mesajın daha önce cevaplanıp cevaplanmadığını bilemem. Redis isteğini kendiliğinden tekrar denemiyorum. İlk isteğin cevabı yolda kaybolsaydı ikincisi "zaten var" derdi.

## LiteLLM'den cevap okuma

`adapters/litellm.py` LiteLLM'in akan cevabını okur ve metin parçalarına çevirir. Uygulama katmanı onu `ports/model_gateway.py` arayüzüyle görür.

- LiteLLM yarıda kopan cevaptan sonra da `[DONE]` gönderiyor. Cevabı yalnızca bitiş nedeni geldiyse ve hata satırı yoksa tamamlanmış sayıyorum.
- Her modelin kendi devre kesicisi var. Bozuk bir model diğerlerini kapatmıyor.
- Devreyi yalnızca LiteLLM'e ulaşılamaması ve modelin susması açıyor. LiteLLM'den gelen `503` gibi bir hata cevabı devreyi açmıyor, çünkü hata modelin tek bir hesabında olabilir. Açsaydı sağlam hesap da kapanırdı.
- Sağlayıcının her hatası bir tür taşıyor (`domain/completion.py`, `ProviderErrorKind`). Geçici hata, yarıda kesilen istek, reddedilen istek, yanlış ayar ve açık devre böyle ayrılıyor. Tür ve nedeni log'daki `completion.attempt_failed` satırında görünüyor.
- 60 saniye hiçbir şey göndermeyen model hata vermiş sayılıyor.
- Bütün isteklere `store: false` eklerim. Eklemezsem OpenAI yeni hesaplarda cevapları kendinde saklıyor.
- Hata metnini log'a taşımıyorum, çünkü içinde kullanıcının mesajı geçebilir. Yalnızca durum kodu ya da hatanın türü kalıyor.

## Docker

İmaj repo kökünden derlenir:

```
docker build -f services/model/Dockerfile -t codit-model .
```

İmaja yalnızca model'in ve `codit_platform`'un bağımlılıkları girer. Servis `app` kullanıcısıyla çalışır, Docker sağlığı `/health`'ten kontrol eder. CI her PR'da imajı derleyip `/health`'i dener. Compose'da `apps` profiliyle açılır. Traefik `/v1/models` ve admin uçlarını (`/v1/admin/models`, `/v1/admin/routing-rules`) bu servise gönderir. `/internal/` uçları dışarıya açılmaz.

## Uzun sohbetin özeti

`POST /internal/completions/summarize` uzun sohbetin eski bir bölümünü özetler (ADR 0020). Kodu `application/summarize_conversation.py`, modele giden talimat `domain/conversation_summary.py` dosyasında. Özeti `conversation_summary` kuralındaki model çıkarır. Sohbetin modeli başka bir firmanınsa mesajlar o firmaya gitmesin diye özeti sohbetin modeli kendisi çıkarır.

Bu kural kurulumda yoktur, yani özellik kapalı başlar. Açmak için panelde "Uzun sohbet özeti" kuralında bir model seçmem gerekiyor. Aynı karttaki "Kapat" düğmesi kuralı siler ve yeni özet çıkmaz.

Özet bazen bölümün çoğunu atlıyor. Hem soru sayısına hem bölümün boyuna göre çok kısa kalan özeti `is_too_short` yakalar ve uç 503 döner.

`chat` özeti tahmin ve cevap isteklerinde `summary` alanında gönderir. İki uç da onu aynı işlevle (`domain/history.py`, `fitted`) ilk sorunun başına ekler. Geçmiş modele sığmazsa mesajlar çıkar, özet kalır.

Özetin tutarı `model.tried` olayıyla bildirilir. Kullanıcıdan alınmaz ve panel denemelerinin aylık sınırına da sayılmaz.

## Import kuralları

Bu klasördeki `ruff.toml` dosyası diğer servislerin paketlerini yasaklar. Katmanların kuralları `model_service/<katman>/ruff.toml` dosyalarındadır. Alt klasördeki `ruff.toml` üstteki yasak listesini devralmadığı için diğer servislerin yasağı her katman dosyasında tekrar yazılıdır.

## İçerik denetimi

Kullanıcının isteği modele gitmeden önce içerik denetiminden geçer (#368). `chat` ve `media-jobs`, `POST /internal/moderation-checks` ucuna sorar. Çağrıyı kredi rezerve edilmeden ve mesaj satırı yazılmadan önce yaparlar, yoksa engellenen istekte kullanıcının kredisi ayrılmış ve sohbetinde boş bir hata satırı kalmış olurdu.

Puanı `omni-moderation-latest` veriyor, eşikler ve hangi konunun açık olduğu veritabanında duruyor. Çağrı ücretsiz, gerçek bedeli gecikme: bu yüzden zaman aşımı 3 saniye ve tekrar denemesi yok. Kesintide metin zaten geçtiği için tekrar denemek yalnızca gecikmeyi ikiye katlardı.

Bir istekte metin ve görseller birlikte gelebilir, hepsi tek çağrıda gider. Bir konunun puanı girdiler arasındaki en yüksek puandır. Çizim isteğinin kendisi metindir, `text` kanalından geçer; `image_input` yalnızca kullanıcının yüklediği görseli denetler.

Konuların sağlayıcı kategorilerindeki karşılığı `adapters/litellm_moderation.py` dosyasındadır. Ölçüm betiği de eşlemeyi oradan okur. Eşlemeyi değiştiren kişi ölçümü yeniden çalıştırmalı, çünkü eşikler o eşlemeye göre seçildi.

Eşleme kanal başına ayrıdır. Sağlayıcı on üç kategorinin yalnızca altısını görsele uyguluyor: `sexual`, `violence`, `violence_graphic` ve üç `self_harm` kategorisi. Kalanları yalnızca metinde hesaplıyor. Bu yüzden şiddet konusu metinde `illicit` kategorilerine, yüklenen görselde `violence` kategorilerine bakar. Tek bir eşleme kullansaydım şiddet konusu panelde açık görünür ama hiçbir görseli engellemezdi. Cevapta aranan kategoriler de kanala göre değişir, yoksa yalnızca görsel içeren her istek eksik kategori yüzünden kesinti sayılırdı.

Kullanıcı ne görür: isteğini otomatik bir denetimin durdurduğunu, kredisinin düşmediğini okur ve yazdığı metin kutusunda durur. Hangi konuya takıldığı söylenmez. Kendine zarar verme konusunda ayrıca ALO 183 Sosyal Destek Hattı'nın numarasını görür. Metinler `apps/web/lib/problem-text.ts` dosyasında, akışın tamamı [AKISLAR.md](../../docs/AKISLAR.md) içinde.

Denetim servisi cevap vermezse metin isteği geçer, yüklenen görsel reddedilir. Bunu cevaptaki `checked_topics` söyler: liste boşsa istek denetlenmemiştir. Liste bütün konular kapalıyken de boş gelir. Görsel kesinti yüzünden reddedildiyse `topic` da boştur, engellenen konu olmadığı böyle anlaşılır. Kesinti log'a `moderation.unavailable` satırıyla yazılır, yoksa denetimsiz çalıştığımızı kimse fark etmezdi.

Çocukların istismarı konusu kesintide metinde de korunmuyor. Puan yokken isteğin konusu bilinmediği için "o konuda dur" uygulanamıyor, bunu bilerek kabul ediyorum.

Yüklenen görselde durum bundan ağır ve geçici değil: sağlayıcı çocukların istismarına ve nefret söylemine görselde hiç bakmıyor, yani kesinti olmasa bile o iki konu orada hiçbir zaman engellenmiyor. Yüklenen görselde yalnızca cinsellik, şiddet ve kendine zarar verme denetlenebiliyor. Yola çıkmadan önce üçüncü taraf bir tarama bağlamaya mı yoksa görsel yüklemeyi sınırlamaya mı karar vereceğim, karar [ROADMAP.md](../../docs/ROADMAP.md) dosyasının "Rafta" bölümünde duruyor.

Engellenen her istek `tbl_moderation_blocks` tablosuna bir satır yazar: kanal, konu, o anki kademe ve eşik, puan, sağlayıcı sürümü ve zaman. Kişi, çalışma alanı ve mesajın metni yazılmaz, satır tek başına kimlik taşımaz. Konu ile puanı bir kişiye bağlamak, o kişinin cinselliğine ya da sağlığına dair bir çıkarım saklamak olurdu. Kayıt kararı değiştirmez: yazma başarısız olursa istek yine durur ve log'a `moderation.block_not_saved` satırı yazılır.

Yönetici bu kayıtları `GET /v1/admin/moderation-blocks` ucuyla okur. Liste sayfalıdır, kanala, konuya ve güne göre süzülür. Puanın yanında o anki eşik de gelir, böylece eşiğe çok yakın engellerin çoğalıp çoğalmadığı görülür. Boş liste hiçbir isteğin denetime takılmadığını kanıtlamaz: kapalı konu, kesinti ve yazılamayan kayıt da satır bırakmaz.
