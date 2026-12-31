# Olaylar (events)

Servisler arası asenkron iletişimin sözleşmeleri. Olaylar RabbitMQ ile taşınır (ADR 0003). Şemalar JSON Schema (2020-12) biçimindedir. Kod değişmeden önce burası güncellenir.

## Zarf ve içerik

Her olay iki kısımdan oluşur:

- **Zarf** ([envelope.schema.json](envelope.schema.json)): her olayda aynıdır. `event_id`, `event_type`, `event_version`, `occurred_at`, `producer`, `trace_id`.
- **İçerik** (`payload`): olaya özeldir. Her olayın kendi dosyasında tanımlıdır.

Örnek:

```json
{
  "event_id": "5b1e…",
  "event_type": "user.registered",
  "event_version": 1,
  "occurred_at": "2026-12-08T07:02:00Z",
  "producer": "account",
  "trace_id": "4bf92f…",
  "payload": {
    "user_id": "u-11…",
    "workspace_id": "w-A…",
    "trial_session_id": "t-1…"
  }
}
```

## Olay listesi

| Olay | Yayınlayan | Dinleyenler | Dosya |
| --- | --- | --- | --- |
| `user.registered` | account | chat | [user.registered.v1.json](user.registered.v1.json) |
| `user.deleted` | account | chat, billing, usage, media-jobs | [user.deleted.v1.json](user.deleted.v1.json) |
| `message.completed` | chat | billing, usage | [message.completed.v1.json](message.completed.v1.json) |
| `message.failed` | chat | billing, usage | [message.failed.v1.json](message.failed.v1.json) |
| `media.completed` | media-jobs | chat, billing, usage | [media.completed.v1.json](media.completed.v1.json) |
| `media.failed` | media-jobs | chat, billing, usage | [media.failed.v1.json](media.failed.v1.json) |
| `model.tried` | model | billing, usage | [model.tried.v1.json](model.tried.v1.json) |
| `conversation.purged` | chat | media-jobs | [conversation.purged.v1.json](conversation.purged.v1.json) |
| `conversation.files_attached` | chat | media-jobs | [conversation.files_attached.v1.json](conversation.files_attached.v1.json) |

`conversation.purged`, sohbetin kalıcı silinmesidir. Kullanıcının sohbeti silmesi bu olay değildir, chat o sohbeti 30 gün geri getirilebilir tutar. Olay o süre dolunca ya da hesap silinince yayınlanır. `media-jobs` olay gelince sohbetin görsellerini ve iş kayıtlarını siler. Olay kaybolursa ya da ölü mektup kuyruğunda kalırsa görseller kalmasın diye chat-worker günde bir `media-jobs`'tan görselli sohbetlerin listesini ister (`listConversationsWithMedia`). Kendinde bulamadığı her sohbet için olayı yeniden yayınlar. Aynı sohbet için iki olay gelebilir, dinleyen servis ikincisini zararsız sayar.

`conversation.files_attached`, üyenin yüklediği görselleri bir mesajla gönderdiğini söyler. `chat` onu mesajla aynı transaction'da yazar. `media-jobs` olay gelince görsellere sohbetin kimliğini yazar. Olay gelmezse görsel 24 saat sonra silinir, çünkü hiçbir mesaja bağlanmamış sayılır ([ADR 0021](../../docs/adr/0021-gorsel-girisi.md)). Sohbet bu arada kalıcı olarak silindiyse görsel bağlandıktan sonra o da silinir.

`model`, `model.tried` olayını modele istek gitmeden önce giden kutusuna yazar ve sonuç gelene kadar en fazla 2 dakika bekletir. `model` o arada çökerse olay `interrupted` koduyla ve `cost_unknown` notuyla gider. Bu yüzden `occurred_at` denemenin başladığı andır.

Uzun sohbetin özetinde de olay önce yazılır (`purpose = summary`). Mesajın görsel isteyip istemediğine bakan istekte ise olay sonuç gelince yazılır, çünkü önce yazmak her mesajı biraz geciktirirdi.

Ölçüm betikleri LiteLLM'e doğrudan sorar (`purpose = script`). Olayları `model` yazar, ama ancak ölçüm bitince. Bu olayda `occurred_at` olayın yazıldığı an değil, sorunun sorulduğu andır. Aynı ölçüm iki kez bildirilebilir, `try_id` aynı kaldığı için `usage` ikincisini yok sayar.

