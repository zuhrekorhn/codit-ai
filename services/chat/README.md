# chat servisi

Durum: sohbet açma, mesaj gönderme, mesajları okuma (#107), akan cevabı durdurma (#163), cevabı yeniden üretme (#164), cevabı beğenme (#201), cevabı şikâyet etme (#978), sohbetleri listeleme, okuma, değiştirme ve silme (#165) uçları çalışıyor. Misafir de `/v1/trial/` altındaki uçlarla yazabiliyor, okuyabiliyor, cevabı durdurabiliyor ve hata veren cevabı yeniden isteyebiliyor (#290).

## Sorumluluk
Sohbet ve mesajlar, kredi rezervi isteme, model servisine istek, streaming (SSE).

## Sahip olduğu veri
sohbetler, mesajlar, mesaj içerikleri (şifreli), görsel cevaplarının dosya kimlikleri, beğeniler, şikâyetler (notu şifreli), yönetici işlemlerinin kaydı, outbox, işlenmiş olaylar, silinmiş hesapların listesi. Ayrıntılar: [SCHEMA.md](SCHEMA.md)

## Yayınladığı olaylar
message.completed, message.failed, conversation.purged, conversation.files_attached

## Dinlediği olaylar
user.registered (anonim sohbeti yeni hesaba bağlamak için), media.completed ve media.failed (görsel ve video cevabını mesaja bağlamak için), user.deleted (sohbetleri silmek için)

`user.registered` gelince, kişi misafirken yazdıysa sohbeti yeni hesabına geçiyor. `media.completed` ve `media.failed` gelince görseli bekleyen cevap biter ya da hatalı olur, dosya kimlikleri `tbl_message_media_files`'a yazılır. Mesajı chat'te olmayan olay sessizce geçilir. `user.deleted` olayını `account` yayınlıyor, gelince o hesabın sohbetleri siliniyor.

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.

## Çalıştırma

Kökte bir kez `uv sync --all-packages` çalıştırılır. Servis şu komutla açılır:

```
uv run uvicorn --factory chat_service.main:app_from_env --reload
```

`.env`'de `CHAT_DATABASE_URL`, `CHAT_MASTER_KEYS`, `KEYCLOAK_URL`, `KEYCLOAK_ISSUER`, `KEYCLOAK_CHAT_CLIENT_SECRET`, `MODEL_URL`, `ACCOUNT_URL`, `BILLING_URL`, `MEDIA_JOBS_URL`, `CHAT_REDIS_URL` ve `REQUIRED_CONSENTS` olmalı, örnekleri `.env.example`'da. Windows'ta `--reload` gerekli. O olmadan uvicorn, psycopg'nin desteklemediği bir olay döngüsü açıyor. Servis açılırken veritabanına bağlanır, bu yüzden migration'ların önceden uygulanmış olması gerekir.

Sonra `http://127.0.0.1:8000/health` adresi `{"status": "ok"}` döner. `/ready` adresi veritabanına ve Redis'e ulaşılıp ulaşılmadığını söyler, ulaşılamıyorsa `503` döner. Testler kökte `uv run pytest` ile çalışır.

## Veritabanı ve migration

chat kendi `chat` veritabanına `CHAT_DATABASE_URL` adresiyle bağlanır. Örneği kökteki `.env.example` dosyasında. Ayar `chat_service/config.py` içindeki `ChatSettings` sınıfında.

Tablolar `chat_service/adapters/tables.py` dosyasında tanımlanır. Veritabanındaki tabloları Alembic migration'larla kurar. Migration dosyaları `migrations/versions/` klasöründe durur. Migration servis açılırken çalışmaz, ayrı bir komutla çalışır. Komutlar repo kökünden verilir:

```
uv run alembic -c services/chat/pyproject.toml upgrade head
uv run alembic -c services/chat/pyproject.toml revision --autogenerate -m "tbl_conversations tablosunu ekle"
```

Servisi `docker compose` ile açınca bu komutu elle çalıştırmam gerekmez. Compose'daki `chat-migrate` adımı aynı komutu servisin imajıyla çalıştırır ve servis bu adım bitince açılır (`infra/README.md`, "Traefik" bölümü).

İlk komut henüz uygulanmamış migration'ları uygular. İkincisi `tables.py` ile veritabanını karşılaştırır ve aradaki farkı yeni bir migration dosyası olarak yazar. Alembic'in yazdığı dosyayı commit'lemeden önce okurum, çünkü Alembic her değişikliği doğru tahmin edemez. Yeni dosya ruff'tan kendiliğinden geçer.

`tests/test_migrations.py` boş bir veritabanına bütün migration'ları uygular ve sonucu `tables.py` ile karşılaştırır. Bir tabloyu `tables.py`'ye ekleyip migration'ını yazmazsam bu test kırmızı olur.

## Worker

chat'in bir de arka plan süreci var: `chat-worker`. Altı iş yapıyor. Giden kutusundaki (`tbl_outbox`) olayları RabbitMQ'ya taşıyor, `chat.events` kuyruğuna gelen olayları işliyor, üreticisi çökmüş cevapları kapatıyor, olayı gelmeyen görsel mesajlarını kapatıyor ve süresi dolan kayıtları siliyor. Günde bir de media-jobs'un görselli sohbet listesini kendi sohbetleriyle karşılaştırıyor. Karşılığı olmayan sohbetin `conversation.purged` olayı kaybolmuştur. `CHAT_REPUBLISH_PURGED` açıksa olayı yeniden yayınlıyor, kapalıyken yalnızca sayıyor (`media.missing_conversations`). Listedeki sohbetlerin yarısından fazlası eksikse chat'in veritabanı yanlış olabilir. O zaman hiçbir olay yayınlamıyor ve log'a hata yazıyor (`media.reconcile_stopped`). Bir turda en fazla 100 olay yayınlıyor. Relay'in nasıl çalıştığı [libs/platform/README.md](../../libs/platform/README.md) dosyasının "Outbox relay" bölümünde. Kod `chat_service/worker.py` dosyasında, ayarları `config.py` içindeki `ChatWorkerSettings` sınıfında.

Worker'ın `CHAT_DATABASE_URL` ve `RABBITMQ_URL` ayarlarına ihtiyacı var. Bekçi görev `model`'i, görsel bekçisi ve günlük karşılaştırma `media-jobs`'u çağırdığı için `MODEL_URL`, `MEDIA_JOBS_URL`, `KEYCLOAK_URL` ve `KEYCLOAK_CHAT_CLIENT_SECRET` de gerekir. Docker'da API'yle aynı imajı kullanır, yalnızca komutu farklıdır. Yerelde şu komutla açılır:

```
uv run python -m chat_service.worker
```

Docker konteyneri durdururken SIGTERM gönderir. Worker o anki turu bitirir ve kapanır. Relay takılırsa ya da RabbitMQ'ya ilk açılışta bağlanamazsa süreç hatayla kapanır ve Docker onu yeniden başlatır. Worker migration çalıştırmaz, `tbl_outbox` tablosunun önceden kurulmuş olması gerekir.

Hangi olayı hangi kodun işlediği `worker.py` içindeki `HANDLERS` tablosunda yazıyor. Aynı olay ikinci kez gelirse atlanır. İşleyicisi olmayan olay ölü mektup kuyruğuna gider. Dinleyicinin nasıl çalıştığı [libs/platform/README.md](../../libs/platform/README.md) dosyasının "Olay tüketicisi" bölümünde.

Yarıda kalan cevaplara bekçi görev bakar (`application/close_stale_answers.py`). Dakikada bir, 7 dakikadan eski olup hâlâ açık duran cevapları bulur, onları `failed` (`interrupted`) yapar ve `message.failed` olayını yazar. Ana anahtara ihtiyacı yok, çünkü mesajın metnine dokunmuyor. Üretici aynı anda yazarsa yalnızca ilk davranan kazanır. Cevabı kapatmadan önce harcamasını `model`'e bir kez sorar ve en fazla 2 saniye bekler. Öğrenemezse cevabı yine kapatır ve `cost_unknown` yazar.

Görsel mesajına bu bekçi bakmaz, çünkü görselin son durumunu `media-jobs` belirler. Onun olayı gelmezse görsel bekçisi devreye girer (`application/close_waiting_images.py`). Dakikada bir, 3 dakikadan eski ve hâlâ bekleyen görsel mesajı için işin durumunu `media-jobs`'a sorar. Biten işin sonucunu ve dosyalarını yazar. İş hiç açılmadıysa mesaj `failed` (`not_started`) olur. İş sürüyorsa bekler, `media-jobs`'a ulaşamazsa turu bitirir. Kapattığı her mesajı log'a yazar (`chat.media_closed_by_watchdog`). 10 dakikadan uzun süren iş için de uyarı yazar (`chat.media_answer_stuck`).

Kapanırken öğrenilemeyen harcamayı ayrı bir görev dakikada bir yeniden sorar (`application/learn_late_spendings.py`). Öğrenince tutarı bekleyen olaya yazar ve olayı gönderir. Kuralları [SCHEMA.md](SCHEMA.md#geç-öğrenilen-harcama) dosyasında.

Temizlik görevi saatte bir çalışır, ilki worker açılınca başlar (`adapters/cleanup.py`). Zamanı gelen sohbetleri mesajları, beğenileri ve şikâyetleriyle birlikte, 24 saati dolan istek anahtarlarını, gönderileli 7 gün olan olayları ve işleneli 90 gün olan olay kayıtlarını siler. Hesap silindikten sonra açılmış sohbetleri de bulup siler. Süreler ve nedenleri [SCHEMA.md](SCHEMA.md#temizlik) dosyasında. Sildiği satır sayısını log'a `cleanup.deleted` olarak yazar.

## Mesaj gönderme

Sohbet açma ve mesaj gönderme uçları `api/answers.py` dosyasında. İkisi de `application/send_message.py`'deki akışı çağırır. Adımların sırası [SCHEMA.md](SCHEMA.md)'de, "Ayrıntılı sıra" maddesinde yazıyor.

Cevabı istek değil, arka plandaki üretici üretir (`application/answer_producer.py`, ADR 0011). İstek yalnızca izler. Tarayıcı kapanırsa izleyen gider, üretici cevabı bitirir ve kaydeder. Kullanıcı mesajı sonra `GET /v1/workspaces/{id}/messages/{id}` ile okur. Bir süreç aynı anda en fazla 200 cevap üretir, fazlası `503` alır. Sayıyı `CHAT_MAX_ANSWERS` ayarıyla değiştiririm.

Servis kapanırken önce açık akışlar en fazla 30 saniye beklenir (Dockerfile'daki `--timeout-graceful-shutdown`). Sonra tarayıcısı gitmiş cevaplar 30 saniye daha beklenir. Yetişmeyen cevap `failed` (`interrupted`) olarak kaydedilir. Docker süreci 70. saniyede öldürür (`stop_grace_period`).

### Kredi

Modele gitmeden önce `billing`'de tahmini maliyet kadar yer ayırıyorum (`adapters/billing_credits.py`). Yer ayrılamazsa mesaj kaydedilmez ve modele istek gitmez. `billing` cevap vermezse kullanıcı `503` alır. Misafirin kredisi yok ama onun mesajı da günlük harcama freninden geçer. Fren doluyken hakkı yanmasın diye ücretsiz hakkını yer ayrıldıktan sonra düşüyorum.

Üyenin kredisi en uzun cevaba yetmiyorsa `billing` ne kadarına yettiğini söyler. O tutarla yeni bir tahmin alır ve bir kez daha yer isterim. Cevap kısalırsa `meta` olayında `shortened_by_credit` alanı `true` olur. 1.000 token'lık cevaba da yetmiyorsa kullanıcı `402` alır.

Cevap başlamadan bir hata çıkarsa ya da istek kesilirse yeri geri veririm. İptal arkada çalışır ve kullanıcıyı bekletmez. İletilemezse log'a `billing.cancel_not_delivered` düşer, ayrılan kredi de en geç 15 dakika sonra kendiliğinden döner. Başlamış bir cevabı hiç iptal etmem, onu cevabın olayı kapatır.

### Bilinmeyen harcama

Cevap `model`'in son olayı gelmeden biterse `chat` harcamayı bilmez. Bağlantı kopunca, süre dolunca, servis kapanırken ve beklenmeyen bir hatada böyle olur. Üretici o zaman harcamayı `model`'in `GET /internal/completions/{message_id}/spending` ucuna sorar ve mesajı onunla kapatır.

- `model` cevabı hâlâ üretiyorsa üretici onu durdurur ve son tutarı bekler.
- Soru en fazla 5 saniye sürer (`spending_timeout`), kapanışta 2 saniye (`shutdown_spending`). Kullanıcı hatayı bu süre kadar geç görebilir.
- Harcama öğrenilemezse olaya `cost_unknown` yazılır ve log'a `answer.spending_unknown` düşer. `model` çöküp 5 saniyede açılmazsa da böyle olur. Kullanıcı hatayı hemen görür, olay ise en fazla 1 saat bekler ve worker o sürede harcamayı yeniden sorar.
- İstek `model`'e hiç gitmediyse ya da `model` onu reddettiyse sormaz. Sağlayıcı çağrılmadığı için harcama kesin 0'dır.

Sorular `model`'e ayrı bir bağlantıdan gider. Aynı devre kesiciyi kullansalardı tek bir kopan cevap bütün kullanıcıları 30 saniye bekletebilirdi.

### Zorunlu onay

Sohbet açma, mesaj gönderme ve yeniden üretme, kullanıcının zorunlu metinleri onaylamış olmasını ister (ADR 0013). `chat` bunu `account`'a sormaz, token'daki `consents` listesine bakar. Gereken metinler ve sürümleri `REQUIRED_CONSENTS` ayarında. Biri eksikse istek `403 consent_required` alır ve hiçbir şey kaydedilmez. Okuma, ad değiştirme, silme, durdurma ve beğenme onay istemez.

Ayar `account`'takiyle aynı olmalı. `compose.yaml`'da değer tek yerde yazıyor, `chat` oradan alıyor. Ayar boşsa servis açılmaz.

### Başlıklarda arama

`POST /v1/workspaces/{workspace_id}/conversations/search` sohbetleri başlığına göre bulur (#240). Başlıklar şifreli olduğu için veritabanı arayamaz. `chat` o alanın başlıklarını 100'er 100'er okur, çözer ve bellekte karşılaştırır (`application/manage_conversations.py`).

- Büyük ve küçük harf, İ, I, ı ve i arasındaki fark ve ş, ğ, ü gibi harflerin işaretleri önemsizdir. Kuralı `domain/title_search.py` dosyasında.
- En fazla 50 sohbet döner ve en son konuşulan 5.000 başlığa bakılır. Dönmeyen sonuç kalmış olabilirse `has_more` `true` olur.
- Aranan metin adrese ve log'lara yazılmasın diye uç `POST` kullanıyor.
- Başlığı çözülemeyen sohbet atlanır ve kimliği log'a yazılır.
- Bir kullanıcı dakikada en fazla 120 kez arayabilir (`adapters/search_limit.py`). Çok sık arayan biri diğer kullanıcıların cevaplarını yavaşlatmasın diye bu sınırı koydum.
- Süreyi kendi bilgisayarımda 5.000 başlıkla ölçtüm. Hiçbir şey bulamayan arama 0,4-0,5 saniye, 50 sonuç bulan arama 15 milisaniyeden kısa sürdü.

### Mesajların içinde arama

`POST /v1/workspaces/{workspace_id}/messages/search` her sohbetten aranan kelimeleri içeren en yeni mesajı ve o yerin çevresindeki metni döner (#812). Mesajlar şifreli olduğu için `chat` onları yeni sohbetten eskiye doğru çözer ve bellekte karşılaştırır (`application/search_messages.py`). Harf kuralı başlıklardakiyle aynıdır.

- Kullanıcının mesajları ve her sıranın güncel cevabı aranır. Eski sürümler, hata veren cevap, cevabın kaynak adresleri ve yazıyla istenen görselin tarifi aranmaz, çünkü kullanıcı onları ekranda görmez.
- En fazla 20 sohbet döner. En son konuşulan 5.000 sohbetin 10.000 mesajına ve en fazla 2 saniye bakılır. Sınır dolduysa `is_partial` `true` olur ve arayüz eski mesajlara bakılmadığını söyleyebilir.
- Metinler en çok 256 KB'lık gruplar halinde çözülür. Grupların arasında servis akan cevaplara döner.
- Bir kopyada aynı anda en çok iki arama çalışır. Üçüncüsü 3 saniye sıra bekler, yer açılmazsa `429` alır. Kullanıcı sayfadan ayrılırsa arama durur.
- Bir kullanıcı dakikada en fazla 30 kez arayabilir. Bu sayaç başlık aramasınınkinden ayrıdır.
- Eşleşen yer konum olarak değil, işaretli parçalar olarak döner. Python ile tarayıcı emojileri farklı sayıyor.
- Süreyi kendi bilgisayarımda ölçtüm. Hiçbir şey bulamayan arama 2.000 mesajda 0,4 saniye, 10.000 mesajda 2 saniye sürdü. Sonuç bulan arama kısa mesajlarda 0,1 saniye, 100.000 karakterlik mesajlarda 0,5 saniye sürdü. Arama sürerken servisteki başka bir iş en çok 47 milisaniye bekledi.

### Eklenen görseller

Kullanıcının mesajına eklediği görselin kendisi `media-jobs`'tadır. `chat` onu cevaptan hemen önce okur ve `model`'e verir (`application/load_images.py`, ADR 0021).

- `chat` kredi ayırmadan önce görsellerin eklenebilir olduğunu `media-jobs`'a sorar. Biri eklenemezse istek `422 image_not_available` alır, `media-jobs` cevap vermezse `503`. Hiçbir satır yazılmaz.
- Mesaj yazılırken `conversation.files_attached` olayı da aynı transaction'da yazılır. `media-jobs` görseli bu olayla sohbete bağlar (`adapters/attached_images.py`).
- Görselli mesajda yeni görsel çizilmez. Yönlendirici yalnızca metni ve görselin yerindeki notu görür.
- Elle seçilen model görsel okuyamıyorsa istek `422 model_cannot_see_images` alır.
- Bir istekte en fazla 10 görsel gider. Sınır aşılınca en eski 5'inin yerine not geçer (`domain/history.py`).
- Okuma en fazla 10 saniye sürer. Okunamayan görsel cevabı durdurmaz, modele yerine not gider ve log'a `media.file_not_read` yazılır.
- Görseller cevap bitene kadar bellekte durur. Bu yüzden toplamları 20 MB'ı aşamaz ve bir kopya aynı anda en fazla 20 görselli cevap üretir. Fazlası `503` alır.

### İçerik denetimi

Cevap üreten dört uç, isteği modele göndermeden önce `model` servisinin `POST /internal/moderation-checks` ucuna sorar (#368). Sıradaki yeri bellidir: zorunlu onaydan ve hız sınırından sonra, `checkFiles` çağrısından ve kredi rezervinden önce. Rezervden sonraya bırakırsam engellenen istekte kullanıcının kredisi ayrılmış ve sohbetinde boş bir hata satırı kalmış olur.

`chat` yalnızca kullanıcının son sorusunun metnini gönderir. Sohbetin geçmişi gitmez: geçmiş gönderildiği anda denetlenmişti, her mesajda yeniden göndermek hem gecikmeyi büyütür hem de eski bir mesaj yüzünden yeni soruyu engellerdi. Eklenen görselin dosyası `chat`'te değil `media-jobs`'ta durduğu için görseli `checkFiles` denetler. Denetim çağrısı yönlendirme sorusuyla birlikte yapılır, ikisi de `model` servisine gider ve ikisi de hatayı yutar. Engellenen istek `422 content_blocked` alır, kendine zarar verme konusunda `content_blocked_self_harm`. İki kod olmasının tek nedeni arayüzün yardım bilgisi göstermesi. Hangi konuya takıldığı kullanıcıya söylenmez.

Denetim cevap vermezse metin isteği geçer. Eklenen görselin denetlenememesi `503 moderation_unavailable` döndürür ve kullanıcı görseli kaldırıp mesajını gönderebilir; o kontrol `media-jobs` tarafında.

Misafirde sıra aynıdır. Ücretsiz hak rezervden sonra düştüğü için engellenen misafirin hakkı yanmaz.

### Hız sınırı

Bir kullanıcı dakikada en fazla 20 cevap isteyebilir. Sayıyı `CHAT_ANSWERS_PER_MINUTE` ayarıyla değiştiririm. Sohbet açma, mesaj gönderme ve yeniden üretme aynı sayaçtan düşer. Sınır dolunca `429 rate_limited` döner, `Retry-After` başlığı kaç saniye bekleneceğini söyler.

- Sayma `model` çağrılmadan hemen önce yapılır (`application/send_message.py`). Aynı `Idempotency-Key` ile tekrarlanan istek, olmayan sohbete gelen istek ve `chat` doluyken gelen istek sayılmaz.
- Sayaç Redis'te durur (`adapters/answer_limit.py`). Redis kapalıysa istek `503` alır ve soru kaydedilmez. `model` de Redis olmadan cevap üretmediği için isteği kabul etmenin faydası olmazdı, kullanıcı yalnızca yarım kalmış bir soru görürdü.

### Cevabı durdurma

Durdurma ucu `api/messages.py` dosyasında, kodu `application/cancel_answer.py` dosyasında. Uç mesajın `cancel_requested_at` alanını doldurur, `model`'in durdurma ucunu çağırır ve `202` döner. Cevap zaten bitmişse hiçbir şey yapmaz, `200` ile son halini döner.

Cevabın son durumunu yalnızca üretici yazar. `model` akışı `cancelled` olarak bitirince üretici o ana kadar gelen metni kaydeder, mesaj `cancelled` olur ve `message.completed` olayı yazılır. Kullanıcı durdurulan kısmın ücretini öder.

Her süreç saniyede bir, kendi akan cevaplarının hepsini tek sorguyla kontrol eder. Durdurulması istenen bir cevap görürse `model`'i bir kez daha çağırır. İsteği alan kopya `model`'e ulaşamadan çökmüş olsa bile cevap böylece durur. Akan cevap yokken sorgu atılmaz.

`model` ya da Redis durdurmayı alamazsa cevap sonuna kadar üretilir. Kullanıcı hata görmez, log'a `model.cancel_not_delivered` yazılır. Redis cevap vermiyorsa durdurma ucunun dönmesi birkaç saniye sürebilir, çünkü `model` üç kez denenir.

### Cevabı yeniden üretme

Yeniden üretme ucu da `api/answers.py` dosyasında, kodu `application/send_message.py`'deki `regenerate`. Mesaj gönderme akışının aynısını kullanır. Farkı, yeni bir soru yazmaması ve cevabı aynı sıraya yeni bir sürüm (`variant`) olarak eklemesidir. Her sürümün kendi rezervi ve kendi `message.completed` olayı vardır, yani ayrıca ücretlendirilir.

Modele sıranın sorusu ve ondan önceki sıralar gider. Sıranın önceki cevapları gitmez. Yeni sürüm hata verirse sıranın güncel cevabı eski sürüm olarak kalır.

Yalnızca son sıranın cevabı yeniden üretilir. Eski bir sıranın cevabı ya da bir kullanıcı mesajı `409 cannot_regenerate` alır. O sıranın hangi sürümünün kimliği gönderilirse gönderilsin sonuç aynıdır.

Görsel cevabında yeniden üretme aynı uçtan geçer ama `application/send_image.py`'deki `regenerate`'i çağırır. Aynı istek metni (yazıyla istendiyse aynı tarif) ve aynı ayarla media-jobs'ta yeni bir iş açar ve yeni sürümü bekleyen mesaj olarak `201` ile döner. Başarılı görsel de yeniden oluşturulabilir. Her sürüm ayrı bir iştir ve ayrıca ücretlendirilir. Uç mesaja bakıp hangi akışa gideceğini seçer.

Geçmiş okunduktan sonra cevap kaydedilene kadar sohbete başka bir cevap eklenmiş olabilir. Bu yüzden kayıt anında son cevabın hâlâ aynı cevap olup olmadığına bakılır, değilse istek `409 answer_in_progress` alır. Sıra numarasına bakmak yetmez, çünkü yeniden üretme sırayı değiştirmez.

### Görsel isteği

Görsel uçları `api/images.py` dosyasında, kodu `application/send_image.py` dosyasında. Biri yeni sohbet açar, diğeri var olan sohbete görsel isteği ekler. Görsel akmaz. Uç bekleyen cevabı `201` ile döner, arayüz mesajı okuyarak sonucu bekler (ADR 0011, "Görsel cevabı").

Sıra şöyle:

1. Idempotency-Key'e bakarım. Aynı anahtarla gelen tekrar ilk isteğin mesajını `200` ile alır. Sonra hız sınırını sayarım, metin cevabıyla aynı sayaçtan.
2. Cevabın kimliğini anahtardan türetirim (`uuid5`). Aynı istek media-jobs'ta ikinci bir iş açmaz, çünkü createJob cevap kimliğinde tekrarı tanıyor.
3. media-jobs'ta işi açarım, kredi orada ayrılır. Kredi yetmezse, günlük sınır dolduysa ya da görsel modeli yoksa hiçbir şey yazmam ve billing'in kodunu olduğu gibi dönerim.
4. Kullanıcı mesajını ve bekleyen cevabı sohbet kilidiyle tek transaction'da yazarım. Görselin ayarı iki satıra da girer, cevaba işin kimliği ve media-jobs'un seçtiği model yazılır. Sohbette açık bir cevap varsa ya da transaction'ın sonucu belli değilse işi iptal ederim, kredi geri döner.
5. Görseli başlatırım. Başlatamazsam işi iptal ederim. Mesajı iptalin `media.failed` olayı kapatır, kullanıcı "Yeniden dene"yi görür.

Görsel modeline yalnızca bu mesajın metni gider, sohbet geçmişi gitmez. Metin en fazla 4.000 karakter olabilir. Anahtarın denemesi iptal edildiyse ya da iş kapandıysa aynı anahtar `422 idempotency_key_reused` alır, arayüz yeni bir anahtarla gönderir. media-jobs cevap vermezse uç `503` döner. createJob 25 saniyeye kadar sürebildiği için media-jobs istemcisinin okuma süresi 30 saniye.

### Yazıyla istenen görsel

Kullanıcı görseli "+" menüsünü açmadan, sohbete yazarak da isteyebilir (ADR 0018).

- Metin mesajı gelince hız sınırını sayarım, sonra `model`'e son mesajları gönderip görsel istenip istenmediğini sorarım (`adapters/message_router.py`). `model` cevap veremezse mesajı normal sohbet gibi cevaplarım.
- Görsel istendiyse metin cevabı başlamaz. Uç, yukarıdaki görsel sırasını çalıştırır ve akış yerine bekleyen görsel mesajını `201` ile döner. Hız sınırını ikinci kez saymam.
- Görsel modeline kullanıcının mesajı değil, `model`'in yazdığı tarif gider. Tarifi görsel cevabının içerik satırında şifreli saklarım. API'de dönmem, yeniden oluşturma ve sonraki mesajların geçmişi onu kullanır.
- Ayar sohbetteki son görselinkidir. Sohbette görsel yoksa kare ve orta kalitedir.
- Aynı cevapta mesajın görev türü de gelir (kod, çeviri, özet gibi). Türü tahmin isteğiyle `model`'e geri gönderirim, cevabın satırına ve olayına yazılır. Sohbetteki önceki soruların kayıtlı türlerini de gönderirim. `model` bunlara bakıp türün kuralını uygular ve sohbette aynı modeli kullanmayı sürdürür (#349). Yeniden üretilen cevap, sorunun kayıtlı türünü devralır ama tür kuralına bakılmaz, genel model cevaplar.
- Yeniden üretmede bu soruyu sormam. Metin cevabı metin olarak, görsel aynı tarifle yeniden oluşur.
- Misafire görsel oluşturmam. İsteği `403 membership_required` alır, hiçbir şey kaydetmem ve ücretsiz hakkı düşmez.

Aynı isteğin iki kopyası aynı anda gelirse `model` birine metin, diğerine görsel diyebilir. Önce yazan kazanır. Metin kazandıysa açılmış görsel işini iptal ederim.

### Cevabı beğenme

Beğenme ucu `api/messages.py` dosyasında, kodu `application/rate_answer.py` dosyasında. Tek uç üç işi de yapar: `like` beğenir, `dislike` beğenmez, `null` seçimi geri alır. Yeni seçim eskisinin yerine geçer.

Beğeni tek bir cevap sürümüne aittir, yeniden üretilen cevap seçimsiz başlar. Mesajları okuyan uçlar seçimi `rating` alanında döner, bu yüzden sayfa yenilenince seçim kalır.

Yalnızca biten ve metni olan cevap işaretlenebilir. Soru, akan cevap ve hata veren cevap `409 cannot_rate` alır. Başka bir çalışma alanının ya da silinmiş bir sohbetin cevabı `404` alır.

### Cevabı şikâyet etme

Şikâyet ucu `api/messages.py` dosyasında, kodu `application/report_answer.py` dosyasında. Üye altı nedenden birini seçer ve isterse not yazar. "Başka bir neden" seçerse not zorunludur.

Beğenilebilen her cevap şikâyet edilebilir, diğerleri `409 cannot_report` alır. Şikâyet de tek bir cevap sürümüne aittir. Geri alınmaz. İkinci istek hata vermez ama ilk kaydı da değiştirmez.

Mesajları okuyan uçlar `is_reported` alanını döner. Neden ve not kullanıcıya geri dönmez. Misafir henüz şikâyet edemiyor.

Yönetici şikâyetleri `api/admin_reports.py` dosyasındaki uçlardan okur (#980). Liste en yeniden eskiye gelir, bakılan ve bakılmayan ayrılabilir. İkinci bir uç, hangi modelin hangi nedenle kaç şikâyet aldığını sayar. Hiçbiri mesajın içeriğini dönmez. Şifresi açılamayan not listeyi bozmaz, o satır `is_note_unreadable` ile gelir ve log'a `report.note_unreadable` yazılır.

Şikâyeti "bakıldı" diye işaretlemek denetim kaydına yazılır (ADR 0008). Kayıtlar `GET /v1/admin/chat/audit-logs` ucundan okunur.

## Sohbetler

Sohbetleri listeleme, okuma, değiştirme ve silme uçları `api/conversations.py` dosyasında, sorguları `adapters/saved_conversations.py` dosyasında. Liste en son konuşulan sohbetten başlar. Mesaj göndermek ve cevabı yeniden üretmek sohbeti üste taşır.

Sayfa imleci son sohbetin zamanını ve kimliğini taşır. Yalnızca zamana baksaydım, aynı anda güncellenen iki sohbetten biri sayfa arasında atlanabilirdi. Sayfalar gezilirken yeni mesaj alan bir sohbet ikinci kez gelebilir, arayüz tekrarları kimliğe göre atar.

İmleçleri yazan ve okuyan kod `codit_platform.cursors` modülünde, mesaj listesi de onu kullanır.

Kullanıcı sohbetin başlığını ve model seçimini değiştirebilir. İstekte yalnızca gönderilen alanlar değişir. Elle seçimde model yoksa ya da otomatik seçimle birlikte model gönderilirse uç `422 model_required` döner ve hiçbir şeyi değiştirmez. Adı değişen sohbet listede yer değiştirmez.

### Silme

Silinen sohbet hemen görünmez olur. Satırları tabloda kalır, `purge_after` alanına 30 gün sonrası yazılır. Süre `application/manage_conversations.py` içindeki `DELETED_KEPT_FOR` değerindedir. O zaman gelince satırları `chat-worker`'ın temizlik görevi kalıcı olarak siler.

Silinen sohbette akan bir cevap varsa durdurulur. Yol durdurma ucundakiyle aynıdır, üretilen kısım ücretlendirilir. Aynı sohbeti ikinci kez silmek yine `204` döner ve temizlik zamanını ertelemez.

### Hesap silme

`user.deleted` gelince worker o hesabın bütün sohbetlerini gizler ve 10 dakika sonrası için silinmeye ayırır. Daha önce silinmiş sohbetler de 30 günü beklemez. Akan cevaba durdurma işareti koyar, cevabı üreten API süreci işareti en geç bir saniyede görür. Kod `application/delete_account.py` ve `adapters/deleted_accounts.py` dosyalarında, süre `domain/deleted_account.py` içindeki `DELETED_ACCOUNT_KEPT_FOR` değerinde. Kuralın tamamı [SCHEMA.md](SCHEMA.md#hesap-silme)'de.

## Mesaj şifreleme

Mesaj içeriği, sohbet başlığı ve isteğin hash'i veritabanına AES-256-GCM ile şifreli yazılır (ADR 0009). İki tür anahtar var:

- Veri anahtarı metni şifreler. `tbl_data_keys` tablosunda kilitli durur.
- Ana anahtar veri anahtarını kilitler. `CHAT_MASTER_KEYS` ayarında durur, veritabanına hiç yazılmaz.

Kod `adapters/data_keys.py` (`DataKeyCipher`), `adapters/env_master_key.py` dosyalarında, şifreleme `libs/platform/codit_platform/aes_gcm.py`'de (media-jobs da aynısını kullanıyor). `DataKeyCipher` açılırken bütün veri anahtarlarını açar. Ana anahtar eksikse ya da yanlışsa `MasterKeyError` verir.

Her şifreli değer kendi satırına bağlıdır. Bir mesajın içeriği başka bir mesajın satırına taşınırsa açılmaz.

`CHAT_MASTER_KEYS` ayarının biçimi `.env.example` dosyasında. Ana anahtar kaybolursa hiçbir mesaj okunamaz. Canlıdaki anahtarın yedeği parola yöneticisinde durmalı, veritabanı yedeklerinin yanında durmamalı.

### Anahtar değiştirme

Anahtarları `chat_service/rotate_keys.py` komutu değiştirir. Komut repo kökünden çalışır, `CHAT_DATABASE_URL` ve `CHAT_MASTER_KEYS` ayarlarını okur. Bir anahtar açılmazsa hata verir ve hiçbir şeyi değiştirmez.

Servis Docker'da çalışıyorsa aynı komut onun içinde çalışır, imajda `uv` yoktur:

```
docker compose exec chat python -m chat_service.rotate_keys messages
```

`CHAT_MASTER_KEYS` değişince `restart` yetmez, kopya eski ayarla açılır. `docker compose --profile apps up -d chat` yeni ayarı okutur.

Veri anahtarını yılda bir kez değiştiriyorum:

1. Komutu çalıştırırım:
   ```
   uv run python -m chat_service.rotate_keys data-key
   ```
2. `chat`'in bütün kopyalarını yeniden başlatırım. Yeniden başlamayan kopya eski anahtarla şifrelemeye devam eder.
3. Eski mesajları, başlıkları, özetleri ve şikâyet notlarını yeni anahtarla yeniden şifrelerim:
   ```
   uv run python -m chat_service.rotate_keys messages
   ```

Üçüncü komut site açıkken çalışır (`adapters/reencrypt.py`). Satırları küçük parçalar halinde kilitler ve her parçayı ayrı kaydeder. O sırada kullanılan bir satırı beklemez, atlar. Yarıda kalırsa yeniden çalıştırırım, kaldığı yerden sürer. Yerelde 20.000 değeri 40 saniyede yeniden şifreledi, bir milyon değer yarım saatten biraz fazla sürer.

Komut sonunda eski anahtarla kaç değer kaldığını yazar (`remaining`). Hiç kalmadıysa iş bitmiştir. Kaldıysa komut hata koduyla biter ve onu yeniden çalıştırırım. Açılamayan satırların kimliği `reencrypt.unreadable` log'unda yazar, onlar olduğu gibi kalır. Kalanların hepsi açılamayan satırlarsa (`unreadable` ile `remaining` eşitse) yeniden çalıştırmak bir şey değiştirmez.

İsteklerin hash'leri 24 saat sonra silindiği için yeniden şifrelenmez. Eski anahtarın satırı da tabloda kalır. Komut veritabanının eski kopyalarını değiştirmez. Yedekler, PostgreSQL'in değişiklik günlüğü (WAL) ve disk görüntüleri eski şifreli değerleri taşır. Güncellenen satırın eski hali de VACUUM çalışana kadar tablo dosyasında kalır. Bu kopyalar saklama süreleri dolana kadar eski anahtarla açılabilir. Önceden çalınmış bir kopyayı hiçbir komut koruyamaz.

Ana anahtarı KMS'e geçerken değiştiriyorum:

1. Yeni bir ana anahtar üretirim ve parola yöneticisine kaydederim. Kimliği eskisinden farklı olur, örneğin `mk2`.
2. `CHAT_MASTER_KEYS`'e yeni anahtarı başa, eskisini sona yazarım (`mk2=...,mk1=...`). `chat`'in bütün kopyalarını yeniden başlatırım.
3. Komutu çalıştırırım. Yalnızca veri anahtarları yeniden kilitlenir, mesajlara dokunulmaz:
   ```
   uv run python -m chat_service.rotate_keys master-key
   ```
4. Eski anahtarı `CHAT_MASTER_KEYS`'ten silerim ve `chat`'i yeniden başlatırım.

Bir anahtarın sızdığından şüphelenirsem ikisini de değiştiririm. İki anahtar aynı süreçte durduğu için biri sızdıysa öbürünü de sızmış sayarım. Yalnızca ana anahtarı değiştirmek yetmez, çünkü eski ana anahtarı ve veritabanının bir kopyasını alan kişi veri anahtarlarını açabilir. Sıra şöyle:

1. Yeni ana anahtarı `CHAT_MASTER_KEYS`'in başına yazarım ve `chat`'in bütün kopyalarını yeni ayarla açarım.
2. `master-key` komutunu çalıştırırım.
3. `data-key` komutunu çalıştırırım. Yeni veri anahtarı yeni ana anahtarla kilitlenir.
4. Eski ana anahtarı ayardan silerim ve bütün kopyaları yeniden açarım.
5. `messages` komutunu `remaining` 0 olana kadar çalıştırırım.

Eski ana anahtarı parola yöneticisinden hemen silmem. Eski veritabanı yedekleri yalnızca onunla açılır, bu yüzden o yedeklerin saklama süresi dolana kadar durur.

## Docker

İmaj repo kökünden derlenir, çünkü `uv.lock` ve `libs/platform` kökte duruyor:

```
docker build -f services/chat/Dockerfile -t codit-chat .
docker run --rm -p 8000:8000 codit-chat
```

İmaja yalnızca chat'in ve `codit_platform`'un bağımlılıkları girer. Testler, geliştirme araçları ve uv girmez. Servis root olarak değil, `app` kullanıcısıyla çalışır. Docker sağlığı `/health`'ten kontrol eder. CI her PR'da imajı derleyip `/health`'i dener.

## Uzun sohbetin özeti

Sohbet çok uzayınca eski mesajların yerine modele özetleri gider (ADR 0020). Sınırların hepsi `domain/summary.py` dosyasında. Özellik açık gelir, `CHAT_SUMMARIES=false` ile kapanır. Açıkken de `model`'de `conversation_summary` kuralı yoksa yeni özet çıkmaz.

İki adımı var:

1. Mesaj gelince `application/summarized_history.py` hazır özetleri okur. Sohbet dolduysa onları eski mesajların yerine koyar.
2. Cevap başladıktan sonra `application/prepare_summaries.py` sohbetin uzayıp uzamadığına bakar. Uzadıysa eski bölümü arka planda özetler, kullanıcı beklemez.

Arayüzdeki halka `GET …/context` ucunu okur. Uç, boyları mesajların şifresini açmadan hesaplar. Sessiz hazırlık bu cevapta görünmez. Kullanıcı "Topla" derse (`POST …/context/summary`) sohbetin dolması beklenmez, çıkan özetler hemen kullanılır. İstek cevap sınırına sayılır.

Çıkmayan bölüm bir kez daha istenir. Yine çıkmazsa sohbet tam geçmişle devam eder ve sonraki mesajda yeniden denenir. Servis kapanırken süren özetler kesilir, bitmiş olanlar kaydedilir.

## Import kuralları

Bu klasördeki `ruff.toml` dosyası diğer servislerin paketlerini yasaklar. Katmanların kuralları `chat_service/<katman>/ruff.toml` dosyalarındadır. Alt klasördeki `ruff.toml`, üstteki yasak listesini devralmaz, onun yerine geçer. Bu yüzden diğer servislerin yasağı her katman dosyasında tekrar yazılıdır. Yeni bir yasak eklerken bütün dosyalara eklenmesi gerekir.
