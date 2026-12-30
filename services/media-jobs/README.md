# media-jobs servisi

Durum: veritabanı tasarımı [SCHEMA.md](SCHEMA.md) dosyasında, HTTP sözleşmesi `contracts/openapi/media-jobs.yaml` dosyasında. Servis görseli LiteLLM'den istiyor (#354), yerelde LiteLLM'in sahte görsel modelleri cevap veriyor: iş açılıyor, krediden yer ayrılıyor, görsel üretilip şifreli olarak depoya yazılıyor ve kullanıcı onu kendi sitemizden indirebiliyor. Gerçek OpenAI modeliyle 21 Aralık'ta bir görsel ürettim (#354). İş bitince kredi düşüyor, kullanım kaydı yazılıyor ve görsel sohbetteki cevaba bağlanıyor (#355). Hesap ve sohbet silinince görseller de siliniyor (#356). Yaklaşık kredi ucu (`estimateMedia`) hazır (#633). Arayüz #357'nin sonraki adımlarında gelecek.

## Sorumluluk
Görsel ve video işleri, sağlayıcı adaptörleri, durum takibi, dosyaların kaydı ve şifrelenmesi (S3 uyumlu depo, ADR 0015, ADR 0016).

## Sahip olduğu veri
işler, dosya kayıtları (dosyaların kendisi depoda, şifreli). İstek metni burada saklanmaz. Ayrıntılar: [SCHEMA.md](SCHEMA.md)

## Yayınladığı olaylar
media.completed, media.failed

## Dinlediği olaylar
user.deleted. Silinen alanın dosyaları olay gelince okunamaz olur, iş kayıtları ve depodaki nesneler 10 dakika içinde silinir. conversation.purged. chat bir sohbeti kalıcı silince o sohbetin görselleri de aynı şekilde silinir. conversation.files_attached. Kullanıcı yüklediği görseli bir mesajla gönderince görsele sohbetinin kimliği yazılır.

## Uçlar