### Planlanan, henüz dinleyeni olmayanlar

Şu olaylar ilk mimaride yazılmıştı ama şu an hiçbir servis bunlara ihtiyaç duymuyor. Dinleyen bir servis çıktığında şemaları yazılır ve yukarıdaki listeye taşınır:

`consent.changed`, `model.added`, `model.deactivated`, `model.price_changed`, `credit.settled`, `payment.succeeded`.

## Kurallar

- Olay adı `<konu>.<geçmiş zaman fiili>` biçimindedir: `message.completed`, `user.deleted`.
- Olay bir **haberdir**, emir değildir. "Bu oldu" der; dinleyenin ne yapacağını söylemez. Örneğin `user.deleted` neyin silineceğini söylemez, her servis kendi kuralını uygular.
- Mesaj içeriği, sohbet başlığı ve istek metni hiçbir olaya yazılmaz. Hiçbir şema `content`, `email`, `ip`, `token` gibi kişisel veri taşıyan bir alan adı tanımlamaz. Liste log'un gizleme listesiyle aynıdır (`codit_platform.log.SENSITIVE_KEYS`), kuralı `tests/contracts/test_event_privacy.py` denetler.
- Olayların sırası garanti değildir. Dinleyen servis, bir olayın kendisinden önce yazılmış başka bir olaydan önce gelebileceğini hesaba katar.
- Para tam sayıdır: USD mikro-cent.
- Yayınlayan servis olayı outbox deseniyle gönderir. Dinleyen servis `event_id`'yi `tbl_processed_events` tablosuna yazar; tekrar gelen olayı yok sayar.
- İşlenemeyen olay ölü mektup kuyruğuna düşer (ADR 0003). Ayrıntısı aşağıda, "RabbitMQ düzeni" bölümünde.

## Hata kodları

`message.failed` ve `media.failed` olaylarındaki `error_code` alanının değerleri bu tablodadır. chat'in akış hata olayı (`error`) ve mesajın `error_code` alanı da aynı kodları kullanır. Yeni bir kod önce bu tabloya eklenir.

