# libs/platform

Servislerin ortak altyapı kodu. Python paketinin adı `codit_platform`. `platform` adını kullanamadım, çünkü Python'un standart kütüphanesinde aynı adlı bir modül var ve import'lar karışırdı.

Buraya yalnızca bütün servislerin aynı şekilde ihtiyaç duyduğu altyapı kodu girer: log, tracing, outbox, kuyruk bağlantısı, config. İş kuralı buraya girmez.

## İçindekiler

- `codit_platform.health`: her servisin açtığı `GET /health` ucu. Kuralı `contracts/openapi/README.md` dosyasında.
- `codit_platform.ready`: her servisin açtığı `GET /ready` ucu. Servisin veritabanına ve kullanıyorsa Redis'e en fazla 3 saniyede ulaşıp ulaşmadığına bakar. Ulaşamadığı parçayı log'a `ready.dependency_unavailable` olarak yazar.
- `codit_platform.status`: her servisin açtığı `GET /status` ucu. Veritabanının, Redis'in ve giden kutusunun durumunu söyler. Panelin Sistem sağlığı sayfası için `usage` onu okur.
- `codit_platform.config`: ortak ayarlar (`PlatformSettings`). Ayarları ortam değişkenlerinden, yerelde kökteki `.env` dosyasından da okur. Eksik ya da yanlış bir ayar varsa servis açılırken hata verir. Her servis bu sınıftan türeyen kendi ayar sınıfını yazar.
- `codit_platform.log`: JSON log. Servis açılışta `configure_logging` fonksiyonunu bir kez çağırır, bundan sonra her log satırı tek bir JSON nesnesi olur. uvicorn'un satırları da aynı biçime girer. HTTP istemcisinin (`httpx2`) bilgi satırlarını yazmıyorum, çünkü çağrılan adresi sorgusuyla birlikte taşıyorlar ve sorguda e-posta olabilir.
- `codit_platform.db`: veritabanı bağlantısı. `create_engine` servisin veritabanına bağlanan async bağlantı havuzunu kurar. `NAMING_CONVENTION` kısıtların (primary key, unique, foreign key) ad kuralıdır. Ayrıntısı aşağıda.
- `codit_platform.migrations`: her servisin `migrations/env.py` dosyasının çağırdığı `run_migrations` fonksiyonu.
- `codit_platform.db_grants`: servisin az yetkili veritabanı kullanıcısına izinlerini verir. `run_migrations` onu her çalıştığında çağırır.
- `codit_platform.problems`: bütün hata cevaplarını ortak biçime (Problem Details) çevirir. Ayrıntısı aşağıda.
- `codit_platform.auth`: gelen token'ı doğrular, kullanıcıyı ya da çağıran servisi verir. Ayrıntısı aşağıda.
- `codit_platform.outbox`: outbox yazıcı. `outbox_table` her servisin `tbl_outbox` tablosunu tanımlar, `write_event` olayı iş verisiyle aynı transaction'a yazar. Ayrıntısı aşağıda.
- `codit_platform.outbox_relay`: giden kutusundaki olayları RabbitMQ'ya taşıyan relay. Servisin worker süreci `run_relay`'i çalıştırır. Ayrıntısı aşağıda.
- `codit_platform.consumer`: olay tüketicisi. `processed_events_table` her servisin `tbl_processed_events` tablosunu tanımlar, `process_event` gelen olayı bir kez işler, `run_consumer` kuyruğu dinler. Ayrıntısı aşağıda.
- `codit_platform.audit`: admin denetim kaydı. `audit_logs_table` her servisin `tbl_audit_logs` tablosunu tanımlar, `write_audit_log` kaydı değişiklikle aynı transaction'a yazar. Ayrıntısı aşağıda.
- `codit_platform.audit_router`: denetim kaydını okuyan uç. Ayrıntısı aşağıda.
- `codit_platform.cursors`: sayfalı listelerdeki imleç. `to_cursor` son kaydın yerini istemciye verilecek metne çevirir, `from_cursor` geri okur ve bozuksa `422` döner.
- `codit_platform.cleanup`: süresi dolan kayıtları silen görev. Ayrıntısı aşağıda.
- `codit_platform.deleted_accounts`: silinmiş hesapların listesi. `deleted_accounts_table` her servisin `tbl_deleted_accounts` tablosunu tanımlar, `old_deleted_accounts` 3 yılı dolan satırları siler. Listenin nedeni [docs/DATA_RETENTION.md](../../docs/DATA_RETENTION.md#silmeden-sonra-gelen-veri) belgesinde.
- `codit_platform.worker`: arka plan süreçlerinin ortak açılışı ve kapanışı. `run_worker` log'u ve izlemeyi kurar, Docker SIGTERM gönderince worker'a durmasını söyler. `account-worker`, `chat-worker`, `model-worker` ve `usage-worker` bunu kullanır.
- `codit_platform.worker_alive`: olay dinlemeyen worker'ın açık olduğunu RabbitMQ'da gösterir. `account-worker` ve `model-worker` `run_alive` ile kendi `.alive` kuyruklarını dinler.
- `codit_platform.http_client`: servisler arası HTTP istemcisi. `ServiceClient` zaman aşımı, tekrar deneme ve izlemeyi kendisi yapar. Ayrıntısı aşağıda.
- `codit_platform.redis_client`: Redis bağlantısı. `create_redis` istemciyi en fazla 50 bağlantılık bir havuzla kurar. Havuz doluysa istek, verilen süre kadar sıra bekler.
- `codit_platform.rate_limit`: hız sınırı. `RedisRateLimiter` bir isteği Redis'te sayar ve sınır dolduysa kaç saniye bekleneceğini döner. Ayrıntısı aşağıda.
- `codit_platform.telemetry`: izleme (OpenTelemetry). `configure_telemetry` her isteğe bir iz açar, `current_trace_id` o anki isteğin izinin kimliğini verir. Ayrıntısı aşağıda.
- `codit_platform.gauges`: ölçümler. `LatestGauge` son okunan sayıyı dakikada bir gönderir. `run_every` ile çalışan her işin ve relay'in son başarılı turunun zamanı da kendiliğinden ölçülür (`codit_task_last_success_seconds`).
- `codit_platform.outbox_gauges`: giden kutusunda bekleyen olay sayısını ve en eski olayın gecikmesini 30 saniyede bir ölçer. Kutu okunamazsa eski sayı gönderilmez, panoda "veri yok" görünür.

## İzleme

İz (trace), bir isteğin servisler arasındaki yolculuğudur. Kargo takip numarasına benzer. İsteğe ilk girişte bir numara verilir, numara W3C `traceparent` başlığıyla duraktan durağa taşınır ve her durak kendi adımını (span) bu numarayla kaydeder. Grafana'da numarayı aratınca isteğin bütün yolu görünür.

Servis açılırken uygulama kurulduktan sonra bir kez şunu çağırır:

```python
configure_telemetry(app, service="chat", settings=settings)
```

- İstek `traceparent` başlığıyla gelirse servis o izi sürdürür. Başlık yoksa yeni bir iz başlatır.
- İstek içinde yazılan her log satırına `trace_id` ve `span_id` alanları eklenir. İstek dışında yazılan satırlarda bu alanlar yoktur.
- `/health`, `/ready` ve `/status` izlenmez. Docker ve Traefik `/health`'e sık sık bakar, izler bu kontrollerle dolardı.
- HTTP'si olmayan bir süreç (worker) `app` yerine `None` verir. İzleme ve log gönderimi aynı şekilde kurulur, yalnızca FastAPI bağlanmaz.
- Akan cevabın her parçası için ayrı bir adım açılmaz. Uzun bir cevapta bu adımlar binlerce olurdu.
- İzler `OTEL_EXPORTER_OTLP_ENDPOINT` adresine gönderilir (Docker içinde `http://otel-lgtm:4318`). Adres boşsa izler hiçbir yere gönderilmez, ama `trace_id` yine üretilir ve log'a yazılır. Testler ve izleme kapalıyken yerelde çalışan servis bu yüzden hata satırı basmaz.
- İzler arka planda, toplu halde gönderilir ve isteği bekletmez. Servis kapanırken bekleyen izler gönderilir.
- Log satırları terminale JSON olarak yazılmaya devam eder. Adres verilmişse aynı satırlar OTLP ile Loki'ye de gider. Satırın `extra` alanları Loki'deki kaydın alanları olur. İstek içinde yazılan satır izin kimliğini taşır ve Grafana'da izden o isteğin log'larına geçilebilir. `configure_telemetry` log handler'ını kök logger'a eklediği için `configure_logging`'den sonra çağrılır.
- Göndericinin kendi uyarıları (`opentelemetry`, `urllib3`) Loki'ye gönderilmez, yalnızca terminale yazılır. İzleme kapalıyken gönderici "gönderemedim" diye uyarı yazar. Bu uyarı da gönderilmeye çalışılsaydı her denemede yeni bir uyarı doğardı.

Log'ları Docker'dan toplamak yerine servisin içinden gönderiyorum. Docker'ın log'larını okuyan bir toplayıcıya Docker'ın yönetim bağlantısını (`docker.sock`) vermem gerekirdi, onu Traefik'e de vermedim. Python'un OpenTelemetry log desteği henüz beta. Terminaldeki JSON satırları da `trace_id` taşıdığı için gerekirse log'ları Docker'dan toplamaya geçmek yalnızca bir ayar değişikliği olur.

Hata cevabının (Problem Details) ve olay zarfının `trace_id` alanı `current_trace_id()` ile doldurulacak.

## Veritabanı

Servisler PostgreSQL'e SQLAlchemy ve psycopg 3 sürücüsüyle bağlanır. Adres `postgresql+psycopg://kullanici:parola@sunucu:5432/veritabani` biçiminde olur. `create_engine` başka bir sürücüyle başlayan adresi reddeder. psycopg'yi seçtim, çünkü aynı sürücü hem async hem normal çalışıyor. Uygulama async bağlanıyor, Alembic ise aynı adresle normal bağlanabiliyor.

Engine servis açılırken bir kez kurulur ve kurulurken veritabanına bağlanmaz. Bağlanmak en fazla 5 saniye beklenir. Havuz, bir bağlantıyı vermeden önce bağlantının hâlâ açık olup olmadığına bakar.

Bir sürecin havuzu en fazla 15 bağlantı açar. `chat` ve `model` API'lerinde bu sayı `CHAT_DB_MAX_CONNECTIONS` ve `MODEL_DB_MAX_CONNECTIONS` ayarlarından gelir. PostgreSQL'in toplam sınırı 100. Bir servisin kopya sayısını artırırken bütün süreçlerin toplamına bakmak gerekir. Havuz bağlantıyı ihtiyaç olunca açar ve sonra kapatmaz.

Engine `hide_parameters=True` ile kurulur. SQLAlchemy normalde hata metnine sorgunun değerlerini de yazar. Yakalanmayan bir hata log'a metniyle gittiği için bu değerler log'a düşerdi. PostgreSQL'in kendi ayrıntı satırı ise gizlenmez: benzersizlik hatası `Key (email)=(...) already exists` diye değeri yazar. Bu yüzden kişisel veri taşıyan bir UNIQUE sütuna yazan kod bu hatayı yakalamalıdır.

Her servis kendi `MetaData` nesnesini bu ad kuralıyla açar:

```python
from codit_platform.db import NAMING_CONVENTION
from sqlalchemy import MetaData

metadata = MetaData(naming_convention=NAMING_CONVENTION)
```

Ad kuralı olunca kısıtlara elle ad vermem gerekmiyor. Örneğin `tbl_conversations` tablosundaki `slug` sütununun UNIQUE kısıtı kendiliğinden `uq_tbl_conversations_slug` adını alır. Alembic bir kısıtı sonradan değiştirmek ya da silmek istediğinde onu bu adla bulur.

Tabloları Alembic kurar. Migration uygulama açılırken değil, ayrı bir komutla çalışır. Her servisin `migrations/env.py` dosyası yalnızca `codit_platform.migrations.run_migrations` fonksiyonunu çağırır. Bu fonksiyon veritabanına normal (async olmayan) bağlanır ve henüz uygulanmamış migration'ları sırayla uygular. Her migration kendi transaction'ında çalışır. Biri hata verirse öncekiler kalır. Hata düzeltilip komut tekrar çalıştırılınca kaldığı yerden devam eder. Örnek kurulum `services/chat` klasöründe, komutlar `services/chat/README.md` dosyasında.

`run_migrations` işini bitirince servisin az yetkili kullanıcısına (`app_role`, ör. `chat_app`) izinlerini verir. Yeni bir tablo ekleyen migration'da ayrıca izin yazmak gerekmez. Kullanıcı bütün tablolarda satır okur ve yazar. Denetim kaydında yalnızca okur ve ekler, `alembic_version` tablosuna hiç dokunamaz. Kullanıcı henüz açılmamışsa komut hata verip durur. Yönetici kullanıcıyla çalışan testlerde ise log'a yalnızca `migrations.app_role_missing` yazılır. Kullanıcıların nasıl açıldığı [infra/README.md](../../infra/README.md#az-yetkili-ikinci-kullanıcı) dosyasında.

## Hata cevapları

Bütün servisler hatayı aynı biçimde döner. Biçim `contracts/openapi/README.md` dosyasının 1. bölümünde yazılı. Servis `main.py` dosyasında bir kez `add_problem_handlers(app)` çağırır, sonra `api/` katmanında hatayı şöyle döner:

```python
raise ProblemError(404, "not_found")
raise ProblemError(409, "answer_in_progress", extra={"message_id": str(message_id)})
```

- `type` ve `title`, `code`'dan türetilir. Aynı hata her serviste aynı adı taşır.
- FastAPI'nin kendi hataları da (olmayan adres, geçersiz alan, bozuk JSON) bu biçime çevrilir. FastAPI normalde geçersiz alanın değerini cevaba yazar. Ben yalnızca alanın yolunu ve hata kodunu yazıyorum, çünkü değer kişisel veri olabilir.
- Başka bir servise ulaşılamazsa (`ServiceUnavailableError`) cevap `503 service_unavailable` olur. Hangi servisin cevap vermediği yalnızca log'da yazar.
- Beklenmeyen bir hata `500 internal_error` döner. Ayrıntısı `request.unhandled_error` satırında, izin kimliğiyle birlikte durur. Kullanıcı `trace_id`'yi verince hata Grafana'da bulunur. uvicorn aynı hatayı bir kez daha yazar, o satırda izin kimliği olmaz.

## Token doğrulama

Token imzalı bir kimlik kartına benzer. Keycloak kartı imzalar, servis de imzanın gerçek olup olmadığına Keycloak'ın herkese açık anahtarıyla bakar. Kurallar `contracts/openapi/README.md` dosyasının 2. ve 5. bölümlerinde.

Servis `main.py` dosyasında bir kez `add_auth(app, TokenVerifier(keycloak, issuer=...))` çağırır. Sonra her uç istediği kimliği bağımlılık olarak yazar:

| Bağımlılık | Kim geçer | Geçemeyen |
| --- | --- | --- |
| `current_user` | Profili olan kullanıcı | `401 unauthenticated`, profili yoksa `401 profile_required` |
| `current_admin` | `admin` rolü olan kullanıcı. `/v1/admin/` uçları kullanır | `current_user`'ın verdikleri, rolü yoksa `403 forbidden` |
| `current_identity` | Giriş yapmış herkes, profili olmasa da. `/v1/me` uçları kullanır | `401 unauthenticated` |
| `calling_service("chat")` | Adı verilen servisler | Token geçersizse `401`, başka servis ya da kullanıcıysa `403 forbidden` |

- `User.consents`, kullanıcının verdiği zorunlu onayları taşır, ör. `terms:v1`. Hangilerinin gerektiğine uç kendisi karar verir.
- Yalnızca `RS256` imzası kabul edilir. Token'ın kendi başlığında yazan algoritmaya güvenilmez. İmza, süre, `iss`, `aud` ve `typ` birlikte kontrol edilir.
- Anahtarlar bellekte tutulur ve saatte bir yenilenir. Keycloak o sırada cevap vermezse eldeki anahtarlarla devam edilir. Hiç anahtar yokken Keycloak'a ulaşılamazsa cevap `503` olur.
- Tanınmayan bir anahtar kimliği gelirse anahtarlar yeniden sorulur, ama en sık 30 saniyede bir. Keycloak anahtarını değiştirince yeni token'lar en fazla 30 saniye `401` alabilir.
- Reddedilen token'ın nedeni `auth.token_rejected` satırında yazar. Token'ın kendisi log'a yazılmaz.

PyJWT'yi ekledim, çünkü imza doğrulamayı kendim yazmak güvenli olmazdı. Anahtarları onun hazır istemcisiyle değil `ServiceClient` ile alıyorum. Hazır istemci async değil, bu yüzden Keycloak yavaşlayınca bütün istekleri bekletirdi.

## Outbox

Outbox bir "giden kutusu" tablosudur. Servis bir işi kaydederken o işin haberini (olayı) aynı transaction'da `tbl_outbox` tablosuna yazar. Ya ikisi birden kaydedilir ya da hiçbiri. Böylece "mesaj kaydedildi ama haber kayboldu" durumu yaşanmaz. Olayı tablodan alıp RabbitMQ'ya taşıyan süreç ayrı bir iştir (#42).

Tablo her servisin kendi veritabanında durur, tanımı ise burada, tek yerdedir. Servis tabloyu kendi `tables.py` dosyasında açar:

```python
metadata = MetaData(naming_convention=NAMING_CONVENTION)
outbox = outbox_table(metadata)
```

Tabloyu veritabanında servisin kendi migration'ı kurar. `outbox_table` sonradan değişirse her servis için yeni bir migration gerekir. Servisin migration testi bunu unutmamı engelliyor: tanım değişip migration yazılmazsa test kırmızı olur. Örneği chat'in ilk migration'ı.

Olayı yazmak için:

```python
async with session.begin():
    ...  # iş verisini yaz
    await write_event(
        session, outbox, event_type="message.completed", event_version=1, payload={...}
    )
```

- `write_event` commit etmez. Commit'i iş verisini yazan kod yapar.
- Payload JSON'a hazır olmalı. UUID ve tarih gibi değerler önce yazıya çevrilir, çevrilmemişse `write_event` hata verir. Olay adı zarftaki biçime uymuyorsa ya da sürüm 1'den küçükse de hata verir.
- `hold` verilirse relay olayı o süre dolana kadar göndermez. `chat` bunu, harcamasını sonradan öğreneceği hata olayında kullanıyor. Olayın zamanı (`occurred_at`) yine yazıldığı andır.
- Olay, isteğin izini (`traceparent`) taşır. İz yoksa (örneğin arka plandaki bir iş yazıyorsa) olay için kısa bir `outbox.write` adımı açılır. Böylece bu iz de Grafana'da kökü olan bir iz olarak görünür.
- Payload'ın şemaya uyduğunu çalışırken denetlemiyorum. Sözleşme bu kontrolü yayınlayan servisin testine veriyor (`contracts/events/README.md`, Sürümler). Kişisel veri taşıyan alan adları da çalışırken değil, şemalar yazılırken bir testle yakalanıyor. Bu kontrol canlıda tetiklenseydi kullanıcının işlemi de geri alınırdı.

## Admin denetim kaydı

Admin'in yaptığı her değişiklik `tbl_audit_logs` tablosuna bir satır olarak yazılır: kim, ne zaman, neyi neyle değiştirdi. Kararın gerekçesi ve sütunlar [ADR 0008](../../docs/adr/0008-admin-denetim-kaydi.md)'de. Tablo her servisin kendi veritabanında durur.

```python
async with session.begin():
    ...  # değişikliği yaz
    await write_audit_log(
        session,
        audit_logs,
        actor_user_id=user_id,
        actor_roles=roles,
        action="model.updated",
        target_type="model",
        target_id=str(model_id),
        before={"display_name": "Eski"},
        after={"display_name": "Yeni"},
    )
```

- `write_audit_log` commit etmez. Kayıt yazılamazsa değişiklik de geri alınır.
- Yalnızca değişen alanlar yazılır. Hiçbir alan değişmediyse satır yazılmaz ve fonksiyon `False` döner.
- `before` ile `after` aynı alanları taşımalı, yoksa hata verir. Yeni kayıtta yalnızca `after`, silmede yalnızca `before` verilir.
- `actor_user_id` yalnızca zamanlanmış bir işte `None` olur. O zaman işlemi sistem yapmış sayılır.
- Hangi alanların yazılacağını çağıran kod seçer. Mesaj içeriği, e-posta, parola ve anahtar hiç yazılmaz.

Tabloyu servisin migration'ında `create_audit_logs_table` açar. Bu fonksiyon satırı değiştirmeyi, silmeyi ve tabloyu boşaltmayı reddeden iki tetikleyiciyi de kurar. Uygulanmış migration'ların parçası olduğu için onu sonradan değiştirmeyeceğim. Yeni bir sütun gerekirse `audit_logs_table`'ı değiştirip her servise yeni bir migration yazacağım.

Kayıtları `audit_logs_router` okutur. Servis onu `main.py` dosyasında kendi adresiyle açar, ör. `/v1/admin/model/audit-logs`. Sözleşmedeki adı farklıysa `operation_id` ile verir. Uç yalnızca admin'e açık, en yeni kayıttan başlıyor ve sayfa sayfa dönüyor. Bütün servislerde aynı olduğu için katmanlara bölmeden burada, tek yerde duruyor.

## Outbox relay

Relay, giden kutusunu düzenli aralıklarla boşaltan postacıdır. `relay_once` tek bir tur yapar:

1. En uzun süredir bekleyen olayın türünü bulur. O türden gönderilmemiş ve sırası gelmiş (`next_attempt_at` geçmiş) en fazla 100 satırı seçer ve kilitler (`FOR UPDATE SKIP LOCKED`). Başka bir relay'in kilitlediği satırları atlar, bu yüzden iki relay aynı olayı birlikte göndermez.
2. Her satırdan olay zarfını kurar ve olayı `codit.events` exchange'ine gönderir. Routing key olayın adıdır. Mesaj kalıcıdır, `message_id` alanında `event_id`'yi, `user_id` alanında bağlandığı RabbitMQ kullanıcısının adını taşır.
3. RabbitMQ'nun onayını (publisher confirm) bekler. Onay "mesajı aldım ve diske yazdım" demektir. En fazla 10 saniye beklenir.
4. Yalnızca onaylanan satırlara `published_at` yazar ve commit eder.

Teslim **en az bir kez**dir. Relay gönderdikten sonra ama commit'ten önce çökerse olay ikinci kez gider. Dinleyen servis tekrar gelen olayı `event_id` ile tanır ve yok sayar.

- Bir olayı dinleyen kuyruk yoksa RabbitMQ onu normalde sessizce siler. Relay olayı `mandatory` bayrağıyla gönderir. RabbitMQ böyle bir olayı geri çevirir, olay kutuda kalır ve log'a `outbox.publish_failed` yazılır. Düzen dosyasındaki bağlantı düzeltilince olay kendiliğinden gider.
- Gidemeyen bir olay diğerlerini durdurmaz. Olaylar tek tek onaylanır. Gidemeyen olay 1 saniye bekletilir ve süre her denemede ikiye katlanır, en fazla bir dakika olur. Bekleyen olay turda yer tutmaz. Bekleme olmasaydı gidemeyen 100 olay her turu doldurur, arkalarındaki olaylara sıra gelmezdi.
- Her turda tek bir olay türü gider. RabbitMQ, servisin yetkisi olmayan bir türü reddederken bağlantının kanalını da kapatır ve o sırada yolda olan bütün olaylar düşer. Türler birlikte giderken bunu denedim: reddedilen tek olay, yanındaki 20 olayı da durdurdu, çünkü hepsi aynı süre bekleyip yine aynı turda deneniyordu. Artık yalnızca reddedilen tür bekliyor. Kapanan kanal yeniden açılana kadar diğer olaylar birkaç saniye gecikebilir.
- Relay hiçbir olaydan vazgeçmez, belli bir denemeden sonra olayı "başarısız" saymaz. RabbitMQ uzun süre kapalı kalırsa sağlam olaylar da gidemez ve vazgeçmek onları kaybettirirdi. RabbitMQ geri gelince bekleyen olaylar en geç bir dakika içinde yeniden denenir. Kaç kez denendiği `attempts` sütununda ve `outbox.publish_failed` satırında görünür.
- Her gönderim bir "publish" adımı (span) açar. Adımın atası olayı yazan isteğin izidir. Mesajın `traceparent` başlığı bu adımı gösterir, dinleyen servis izi oradan sürdürür.
- `relay_once`'a verilen exchange'in kanalı `on_return_raises=True` ile açılmış olmalı. Yoksa RabbitMQ'nun geri çevirdiği olay hata sayılmaz ve gönderilmiş gibi işaretlenir.

`run_relay` turları `stop` işaretlenene kadar tekrarlar. Servisin worker süreci onu çalıştırır.

- Turda hiç olay gitmediyse sonraki tura kadar yarım saniye bekler. En az bir olay gittiyse beklemeden devam eder, çünkü kutuda başka türden olay olabilir.
- Kanalı `on_return_raises=True` ile kendisi açar. Exchange yoksa açılışta hata verir.
- Veritabanı ya da RabbitMQ geçici olarak erişilemezse hatayı log'a yazar ve sonraki turda yeniden dener. RabbitMQ bağlantısı koparsa aio-pika kendisi yeniden bağlanır.
- Bir tur 30 saniyeyi aşarsa relay takılmış sayılır, `RelayStuckError` fırlatılır ve süreç kapanır. Docker Compose sağlıksız bir konteyneri yeniden başlatmaz, ama kapanan bir süreci `restart: unless-stopped` ile yeniden başlatır.

RabbitMQ kapalıyken relay çalışmaya devam eder ama hiçbir şey gönderemez, yalnızca hata yazar. Bu durumu ancak "kutuda bekleyen olay sayısı" gibi bir ölçüm gösterebilir. Bu ölçümü ve alarmını Faz 6'da diğer alarmlarla birlikte ekleyeceğim (#50).

## Olay tüketicisi

Tüketici, kuyruktan gelen olayı servisin işleyicisine verir ve her olayın yalnızca bir kez işlenmesini sağlar. Servis `tbl_processed_events` tablosunu kendi `tables.py` dosyasında açar:

```python
processed_events = processed_events_table(metadata)
```

İşleyici olayı ve bir session alır. Commit etmez. İşleyiciler olay türü ve sürümüyle eşleşir:

```python
async def on_user_deleted(session: AsyncSession, event: Event) -> None: ...  # iş verisini yaz


handlers = {("user.deleted", 1): on_user_deleted}
outcome = await process_event(engine, processed_events, body, headers, handlers)
```

`process_event` RabbitMQ'yu bilmez. Olayı işler ve RabbitMQ'ya verilecek cevabı döner. Bir transaction içinde şunları yapar:

1. Olayın kimliğini `tbl_processed_events` tablosuna yazar. Kimlik aynı olay türüyle zaten varsa olay daha önce işlenmiştir. Bu durumda işleyiciyi çağırmadan `ACK` döner. Kimlik başka bir türle kayıtlıysa `DEAD_LETTER` döner.
2. İşleyiciyi aynı session ile çağırır. İş verisi ve "işlendi" kaydı birlikte kaydedilir ya da birlikte geri alınır.
3. Commit eder ve `ACK` döner.

Aynı olay iki tüketiciye aynı anda düşebilir. Kimlik işleyiciden önce yazıldığı için ikinci tüketicinin kaydı birincinin transaction'ını bekler. Birinci commit ederse ikinci olayı atlar. Birinci geri alınırsa ikinci olayı işler.

Cevaplar ve ne zaman döndükleri:

- `ACK`: Olay işlendi ya da daha önce işlenmişti. Servis olayın bu sürümünü desteklemiyorsa da `ACK` döner. Yayınlayan iki sürümü birlikte gönderirken öbür kopya işlenir.
- `RETRY`: İşleyici hata verdi ya da 30 saniyeyi aştı. Transaction geri alınır, olay `basic.reject` ile geri konur ve bir deneme hakkı gider. RabbitMQ olayı tekrar vermeden önce bekletir, bekleme 15 saniyeden başlar ve her denemede 15 saniye uzar. Beşinci denemeden sonra olay ölü mektup kuyruğuna gider.
- `RELEASE`: Olay işlenmeden bırakıldı, çünkü servis kapanıyor. Olay `basic.nack` ile geri konur ve deneme hakkı yemez.
- `DEAD_LETTER`: Olay hiç işlenemez. Gövdesi JSON değildir, zarfı sözleşmeye uymuyordur, servisin bu olay türü için işleyicisi yoktur ya da kimliği daha önce başka türde bir olayda kullanılmıştır. İşleyici de `PermanentEventError` fırlatarak bunu bildirebilir. Olay beklemeden ölü mektup kuyruğuna gider.

Veritabanına ulaşılamıyorsa ya da bağlantı havuzu doluysa sorun olayda değildir. `process_event` bu durumda cevap dönmez. 1 saniyeden başlayıp her seferinde iki katına çıkan aralıklarla yeniden dener, aralık en fazla 30 saniye olur. Böylece kısa bir kesinti olayların deneme hakkını bitirmez. `stop` işaretlenirse `RELEASE` döner. Sorgu iptali gibi sorgudan gelen veritabanı hataları bu kapsama girmez, onlar işleyici hatası sayılır.

Her olay bir "process" adımı (span) açar. Adımın atası mesajın `traceparent` başlığındaki gönderim adımıdır. Başlık yoksa ya da okunamıyorsa olay izsiz işlenir, diğer başlıklara hiç bakılmaz. İşleyici outbox'a yeni bir olay yazarsa o olay da aynı izde kalır. Log'a olayın içeriği yazılmaz, yalnızca kimliği, türü ve sürümü yazılır.

`run_consumer` kuyruğu `stop` işaretlenene kadar dinler ve her olayın cevabını RabbitMQ'ya iletir. Servisin worker süreci onu çalıştırır.

- Aynı anda en fazla 10 olay işlenir (prefetch). Her olay veritabanı havuzundan bir bağlantı tutar. Havuz 15 bağlantı verdiği için prefetch ondan küçük kalmalı.
- Olaylar aynı anda işlendiği için sıraları garanti değildir. Aynı kaydı değiştiren iki olay birlikte gelebilir. İşleyici bunu hesaba katar.
- Olayı işlemeden önce onu kimin gönderdiğine bakar. Mesajın `user_id` alanı, olay türünü yayınlayan servisin adı değilse olay işlenmez, ölü mektup kuyruğuna gider ve log'a `consumer.wrong_sender` yazılır. Hangi türü kimin yayınladığı `EVENT_PRODUCERS` listesinde. Bir test listeyi olay şemalarıyla karşılaştırıyor. Nedeni `contracts/events/README.md` içindeki "Kullanıcılar" bölümünde. `process_event` bu denetimi yapmaz, onu doğrudan çağıran testler gönderen adı vermek zorunda kalmaz.
- Öngörmediğim bir hata çıkarsa olay `RETRY` cevabı alır ve log'a `consumer.unexpected_error` yazılır. Cevapsız kalsaydı 10 olaylık sınırda yer tutardı, böyle birkaç olay servisi durdururdu.
- Cevap RabbitMQ'ya gidemezse (kanal kapandı) yalnızca log'a yazılır. RabbitMQ olayı tekrar verir, olay işlendiyse `tbl_processed_events` onu yakalar.
- `stop` işaretlenince yeni olay alınmaz. İşlenmekte olan olaylar en fazla 8 saniye beklenir, çünkü Docker SIGTERM'den sonra 10 saniye bekliyor. Bitmeyen olaylar kesilir ve deneme hakkı yemeden kuyruğa bırakılır.

RabbitMQ 4.3'ten beri `basic.nack` deneme sayısını artırmıyor, yalnızca `basic.reject` artırıyor. İlk yazdığım hâlde işleyici hatasında `nack` kullanıyordum. DLQ testi olayın 5 kez değil, durmadan geri geldiğini gösterdi. Hatalı olay hiç ölü mektup kuyruğuna düşmeyecekti. Testler kendi geçici kuyruklarını açıyor. Deneme sınırını ve bekleme ayarlarını `infra/rabbitmq/definitions.json`'dan okuyorlar, yalnızca beklemeleri 100 kat kısaltıyorlar. Dosyadaki bütün kuyrukların aynı kuralı taşıdığını `tests/infra/test_rabbitmq_definitions.py` deniyor.

## Temizlik görevi

Servisin worker'ı `run_cleanup`'ı diğer işleriyle birlikte çalıştırır ve ona adımlarını verir:

```python
await run_cleanup({"tbl_outbox": sent_events(engine, outbox)}, stop)
```

- Görev saatte bir çalışır, ilki worker açılınca başlar.
- Her adım bir grup satır siler ve kaç satır sildiğini döner. Görev adımı, silinecek satır kalmayana kadar yeniden çağırır.
- Her grup kendi transaction'ında silinir, tablo uzun süre kilitli kalmaz. 30 saniyede bitmeyen grup kesilir.
- Bir adımın hatası diğerlerini durdurmaz. Hata log'a `cleanup.failed` olarak yazılır, bir saat sonra yeniden denenir.

Hazır üç adım var. `sent_events` gönderilmiş olayları 7 gün, `processed_events` işlenmiş olay kayıtlarını 90 gün sonra siler. `delete_old_rows` başka bir tablonun eski satırları için. Servis kendi adımını da yazabilir.

## HTTP istemcisi

Bir servis başka bir servisi `ServiceClient` ile çağırır. Hedef servis başına bir istemci açılır ve servis kapanırken kapatılır. Servisin `adapters/` katmanı istemciyi sarar, `application` katmanı onu `ports/` arayüzü üzerinden görür.

```python
async with ServiceClient("billing", settings.billing_url) as billing:
    response = await billing.post("/internal/reservations", json=body)
```

- Her denemede bağlanma için 2 saniye, okuma için 5 saniye sınır var. Çağıran ikisini de değiştirebilir.
- Yalnızca geçici hatalar tekrar denenir: ağ hatası, zaman aşımı, `502`, `503` ve `504`. En fazla 2 tekrar yapılır. Tekrardan önce rastgele bir süre beklenir ve bu süre her tekrarda büyür. Böylece çöken bir servise bütün istemciler aynı anda yüklenmez. Servisler arası istekler doğal anahtar taşıdığı için tekrar güvenlidir (`contracts/openapi/README.md`, 3. bölüm).
- `4xx` cevaplar kesindir ve tekrar denenmez. `account`'un `429 trial_exhausted` cevabı buna bir örnek. `500` de tekrar denenmez, çünkü kod hatası tekrar edince düzelmez. Bu cevaplar çağırana olduğu gibi döner.
- Tekrar denenmemesi gereken uçlar `retry=False` ile çağrılır. `model`'in `/internal/completions` ucu buna bir örnek, çünkü ikinci deneme ikinci bir model çağrısı olur.
- Servis cevap veremezse `ServiceUnavailableError` fırlatılır. API katmanı bunu `503 service_unavailable` olarak döner.
- Her istemcinin bir devre kesicisi var. Üst üste 5 çağrı başarısız olursa devre açılır. 30 saniye boyunca o servise istek gitmez ve çağıran zaman aşımını beklemeden hemen `ServiceUnavailableError` alır. Süre dolunca tek bir deneme isteği gider, bu sırada diğer istekler yine gönderilmez. Deneme başarılıysa devre kapanır, değilse 30 saniye daha açık kalır. Devre açılınca log'a `http_client.circuit_opened`, kapanınca `http_client.circuit_closed` yazılır.
- Tekrarları olan bir çağrı devre için tek bir sonuç sayılır. Yoksa tek bir kötü çağrı (üç deneme) devreyi neredeyse açardı. `4xx` ve `500` başarısızlık sayılmaz, çünkü servis ayakta ve cevap veriyor. Akan cevabın açılamaması da başarısızlık sayılır.
- Deneme isteğini gönderen görev iptal edilirse sıradaki çağrı yeni deneme olur. Yoksa devre hep yarı açık kalırdı.
- Devrenin durumu süreç içinde tutulur. Bir servisin birden çok kopyası varsa her kopyanın kendi devresi olur. Kopyalar aynı servisin çöktüğünü ayrı ayrı fark eder, bu bir sorun değil.
- `/internal/` uçlarını çağıran istemci servis token'ını taşır (`contracts/openapi/README.md`, 5. bölüm). Token'ı `ServiceTokenProvider` Keycloak'tan client credentials ile alır ve `auth=` ile istemciye verilir:

  ```python
  keycloak = ServiceClient("keycloak", settings.keycloak_url)
  token = ServiceTokenProvider(
      keycloak, client_id="chat", client_secret=settings.keycloak_client_secret
  )
  billing = ServiceClient("billing", settings.billing_url, auth=token)
  ```

  - Token süresi dolmadan 30 saniye öncesine kadar saklanır. Aynı anda gelen istekler için Keycloak'a tek istek gider.
  - Keycloak'a da `ServiceClient` ile gidilir. Token isteği de zaman aşımı, tekrar deneme ve devre kesici kurallarına uyar. Keycloak cevap veremezse `ServiceUnavailableError` çıkar, hatanın `service` alanında `keycloak` yazar.
  - Token, hedef servisin devre kesicisinin dışında alınır. Keycloak çökerse `billing`'in devresi açılmaz, çünkü sorun `billing`'de değil.
  - Çağrı `401` alırsa token atılır, yenisi alınır ve istek bir kez daha gönderilir. Bu durum, örneğin Keycloak yeniden kurulup eski token geçersiz kaldığında olur. `401`'de karşı servis işi hiç başlatmamıştır. Bu yüzden bu tekrar akan cevapta ve `retry=False` ile çağrılan uçlarda da yapılır. Yeni token da reddedilirse `401` çağırana döner. LiteLLM'in anahtarı gibi yenilenemeyen bir anahtar reddedilirse istek tekrarlanmaz, `401` hemen çağırana döner.
  - Keycloak sırrı reddederse `ServiceTokenError` fırlatılır. Bu bir ayar hatasıdır. Hata mesajına sır ve cevap gövdesi yazılmaz.
- Akan cevap `stream()` ile açılır ve hiç tekrar denenmez. İki parça arasında en fazla 30 saniye beklenir, çünkü `model` 15 saniyede bir ping gönderir. Akış başladıktan sonraki ağ hatası olduğu gibi çıkar, çağıran onu yakalar.
- Her deneme kendi CLIENT adımını (span) açar ve `traceparent` başlığıyla izi sürdürür. Çağrılan servisin adımı bu denemenin altında görünür. Tekrar denemelerde adımın `http.request.resend_count` alanı kaçıncı tekrar olduğunu söyler.
- Başarısız her deneme log'a `http_client.attempt_failed` olarak yazılır: hedef servis, yöntem, yol, deneme numarası ve hata türü. İstek ve cevap gövdesi yazılmaz.

Testlerin çoğu ağı `httpx2.MockTransport` ile taklit ediyor. Devre kesici testleri saati dışarıdan veriyor (`clock`), bu yüzden 30 saniye beklemiyorlar. Zaman aşımı testi ise bağlantıyı kabul edip hiç cevap vermeyen gerçek bir TCP sunucusuna gidiyor.

## Hız sınırı

`RedisRateLimiter.hit(anahtar)` isteği sayar. İzin varsa 0, sınır dolduysa kaç saniye bekleneceğini döner. Sınırın kaç istek olduğunu ve neyin sayılacağını servis seçer.

- Sayaç Redis'te durur, bu yüzden servisin bütün kopyaları aynı sayıyı görür.
- İlk istek sayacı açar. Süre dolunca Redis sayacı siler ve sayım baştan başlar. Geri çevrilen istekler süreyi uzatmaz.
- Süre sabit olduğu için bir kullanıcı eski sayacın sonunda ve yenisinin başında art arda istek gönderebilir. O kısa anda sınırın iki katına kadar çıkabilir. Amacım aşırı kullanımı durdurmak olduğu için bunu kabul ettim.
- Redis'e ulaşılamazsa `ServiceUnavailableError` verir. Servis bunu yakalamazsa kullanıcı `503` alır.
- Anahtarda kullanıcının kimliği olabilir, o yüzden log'a yazılmaz.

## Veritabanı testleri

Veritabanına bağlanan testler Docker'daki PostgreSQL'i kullanır (`docker compose up -d`). Kökteki `conftest.py` dosyasındaki `empty_database_url` fixture'ı her test için ayrı, boş bir veritabanı açar ve test bitince siler. Bunun için `.env`'deki `POSTGRES_PASSWORD` ile yönetici kullanıcısına bağlanır. Yerelde PostgreSQL kapalıysa bu testler atlanır ve pytest'in özetinde nedeni yazar. CI'da atlanmazlar, hata verirler. CI'da PostgreSQL ayrı bir konteynerde açılır.

## Log kuralı

Log'a mesaj içeriği ve kişisel veri yazılmaz. Yalnızca kimlikler ve sayılar yazılır. İlk argüman sabit bir olay adıdır, değişken bilgileri `extra` ile alan olarak veririm:

```python
logger = logging.getLogger(__name__)
logger.info("message.received", extra={"conversation_id": conversation_id, "seq": 3})
```

Olay adının içine değişken koymuyorum (`f"{email} giriş yaptı"` gibi), çünkü olay adı gizlenmez. `content`, `email`, `ip`, `password`, `token` gibi adları taşıyan alanların değeri yazılmadan önce `[gizlendi]` olur. Gizlemeyi `RedactSensitiveFields` filtresi yapar. Filtre her handler'a takılı, bu yüzden hem terminale hem Loki'ye giden satır gizlenir. Bu liste yanlışlıkla yazılanı yakalamak içindir, kuralın yerine geçmez. Tam liste `log.py` içindeki `SENSITIVE_KEYS`'te.

uvicorn'un erişim satırı istemcinin IP adresini taşıdığı için kapalı. Traefik'in istek kaydı da aynı nedenle kapalı. Hangi isteğin ne kadar sürdüğü izlerden (trace) görülecek.

## İzleme verisi kuralı

Log kuralı izlere (trace) ve ölçümlere (metric) de geçerlidir. Bir ize ya da ölçüme eklenen alanlarda mesaj içeriği, sohbet başlığı, e-posta, IP adresi, parola, token ya da anahtar olmaz. Yalnızca kimlikler, sayılar ve durumlar olur. Ölçümün etiketlerine kullanıcı ya da çalışma alanı kimliği de konmaz, çünkü her farklı değer ayrı bir sayaç açar ve ölçüm deposunu şişirir. Otomatik açılan adımlara baktım. Servisin izinde istemci adresi olarak Traefik konteynerinin iç adresi yazılıyor. Traefik'in izinde ise istemcinin adresi (`client.address`) ve tarayıcı bilgisi (`user_agent.original`) var. Geliştirmede bu adres Docker'ın kendi ağ adresi, kişisel veri değil. Staging'de gerçek IP olacağı için bu alanları toplayıcıda (collector) sileceğim (`infra/README.md`, İzleme).

Bir servis bu paketi kendi `pyproject.toml` dosyasında şöyle alır:

```toml
[project]
dependencies = ["codit-platform"]

[tool.uv.sources]
codit-platform = { workspace = true }
```