| Uç | Kim çağırır | Ne yapar |
| --- | --- | --- |
| `POST /internal/jobs` | `chat` | Krediden yer ayırır, işi açar. Kredi yetmezse 402, sınır dolduysa 429. |
| `POST /internal/jobs/start` | `chat` | İstek metnini alır, görseli üretmeye başlar (202). |
| `POST /internal/jobs/cancel` | `chat` | Başlamamış işi kapatır, ayrılan yeri geri verir. |
| `GET /internal/jobs/by-message/{message_id}` | `chat` | İşin son halini döner. |
| `GET /internal/conversations` | `chat` | Son işi verilen tarihten eski görselli sohbetleri döner. chat günde bir kendi sohbetleriyle karşılaştırır. |
| `POST /internal/files/check` | `chat` | Yüklenen görsellerden mesaja eklenebilenleri döner. |
| `GET /internal/workspaces/{ws}/files/{id}/content` | `chat` | Görselin baytlarını döner, `chat` onları modele gönderir. |
| `POST /v1/workspaces/{ws}/files` | tarayıcı (gateway'den) | Mesaja eklenecek görseli yükler. |
| `GET /v1/workspaces/{ws}/files/{id}/content` | tarayıcı (gateway'den) | Görseli şifresi çözülmüş olarak döner. `width` ve `height` verilirse üretilen görseli o boyutta döner (ADR 0022). Başka çalışma alanına 404. |
| `GET /v1/workspaces/{ws}/media/estimate` | tarayıcı (gateway'den) | Seçilen oran ve kalitenin yaklaşık kredisini ve açılabilecek en büyük rezervi döner. Başka çalışma alanına 404. |

İç uçlar Traefik'ten dışarı açılmaz, yalnızca `chat`'in servis token'ını kabul eder. Dosya ucunun cevabında kayıtlı tür, `nosniff`, CSP `sandbox` ve `Cache-Control: private` vardır.

Yaklaşık krediyi bulmak için tutarı `model`'e sordum, krediye çevirmeyi `billing`'e bıraktım (`/internal/quotes`), çünkü kredinin oranını yalnızca billing biliyor. Arayüz dört seçeneği bir kerede sorduğu için cevabı bir dakika bellekte tutuyorum. Fiyat değişirse arayüz en çok bir dakika eski tutarı gösterir. İş açılırken fiyat yeniden okunur.

Görseli isteği alan API süreci üretir, çünkü metin yalnızca o görevin belleğinde durur. `media-jobs-worker` görsel üretmez. Olayları gönderir, hesap ve sohbet silme olaylarını dinler, yarıda kalan işleri süpürür, silinen dosyaları ve eski kayıtları siler.

## Görsel yükleme

Kullanıcı mesajına eklediği görseli önce buraya yükler (ADR 0021). JPEG, PNG ve WebP kabul edilir. Dosya en fazla 5 MB, kenarı en fazla 4096 piksel olabilir. Türü dosyanın baytlarından anlarım, isteğin başlığına güvenmem. Konum, cihaz ve tarih gibi gizli bilgileri siler, görseli şifreleyip saklarım.

Yüklemek için zorunlu onaylar gerekir. Bir çalışma alanının saatte yükleyebileceği görsel sınırlıdır. Sınırı yönetici belirler, başlangıçta 60'tır. Mesajla gönderilen görsele sohbetinin kimliği yazılır ve görsel o sohbetle birlikte silinir. Gönderilmeyen görsel 24 saat sonra silinir. `chat` 12 saatten eski görseli mesaja eklemez, çünkü bağlama olayı gecikirse görsel silinebilir.

## Yüklenen görselin denetimi

Görseli `model` servisinin denetim ucuna sorarım (`POST /internal/moderation-checks`, `image_input` kanalı). Denetim saatlik sınırdan sonra, şifrelemeden önce çalışır. Sınırdan sonra olmasının sebebi şu: sınırı aşan biri yoksa sınırsız denetim çağrısı yaptırırdı. Şifrelemeden önce olmasının sebebi de engellenen görselin depoya hiç yazılmaması.

Denetime temizlenmiş görselin baytları gider, kullanıcının yüklediği ham dosya değil. Temizlik piksellere dokunmuyor, yalnızca EXIF'i ve dosyaya eklenmiş fazla baytları atıyor, yani sağlayıcı da aynı görseli görüyor.

Denetimden geçmeyen görsel 422 `content_blocked` alır, hangi konuya takıldığını dönmem. Tek istisna kendine zarar verme konusudur: orada `content_blocked_self_harm` dönerim ve site mesaj yolundaki gibi ALO 183'ün numarasını gösterir.

Reddedilen görsel saatlik sınırdan düşmez, çünkü sınır kaydedilen dosyaları sayıyor ve reddedilen dosya hiç kaydedilmiyor.

Denetim yükleme anında yapılır, mesaj gönderilirken tekrarlanmaz. Yönetici arada ayarı sıkılaştırırsa önceden yüklenmiş görsel eski ayarla geçmiş olur. Mesaja eklenmeyen dosya en geç 12 saat içinde kullanılamaz hale geldiği için bu pencere kısa, bunu bilerek kabul ediyorum.

Denetim cevap vermezse görsel reddedilir ve 503 `moderation_unavailable` döner. `chat` aynı durumda mesajın metnini geçiriyor. Bu farkı bilerek bıraktım: denetimin kendi arızası yüzünden kimsenin sohbetini durdurmak istemiyorum, ama görsel isteği çok daha seyrek geliyor ve duran bir yükleme duran bir sohbetten daha az zarar veriyor.

Denetim için ayrı bir `ServiceClient` açarım. `model`'i zaten görsel fiyatı için çağırıyorum, ama ikisi aynı istemciyi paylaşsaydı denetimin hataları fiyat okumasının devre kesicisini de açardı. Denetimin okuma süresi 8 saniye, `model`'in kendi çağrısını kestiği 3 saniyeden belirgin uzun: yoksa `model` kesintiyi bildirmeden önce ben bağlantıyı kapatır ve her yavaş çağrı kesinti sayılırdı.

Kararın gövdesinde yalnızca `is_allowed` ve `topic` alanlarına bakarım. `checked_topics`'in boş gelmesi burada kesinti demek değil: yönetici görsel kanalındaki konuları kapatırsa `model` hiç çağrı yapmadan "serbest" diyor ve listeyi boş döndürüyor. Kesintiyi `topic`'in boş olması söylüyor, çünkü gerçekten engellenen istekte eşiği aşan konu yazılı geliyor.

Görselde çocukların istismarı ve nefret söylemi hiç denetlenmiyor. Sağlayıcı o kategorileri yalnızca metne uyguluyor (`services/model/README.md`). Bu geçici bir kesinti değil, yayından önce ya hash eşlemesiyle çalışan bir tarama bağlanacak ya da görsel yükleme sınırlanacak.

## Ayarlar

Hepsi `compose.yaml`'da. Değiştirmek istediklerim `.env`'de:

| Ayar | Varsayılan | Anlamı |
| --- | --- | --- |
| `LITELLM_URL` | yok | Görsellerin istendiği LiteLLM. Compose'da `http://litellm:4000`. |
| `LITELLM_MEDIA_JOBS_KEY` | yok | LiteLLM'in anahtarı, yalnızca görsel ucuna ulaşabilir (ADR 0010). `.env`'den gelir. |
| `REQUIRED_CONSENTS` | yok | Görsel yüklemek için gereken onaylar. `account` ve `chat` ile aynı liste, `compose.yaml`'dan gelir. |
| `MEDIA_JOBS_MAX_RUNNING` | 10 | Bir süreçte aynı anda üretilen görsel. Fazlası 503 alır. |
| `MEDIA_JOBS_MAX_OPEN_JOBS` | 50 | Bütün kopyalarda açık iş. Fazlası 503 alır. |
| `MEDIA_JOBS_MAX_DOWNLOADS` | 12 | Bir süreçte aynı anda indirilen dosya. |

## Görsel sağlayıcı

Servis görseli LiteLLM'in `/v1/images/generations` ucundan ister (`adapters/litellm_images.py`). Hangi modelin kullanılacağını model servisindeki görsel kuralı seçer. Görsel denemek için LiteLLM de açık olmalı (`--profile llm`). Kapalıysa iş `failed` (`provider_error`) olur, ücret yazılmaz.

Yerelde görseli LiteLLM'in sahte modelleri üretir. `fake-image` açık gelir ve kuralda odur. Hataları denemek için diğerlerinden birini panelde açıp görsel kuralına seçerim:

| Model | İşin sonucu |
| --- | --- |
| `fake-image` | `completed`. Tek renkli bir PNG ve token sayıları gelir. |
| `fake-image-no-usage` | `completed`. Token sayısı gelmez, tutar tahminle hesaplanır. |
| `fake-image-reject` | `failed` (`rejected`). |
| `fake-image-slow` | `completed`, 40 saniye sonra. |
| `fake-image-error`, `fake-image-busy` | `failed` (`provider_error`). |
| `fake-image-cut` | `failed` (`provider_error`). LiteLLM kesilen bağlantıyı da `500` ile bildirir, sağlayıcının hatasından ayırt edilemez (ADR 0010). |
| `fake-image-hang` | `failed` (`timeout`), 180 saniye sonra. |

LiteLLM'in hangi cevabının hangi sonuca gittiği `contracts/events/README.md`'deki "Hata kodları" tablosunda. Her çağrı log'a tek satır yazar: `media.provider_answered` (`status`, `error_type`, `duration_ms`, `sent`, `outcome`). 401, 402, 403 ve 404 ERROR'dur: anahtar ya da model adı yanlış, her iş düşer.

İşin hangi sağlayıcı anahtarıyla gideceğini `model` seçer (#910). İş açılırken `model`'e sohbetin kimliğini yollarım, dönen model adı anahtarı da belirler. LiteLLM 401, 402, 403 ya da 404 dönerse iş `provider_error` ile kapanır ve anahtarı `model`'e bildiririm. O görsel tekrar edilmez, sonraki görsel sıradaki anahtarla gider. Bildirim ulaşmazsa log'a `model.key_failure_not_reported` yazarım, işin sonucu değişmez. Tutar olaydaki `key_costs` alanında o anahtara yazılır.

Görselde tekrar yok: ne bu servis ne LiteLLM tekrar dener, yoksa bir görselin parası iki kez ödenebilirdi. OpenAI'ın dakikalık görsel sınırı dolarsa `429` gelir, iş `provider_error` olur. `MEDIA_JOBS_MAX_RUNNING`'i bu sınıra göre seçerim. LiteLLM askıda kalırsa devre açılmaz (yalnızca ağ hatası açar), her iş 180 saniyede `timeout` olur.

## Kapanış

Kapanışta yeni görsel alınmaz. Sağlayıcıyı bekleyen görsellere 15 saniye tanınır, kayıtlar 50 saniye beklenir (`SCHEMA.md`, "Kapanış"). Docker'ın bekleme süresi 90 saniye. Canlıdaki orkestratörün bekleme süresi de en az 90 saniye olmalı, yoksa süren görseller yarıda öldürülür ve süpürme onları 6 dakika sonra kapatır.

## Uçtan uca deneme

Bütün profiller açıkken repo kökünden:

```
uv run python scripts/media_jobs_check.py
```

Betik test kullanıcısıyla chat'in görsel ucundan bir sohbet açar. chat işi açıp başlatır, betik de mesajı arayüz gibi okuyarak görselin bitmesini bekler. Sonra görseli indirir, başka çalışma alanından aynı dosyanın 404 aldığına, kredinin düştüğüne ve usage kaydının yazıldığına bakar. En sonda sohbeti siler, kalıcı silmeyi beklememek için silinme zamanını şimdiye çeker ve `chat-worker`'ı yeniden başlatır. Temizlik açılışta çalışır, `conversation.purged` olayıyla görsel silinir ve dosya ucu 404 döner. Para harcanmaz. Kredi yetmezse 402 alır ve ne yapılacağını yazar.

İki durum elle denenir:

- **Çökme.** Görsel kuralına `fake-image-hang`'i seçip betiği çalıştırırım. Betik 60 saniye bekleyip "mesaj pending kaldı" der. O sırada `docker compose kill media-jobs` ile süreci öldürürüm. İş başladıktan 6 dakika sonra `media-jobs-worker` onu `failed` (`interrupted`) yapar ve depoya yazılmış olabilecek nesneyi siler.
- **Süre.** Kuralda `fake-image-hang` varken betiği çalıştırıp bırakırım. İş yaklaşık 3 dakika sonra `failed` (`timeout`) olur.

Denemeden sonra görsel kuralını yine `fake-image`'a çeviririm.

İşin durumunu `media_jobs` veritabanından okurum:

```sql
SELECT status, error_code, started_at, finished_at FROM tbl_media_jobs ORDER BY created_at DESC LIMIT 5;
```

Ölçümler ve panodaki kartlar `infra/README.md`'de, "Görsel işleri" bölümünde.

## Bellek

Bir API süreci en kötü durumda yaklaşık 1,4 GiB bellek tutar. Şifre çözülürken şifreli ve açık bayt birlikte durur, yani 12 indirmenin her biri en çok 40 MiB tutar. 10 görsel işinin her biri de LiteLLM'in cevabı okunurken en çok 74 MiB tutar: base64 gövde (27 MiB), onun metin hali (27 MiB) ve çözülmüş görsel (20 MiB). Adapter görseli verince ilk ikisi bırakılır, kayıtta ham ve şifreli bayt için 40 MiB kalır. Aynı anda iki görsel boyutlandırılabilir, 4096x4096'da ikisi birlikte 172 MiB tuttu. Gerçek görseller 1-3 MiB olduğu için bugün birkaç on MiB kullanır. Kopyaların belleğini staging'de bu sayıya göre ayarlayacağım.

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.