| Kod | Ne oldu | Hangi olayda |
| --- | --- | --- |
| `provider_error` | Sağlayıcı hata verdi (yedek model dahil). Görselde: istek LiteLLM'e hiç gitmedi (bağlantı kurulamadı, devre açık) ya da LiteLLM bir hata kodu döndü (`429`, `500`, `503`, içerik dışı `400` …). Sağlayıcının desteklemediği boyut da buraya girer. | `message.failed`, `media.failed` |
| `timeout` | Cevap ya da iş süre sınırını aştı. Görselde `media-jobs`'un sağlayıcıyı bekleme süresi doldu ya da LiteLLM `408` veya `504` döndü. | `message.failed`, `media.failed` |
| `rejected` | Sağlayıcı görsel isteğini içeriği yüzünden reddetti (OpenAI'da `400`, `image_generation_user_error`). OpenAI boyut hatasını da bu türle döndürür, o cevapta `param` alanı `size` olur ve iş `provider_error` sayılır. Kullanıcı nedenini görür, kredisi düşmez. | `media.failed` |
| `not_started` | Görsel işi hiç başlamadan kapandı: `chat` iptal etti, istek metni hiç gelmedi ya da model rezervden sonra pasifleşti. Sağlayıcıya gidilmediği için tutar kesin 0'dır. | `media.failed` |
| `save_failed` | Sağlayıcı görseli verdi ama `media-jobs` onu kaydedemedi: cevap okunamadı (`200` geldi ama gövde ya da görsel bozuk), tanınmayan tür, 20 MiB'ı aşma, şifreleme, depo ya da veritabanı. Sağlayıcının bilinen ücreti `cost`'a, bilinmeyen kısmın tahmini `platform_cost`'a yazılır. Kullanıcıdan alınmaz. | `media.failed` |
| `model_unavailable` | `model` servisi cevap isteğini kabul etmedi (ör. 409, 503). `model_id` tahmindeki birinci tercihtir. Sağlayıcı çağrılmadığı için tutar kesin 0'dır ve `cost_notes` boş listedir. Tek istisna 409'dur, o zaman harcama `model`'e sorulur. | `message.failed` |
| `connection_lost` | `chat` ile `model` arasındaki bağlantı koptu. Kullanıcının tarayıcısının kopması hata değildir. | `message.failed` |
| `interrupted` | Cevap `chat` tarafında yarıda kaldı: `chat` çöktü ve mesajı bekçi görev kapattı, `chat` kapanırken cevap yetişmedi ya da cevabı üreten görev beklenmeyen bir hata aldı (ADR 0011). `chat` harcamayı `model`'e sorar. Öğrenemezse olayı en fazla 1 saat bekletip yeniden sorar, yine öğrenemezse `cost_unknown` yazar. Görselde: `media-jobs` iş sürerken kapandı ya da çöktü ve işi süpürme görevi kapattı, istek LiteLLM'e gittikten sonra bağlantı cevap gelmeden koptu, ya da görseli üreten görev görsel gelmeden beklenmeyen bir hata aldı. | `message.failed`, `media.failed` |

`model.tried` olayının `error_code` değerleri panelin gösterdiği hatalardır: `unknown_model`, `auth_failed`, `rate_limited`, `rejected`, `timeout`, `provider_error`. Anlamları `contracts/openapi/model.yaml`'da, `TryResult` şemasında yazıyor. Panelin görmediği bir kod daha var: `interrupted`, sonuç olaya yazılamadı demektir, ör. `model` deneme sürerken çöktü.

Bu kodlar HTTP hata kodlarından ayrıdır. Örneğin `model_not_available` (422), elle seçilen model aktif olmadığında istek daha başlamadan dönen HTTP kodudur ve hiçbir olay üretmez.

## Maliyet notları

`message.completed`, `message.failed`, `media.completed` ve `media.failed` olaylarında maliyet iki alandadır. `cost` cevabın tutarıdır, tamamlanan cevapta kullanıcının kredisi buna göre düşer. `platform_cost` ona eklenen ve kullanıcıdan alınmayan tutardır. Bize toplam maliyet ikisinin toplamıdır. `model.tried` olayında yalnızca `cost` vardır, çünkü yöneticinin denemesinin tamamını platform öder.

`cost_notes` tutarın neden tahmini ya da eksik olduğunu söyler. Yeni bir not önce bu tabloya eklenir.

| Not | Ne oldu |
| --- | --- |
| `counted_text` | Sağlayıcı token sayısını göndermedi, çoğunlukla cevap yarıda kaldığı için. Sayıyı metinden tahmin ettim. |
| `hidden_thinking` | Cevap yarıda kaldı. Düşünmenin tutarını aynı model ve ayardaki biten cevapların ortalamasıyla tahmin ettim. Ortalamayı bilmiyorsam bunun yerine `cost_unknown` yazdım. |
| `no_usage_reported` | Sağlayıcı token sayısını göndermedi. Metinde: istek metin gelmeden hata verdi, sağlayıcı isteği işlemiş olabileceği için tutarı tahmin ettim. Görselde: iş tamamlandı ama sayı gelmedi (LiteLLM bu durumda 0 yazıyor). Görselin token'ı boyut ve kaliteyle sabit olduğu için tutarı o boyut ve kalitenin tablosundan aldım ve **kullanıcıdan bu tahmin düşer**. `usage_estimated` de `true` olur. |
| `failed_attempt` | İstek yeniden denendi ya da yedeğe geçti. Tek başına tahmin anlamına gelmez. |
| `cost_unknown` | Tutarın tamamını ya da bir kısmını öğrenemedim. Yazan tutar eksik olabilir. |

Web araması yapılan cevapta ([ADR 0017](../../docs/adr/0017-web-aramasi.md)) biten aramaların ücreti `cost`'un içindedir. `web_search_calls`, `web_search_cost` ve `web_search_per_call` bu kısmı ayrıca gösterir, `cost`'a yeniden eklenmez. Arama sürerken cevap kesilirse sağlayıcının o aramanın ücretini alıp almadığını bilemiyorum. O aramanın ücretini ve cevaba girmiş olabilecek metnin tutarını `platform_cost`'a yazıyorum ve `cost_unknown` notunu düşüyorum. Kullanıcıdan bu tutar düşmez.

`key_costs` aynı toplamı sağlayıcının anahtarlarına böler, yeni bir tutar eklemez. İstek bir anahtarda başarısız olup sıradakiyle cevaplandıysa listede iki anahtar olabilir. Listede anahtarın kendisi değil, `model`'deki kimliği yazar. Görsel isteği tekrar edilmediği için görsel olaylarında en çok bir anahtar olur.

Yedek modele geçilen istekte `fallback_from_cost`, `platform_cost`'un ilk modele ait kısmıdır. Yeni bir tutar değildir. `usage` bu kısmı ilk modelin, kalanı cevabı veren modelin günlük toplamına yazar. `billing` alanı okumaz, kullanıcıdan düşen tutar değişmez.

Görsel işlerinde her sonucun tutarı şöyledir. `cost` bilinen sağlayıcı ücreti, `platform_cost` tahmindir. Aynı tutar ikisine birden yazılmaz.

| Sonuç | `cost` | `platform_cost` | `cost_notes` | Kullanıcıdan düşen |
| --- | --- | --- | --- | --- |
| `media.completed`, token geldi | token × fiyat | 0 | `[]` | `cost` |
| `media.completed`, görsel token'ı geldi, metin token'ı gelmedi | işin `typical_input_tokens`'ı ve gelen görsel token'ı × fiyat | 0 | `[no_usage_reported]` | `cost` |
| `media.completed`, görsel token'ı 0 ya da boş | işin `typical_cost`'u | 0 | `[no_usage_reported]` | `cost` |
| `rejected` | 0 | işin `typical_input_tokens` × giriş fiyatı | `[cost_unknown]` | yok |
| `provider_error` | 0 | 0 | `[cost_unknown]` | yok |
| `timeout`, `interrupted` | 0 | işin `typical_cost`'u | `[cost_unknown]` | yok |
| `save_failed`, token geldi | token × fiyat | 0 | `[]` | yok |
| `save_failed`, görsel token'ı geldi, metin token'ı gelmedi | görsel token'ı × çıkış fiyatı | işin `typical_input_tokens`'ı × giriş fiyatı | `[cost_unknown]` | yok |
| `save_failed`, görsel token'ı 0 ya da boş | 0 | işin `typical_cost`'u | `[cost_unknown]` | yok |
| `not_started` | 0 | 0 | `[]` | yok |

Reddedilen görsel isteğinin ücretli olup olmadığını henüz bilmiyorum (#350). Öğrenince bu tablo değişecek. Birim fiyatlı modelde `rejected` satırının `platform_cost`'u 0'dır.

Bilinen bir boşluk: LiteLLM ile sağlayıcı arasındaki bağlantı istek gittikten sonra koparsa LiteLLM `500` döner. Bu cevap sağlayıcının kendi `500`'ünden ayırt edilemiyor (ADR 0010), bu yüzden `provider_error` sayılır ve `platform_cost` 0 yazılır, oysa sağlayıcı ücret almış olabilir. Kullanıcıdan yine bir şey düşmez, günlük frende de tahmin sayılır (`cost_unknown`). Yalnızca platform giderinin raporu eksik kalır. `media-jobs` her sağlayıcı çağrısını log'a yazdığı için (`media.provider_answered`) bu `500`'ler sayılabilir.

Olaydaki token alanları: `media.completed`'da tutarı tablodan gelen sayılar yazılır, böylece token × fiyat her zaman `cost`'a eşittir. Metin token'ı gelmediyse `input_tokens` işin `typical_input_tokens`'ıdır, görsel token'ı da gelmediyse `output_tokens` `expected_output_tokens`'tır. `media.failed`'de sağlayıcının bildirmediği sayı `null` kalır.

`typical_cost`, `typical_input_tokens` ve fiyat kopyası işin açıldığı anda `model`'den gelir (`model.yaml`, `/internal/media/estimate`). Token fiyatında tutar tek bir hesapla bulunur: `input_tokens × input_per_mtok + output_tokens × output_per_mtok` toplanır, 1.000.000'a bölünür ve yukarı yuvarlanır. `media-jobs` aynı hesabı yapar, `model`'deki fonksiyonla aynı sonucu vermesi gerekir.

Görselin token'ı rezervdeki tahmini aşarsa `billing` önce rezervi, sonra kullanılabilir krediyi kullanır. Kalan fark platform gideri olur (`services/billing/SCHEMA.md`, kesinleştirme kuralı 6). Rezerv metnin bayt sayısıyla hesaplandığı için metin kısmı tahmini aşmaz, aşım ancak görsel token'ı tablodakinden büyük gelirse olur.

Bu alanlar sonradan eklendi, eski olaylarda bulunmaz. `cost_notes` alanı hiç yoksa `usage` notu kendisi çıkarır. Alan boş listeyse tutar kesindir ve `usage` bir şey eklemez. Kurallar şunlar:

- Token sayısı boş olan hata `cost_unknown` alır.
- Sayısı tahmini olan kayıt `counted_text` alır. Düşünme ayarı `none` değilse `cost_unknown` da alır, çünkü düşünmenin tutarı kayıtta yoktur. Ayar boşsa model düşünmüş olabilir, o da böyle işaretlenir.
- Durdurulan cevabın token'ları 0 ise ve tahmini değilse `cost_unknown` alır. İstek modele gitmiş olabilir.
- Yedeğe geçilmişse `failed_attempt` ve `cost_unknown` alır, çünkü ilk modelin tutarı kayıtta yoktur.

## Örnekler ve test

Her olayın en az bir örneği `examples/<olay>.v<sürüm>/` klasöründe durur. Örneğin `message.completed` için üye, elle seçilmiş model ve ücretsiz deneme örnekleri var. Örnekler bir olayın gerçekte neye benzediğini göstermek için yazıldı. Testlerde de kullanılıyorlar.

`tests/contracts/test_event_examples.py` şunları kontrol ediyor:

- Her örnek kendi şemasına uyuyor.
- Örneklerde şemada tanımlı olmayan bir alan yok. Şemalar tanımadıkları alana izin verdiği için yanlış yazılmış bir alan adını ancak bu kontrol yakalıyor.
- Her şemanın en az bir örneği var. Yeni bir olay şeması yazınca örneğini de yazmak gerekiyor, yoksa test düşüyor.
- Bozuk olaylar şemaya takılıyor. Bozuk olayları ayrı dosya olarak tutmuyorum. Test, geçerli bir örnekten tek bir alanı değiştirerek üretiyor. Böylece her bozuk olay yalnızca tek bir nedenle geçersiz oluyor.

Şemada bir kuralı değiştirdiğinde testleri çalıştır:

```
uv run pytest
```

Testler her PR'da CI'da da çalışıyor. Şemaların kendilerinin geçerli JSON Schema olup olmadığını commit öncesi kontroller deniyor.

## RabbitMQ düzeni

Bu bölüm olayların RabbitMQ'da nasıl taşındığını anlatır. Düzenin kendisi `infra/rabbitmq/definitions.json` dosyasında yazılı. Bir servis bir olayı dinlemeye başlayacaksa önce bu bölümü ve o dosyayı güncelliyorum, sonra kodu yazıyorum.

### Olayların bırakıldığı yer

Bütün olaylar tek bir exchange'e gider: `codit.events`. Exchange, RabbitMQ'da haberleri alıp kuyruklara dağıtan noktadır. Türü `topic`.

Yayınlayan servis olayı gönderirken routing key olarak olayın adını yazar, örneğin `message.completed`. RabbitMQ bu ada bakarak olayı hangi kuyruklara koyacağına karar verir. Yayınlayan servis olayın kimlere gideceğini bilmez.

Olay kalıcı (persistent) olarak gönderilir. Mesajın `traceparent` başlığı, olayı yazan isteğin izini taşır (W3C Trace Context). Dinleyen servis izi bu başlıktan sürdürür. HTTP isteğinde olduğu gibi iz bilgisi gövdede değil başlıkta gider. OpenTelemetry'nin kuyruklar için önerdiği yol budur. Zarftaki `trace_id` insanlar içindir. Destek isteyen kullanıcının numarasıyla olay da bulunabilir. Ölü mektup kuyruğundaki bir olay elle yeniden gönderilirken başlıklar kaybolsa bile bu numara kalır. Yayınlayan servis, RabbitMQ olayı aldığını onaylamadan (publisher confirm) outbox satırını gönderildi olarak işaretlemez.

### Her servise bir kuyruk

Olay dinleyen her servisin tek bir kuyruğu var. Kuyruğun adı `<servis>.events`. Servis kendi kuyruğundan okur, başka bir servisin kuyruğuna dokunmaz.

| Kuyruk | Gelen olaylar |
| --- | --- |
| `chat.events` | `user.registered`, `user.deleted`, `media.completed`, `media.failed` |
| `billing.events` | `user.deleted`, `message.completed`, `message.failed`, `media.completed`, `media.failed`, `model.tried` |
| `usage.events` | `user.deleted`, `message.completed`, `message.failed`, `media.completed`, `media.failed`, `model.tried` |
| `media-jobs.events` | `user.deleted`, `conversation.purged`, `conversation.files_attached` |

`account` ve `model` hiçbir olayı dinlemedikleri için onların olay kuyruğu yok. Worker'ları yalnızca `account-worker.alive` ve `model-worker.alive` kuyruklarını dinler. Bu kuyruklara hiçbir olay gelmez. Panel, dinleyen olup olmadığına bakarak worker'ın açık olduğunu anlar ([ADR 0023](../../docs/adr/0023-sistem-sagligi.md)). Bir olayı iki servis dinliyorsa RabbitMQ olayın birer kopyasını iki kuyruğa da koyar.

Kuyruklar quorum türündedir. Bu tür kuyruklar diske yazılır, RabbitMQ yeniden başlasa da içlerindeki olaylar kaybolmaz.

Kuyrukları ve bağlantıları servisler kendileri açmaz, düzen dosyası açar. Bu yüzden servisin bir olayı dinlemeye başlaması için bağlantının dosyaya eklenmesi gerekir.

### İşlenemeyen olaylar

Dinleyen servis olayı işleyip veritabanına yazdıktan sonra RabbitMQ'ya onay (ack) verir. İşleyemezse olayı reddeder ve kuyruğa geri koyar. RabbitMQ olayı bir süre bekletip tekrar verir.

Bir olay 5 kez işlenemezse RabbitMQ onu kuyruktan çıkarır ve o servisin ölü mektup kuyruğuna taşır. Ayar dosyasında bu sınır `delivery-limit: 4` olarak yazılı, çünkü RabbitMQ ilk teslimi saymıyor, yalnızca başarısız denemeleri sayıyor. Servis işleyemediği olayı `basic.reject` ile geri koyuyor. RabbitMQ 4.3'ten beri `basic.nack` deneme sayısını artırmıyor. `nack` ile geri konan hatalı bir olay sonsuza kadar dönerdi. Bu kural kuyruğa değil, bir policy'ye yazılı. Policy, RabbitMQ'da kuyrukları silmeden değiştirilebilen bir ayar. Bu kuyruğun adı `<servis>.events.dlq`. Olaylar oraya `codit.events.dlx` exchange'i üzerinden gider. Ölü mektup kuyruğundaki olay silinmez, neden işlenemediğine bakılana kadar orada bekler. Hatalı tek bir olay, arkasındaki olayların işlenmesini durdurmaz.

Bir servisin işleyemediği olay yalnızca o servisin ölü mektup kuyruğuna gider. Aynı olayın diğer servislerdeki kopyaları etkilenmez.

Düzelttiğim bir hatadan sonra oradaki olayı kuyruğa elle geri koyabilirim. Servisler işledikleri olayların kimliğini 90 gün saklar. Bu yüzden 90 günden eski bir olayı geri koymam, servis onu daha önce işlediğini artık bilemez.

RabbitMQ olayı ölü mektup kuyruğuna taşırken de kaybetmez (karar 2026-12-31, #1109). Olay, ölü mektup kuyruğu onu aldığını onaylayana kadar asıl kuyrukta kalır. Bunu policy'deki `dead-letter-strategy: at-least-once` ayarı sağlıyor. Yanındaki `overflow: reject-publish` olmazsa RabbitMQ hata vermeden eski davranışa döner ve olay taşınırken kaybolabilir.

- Ölü mektup kuyruğu olayı alamıyorsa RabbitMQ yaklaşık 3 dakikada bir yeniden dener. Bunu 4.4.2'de denedim. Bağlantısı kopuk bir ölü mektup kuyruğunu geri bağlayınca olay 176 saniye sonra ulaştı. Aynı denemede eski ayar olayı kaybetti.
- Taşınan olay ölü mektup kuyruğuna iki kez düşebilir. Asıl kuyruğa geri taşınınca servis ikincisini `event_id`'sinden tanır.
- Kuyruklara uzunluk sınırı koymadım. Sınır dolsaydı RabbitMQ yeni olayları da geri çevirirdi.
- Policy'yi `at-most-once`'a geri almak, o sırada taşınmayı bekleyen olayları siler. Geri almadan önce ölü mektup kuyruklarının çalıştığına bakmak gerekir.

Bazı olaylar hiç işlenemez. Gövdesi JSON değilse, zarfı sözleşmeye uymuyorsa ya da servisin o olay türü için işleyicisi yoksa olayı tekrar denemenin anlamı yok. Servis böyle bir olayı kuyruğa geri koymaz, doğrudan ölü mektup kuyruğuna gönderir. Olayı, türünü yayınlayan servis göndermemişse de oraya gider (aşağıda, "Kullanıcılar"). Kimliği (`event_id`) daha önce başka türde bir olayda kullanılmış olay da oraya gider. O olayı tekrar sayıp atlasaydım, bir servis gördüğü bir kimliği kendi olayında kullanarak asıl olayın işlenmesini engelleyebilirdi. İşleyici de bir olayın hiç işlenemeyeceğini bildirebilir. O olay da beklemeden ölü mektup kuyruğuna gider.

Geri konan olay hemen tekrar verilmez. Bekleme her denemede 15 saniye uzar:

| Hangi denemeden önce | Bekleme |
| --- | --- |
| 2. deneme | 15 saniye |
| 3. deneme | 30 saniye |
| 4. deneme | 45 saniye |
| 5. deneme | 60 saniye |

Olay ölü mektup kuyruğuna düşmeden önce toplam iki buçuk dakika beklemiş olur. Kilitlenen bir kayıt ya da yeniden başlayan bir servis gibi geçici sorunlar çoğunlukla bu sürede geçer. Beklemeyi servis değil RabbitMQ yapar. Olay bu sırada serviste yer tutmaz, arkasındaki olaylar işlenmeye devam eder. Servis o arada kapanıp açılırsa olay deneme hakkı kaybetmez.

Süreler `delayed-retry-min` ve `delayed-retry-max` ayarlarıyla aynı policy'de yazılı. `delayed-retry-type: failed` yalnızca `basic.reject` ile geri konan olayı bekletir. Servisin kapanırken `basic.nack` ile bıraktığı olay beklemeden tekrar verilir. Bu ayarlar RabbitMQ 4.3 ile geldi, daha eski bir sürümde çalışmaz.

Altyapı hataları bu kuralın dışındadır. Servis veritabanına bağlanamıyorsa ya da bağlantı havuzu doluysa sorun olayda değildir. Olayı geri koysaydım birkaç dakikalık bir kesintide kuyruktaki bütün olaylar beş haklarını bitirir ve ölü mektup kuyruğuna düşerdi. Bu yüzden servis olayı geri koymaz. Aynı teslim içinde artan aralıklarla (1, 2, 4 saniye, en fazla 30 saniye) yeniden dener. Olay bu sürede deneme hakkı yemez.

Servis kapanırken yeni olay almaz ve işlenmekte olan olayları en fazla 8 saniye bekler. Bitmeyen olaylar `basic.nack` ile kuyruğa bırakılır ve deneme hakkı yemez. Kanal onaylanmamış bir olayla kapansaydı RabbitMQ bunu başarısız deneme sayardı. Bu yüzden her deploy olaylardan bir hak yerdi.

Bir işleyici en fazla 30 saniye çalışır. Süre dolarsa olay işlenemedi sayılır ve kuyruğa geri koyulur.

Ölü mektup kuyruğundaki olayı yeniden işlemek için şimdilik RabbitMQ'nun yönetim ekranını kullanıyorum. Bunun için ayrı bir araç gerekirse Faz 6'da (izleme) yazacağım.

### Kullanıcılar

Her servis RabbitMQ'ya kendi kullanıcısıyla bağlanır (karar 2026-12-31, #1117). Kullanıcının adı servisin adıdır. Yalnızca kendi kuyruğunu okuyabilir ve yalnızca kendi olay türlerini gönderebilir:

| Kullanıcı | Gönderebildiği olaylar | Okuduğu kuyruk |
| --- | --- | --- |
| `account` | `user.registered`, `user.deleted` | `account-worker.alive` |
| `chat` | `message.completed`, `message.failed`, `conversation.purged`, `conversation.files_attached` | `chat.events` |
| `model` | `model.tried` | `model-worker.alive` |
| `media-jobs` | `media.completed`, `media.failed` | `media-jobs.events` |
| `billing` | yok | `billing.events` |
| `usage` | yok | `usage.events` |

Bu kullanıcılar kuyruk ya da bağlantı açamaz ve silemez. Ölü mektup kuyruklarını da okuyamaz. İzinler `infra/rabbitmq/definitions.json` dosyasında yazılı. Bir test onları şemalardaki `producer` değeriyle karşılaştırıyor. Her şeyi yapabilen `codit` kullanıcısını yalnızca kurulum adımı, yönetim ekranı ve `scripts/smoke_check.py` kullanıyor.

RabbitMQ gönderirken mesajın routing key'ine bakar, gövdedeki `event_type`'a bakmaz. İzinler tek başına yetseydi `model`, `model.tried` etiketiyle içinde `user.deleted` yazan bir olay gönderebilirdi. Bu yüzden dinleyen servis göndereni de denetler:

- Yayınlayan servis bağlandığı kullanıcının adını mesajın `user_id` alanına yazar. RabbitMQ bu adı bağlantıyla karşılaştırır ve başka bir ad yazılmış mesajı kabul etmez.
- Dinleyen servis `user_id`'yi o olay türünü yayınlaması gereken servisle karşılaştırır. Ad farklıysa ya da boşsa olayı işlemez, doğrudan ölü mektup kuyruğuna gönderir ve log'a `consumer.wrong_sender` yazar.
- Olay ölü mektup kuyruğuna düşerken ve elle geri taşınırken `user_id` değişmez. Geri taşınan gerçek bir olay bu yüzden yine işlenir.

Yeni bir olay türü eklerken şemasıyla birlikte iki yeri daha güncelliyorum. Biri düzen dosyasındaki izin, diğeri `libs/platform`'daki `EVENT_PRODUCERS` listesi. Biri eksik kalırsa testler kırmızı olur. Bir türü kaldırırken iznini aynı sürümde kaldırmıyorum, çünkü eski sürüm onu hâlâ gönderiyor olabilir. İzni bir sonraki sürümde kaldırıyorum.

Bu düzen her şeyi engellemiyor. Ele geçirilen bir servis kendi olaylarını yine gönderebilir. Örneğin `account` herhangi bir kullanıcı için `user.deleted` gönderebilir. Çok sayıda olay göndererek diski doldurması da mümkün.

## Sürümler

- Dosya adı sürümü taşır: `message.completed.v1.json`.
- Alan **eklemek** geriye uyumludur: aynı sürümde yapılabilir. Dinleyenler bilmedikleri alanı yok sayar.
- Şemalar dinleyen tarafta esnektir: şemada olmayan bir alan olayı geçersiz yapmaz, dinleyen onu yok sayar. Bu yüzden şemalarda `additionalProperties: false` kullanılmaz.
- Sıkı kontrol yayınlayan taraftadır: yayınlayan servis, testinde ürettiği olayın şemada tanımlı olmayan bir alan içermediğini ayrıca kontrol eder. Yazım hataları (`modle_id` gibi) böylece yayınlanmadan yakalanır.
- Alan **silmek, adını ya da türünü değiştirmek** geriye uyumsuzdur: yeni sürüm dosyası açılır (`v2`). Yayınlayan bir süre iki sürümü birlikte gönderir, tüm dinleyenler geçince eski sürüm kaldırılır.
- Tek istisna, henüz hiçbir servisin yayınlamadığı şemadır. Yolda eski biçimde bir olay olamayacağı için o şema yerinde değişebilir. `media.completed` ve `media.failed` 21 Aralık'ta bu yolla token fiyatına göre değişti.
- İki sürüm birlikte gönderilirken her kopyanın kendi `event_id`'si olur. Dinleyen servis bir olay türünün yalnızca bir sürümünü işler. Desteklemediği sürümü log'a yazar ve onaylar (ack), ölü mektup kuyruğuna göndermez. Böylece aynı olay iki sürümüyle iki kez işlenmez. Servis yeni sürüme geçerken eski sürümün işleyicisini aynı değişiklikte kaldırır.
