# 0011 — Akan cevap: cevabı istekten bağımsız bir görev üretir

Durum: Kabul edildi · Tarih: 2026-12-12

## Bağlam
Kullanıcının bağlantısı koparsa cevap arkada üretilmeye devam eder ve bitince kaydedilir (karar 2026-12-09). Bunun nasıl yapılacağı hiçbir belgede yazmıyordu.

FastAPI'de akan cevabı normalde isteğin kendisi üretir. Tarayıcı kapanınca istek biter, cevap da yarıda kalır. Kapanışta da bir sorun var. uvicorn'un bekleme süresi ayarlanmamışsa açık akışların bitmesini sınırsız bekler, Docker ise 10 saniye sonra süreci öldürür. Bu durumda her deploy akan cevapları yarıda keser ve kullanıcı bunu ancak bekçi görev çalışınca, 7–8 dakika sonra öğrenir.

## Karar

### Cevabı bir arka plan görevi üretir
Mesaj ve `pending` cevap kaydedilir kaydedilmez `chat` aynı süreçte bir `asyncio` görevi başlatır. Bu görevin adı üretici. Üretici `model`'den gelen akışı okur, metni bellekte toplar ve sonucu kaydeder. HTTP isteği yalnızca izleyicidir: üreticinin kuyruğa koyduğu parçaları tarayıcıya iletir.

- Tarayıcı kapanırsa yalnızca izleyici gider, üretici devam eder.
- Kuyruğun bir sınırı vardır. Tarayıcı çok yavaşsa ve kuyruk dolarsa üretici onu beklemez, izleyiciyi bırakır. Akış `done` gelmeden kapanır. Arayüz bunu kopan bağlantı gibi ele alır ve mesajı `GET` ile okur.
- Üretici akış boyunca veritabanı bağlantısı tutmaz. Yalnızca yazarken kısa bir transaction açar.
- Mesaj ilk metin parçası gelince `streaming` olur. Son durum, cevabın metni ve olay tek transaction'da yazılır. Yazma yalnızca mesaj hâlâ `pending` ya da `streaming` ise geçerlidir.
- Son yazmada veritabanına ulaşılamazsa üretici 30 saniye boyunca yeniden dener. Yine olmazsa mesajı bekçi görev kapatır.
- Üreticide beklenmeyen bir hata çıkarsa (kodumuzdaki bir hata) mesaj yine kapatılır: `failed` (`interrupted`) olur, olay yayınlanır ve hata log'a yazılır. Arka plandaki bir görevin hatasını kimse görmez, bu kural olmasaydı kullanıcı bekçi görevi beklerdi.
- Bir süreç aynı anda en fazla 200 cevap üretir (öneri, ayardan değişir). Sınır doluysa yeni istek krediye dokunmadan `503` alır. Üretici istekten bağımsız olduğu için sekmesini kapatan kullanıcı yükü azaltmaz, sınır olmazsa bellek ve sağlayıcı maliyeti kontrolsüz büyür.

### Durdurma
Durdurma isteği başka bir `chat` kopyasına düşebilir. Bu yüzden kopyalar birbirine haber vermez, ortak işaret veritabanındaki `cancel_requested_at` alanıdır. Her süreç saniyede bir, kendi akan cevaplarının hepsini tek bir sorguyla kontrol eder. Durdurmanın geri kalanı `contracts/openapi/chat.yaml` ve `model.yaml`'daki gibidir.

### Kapanış ve deploy
`chat` kapanırken yeni istek almaz ve akan cevapları bekler.

1. uvicorn açık akışları en fazla 30 saniye bekler (`--timeout-graceful-shutdown 30`). Süre dolunca izleyicileri keser, üreticiler devam eder.
2. Bitmemiş üreticiler en fazla 30 saniye daha beklenir.
3. Hâlâ bitmeyen cevabı üretici kendisi kapatır. Mesaj `failed` (`interrupted`) olur ve `message.failed` yayınlanır. Kullanıcı ücret ödemez ve bekçi görevi beklemeden "Yeniden dene"yi görür.
4. Docker süreci öldürmeden önce 70 saniye bekler (`stop_grace_period: 70s`).

Süreler ayardan değişir.

Kapanan kopya yeni istek almadığı için, tek kopya çalışırken bekleme süresi aynı zamanda kesinti süresidir. Geliştirmede bu önemli değil. Canlıda `chat` en az iki kopya çalışacak ve kopyalar sırayla yenilenecek. Bunu staging kurulurken yapacağım. Süreleri bu yüzden kısa tuttum.

Akan cevap yoksa kapanış beklemez. `model` servisi de akan cevapları aynı ayarla bekler, ama önce `chat` kapatılır. İkisi birlikte kapanırsa cevaplar `model` tarafında kesilir. Süreç aniden ölürse (bellek bitti, sunucu kapandı) mesajı yine bekçi görev kapatır.

## Değerlendirdiğim diğer yollar
- **Cevabı isteğin içinde üretmek.** En kısa kod bu, ama tarayıcı kapanınca cevap yarıda kalır.
- **Parçaları Redis Stream'e yazmak.** Sayfayı yenileyen kullanıcı akışı kaldığı yerden izleyebilirdi. İlk sürümde bu özellik yok (`chat.yaml`). Mesaj içeriği Redis'e de yazılacağı için orada da şifreleme gerekirdi (ADR 0009).
- **Cevabı `chat-worker`'da üretmek.** API'nin deploy'u cevapları etkilemezdi. Ama parçaları worker'dan API'ye taşımak için yine Redis gerekirdi.

## Sonuçlar
- Artı: Yeni bir altyapı parçası gelmiyor ve akan metin yalnızca bellekte duruyor.
- Artı: Üretici izleyiciyi tanımıyor. Redis Stream'e geçmek gerekirse yalnızca aradaki kuyruk değişir.
- Eksi: Süreç aniden ölürse o anda akan cevaplar kaybolur. Kullanıcıdan ücret alınmaz, ama sağlayıcıya ödenen tutar bize kalır.
- Eksi: Sayfayı yenileyen kullanıcı cevabı akarken izleyemez, bitince görür.
- Eksi: Cevap akarken yapılan bir deploy bir dakikayı biraz aşabilir. Tek kopyada bu sürede `chat`'e ulaşılamaz.
- Eksi: 60 saniyeden uzun süren bir cevap deploy'a denk gelirse yarıda kalır.

## Güncellenen belgeler ve kalan iş
- `contracts/events/README.md`: `interrupted` kodunu artık kapanan `chat` ve beklenmeyen hata alan üretici de yazabiliyor.
- `services/chat/SCHEMA.md`: "Yarıda kalan cevap" bölümüne kapanış davranışını ekledim.
- `compose.yaml` ve Dockerfile'lardaki süreleri servis servis ekliyorum. `model`'inki #105'te geldi: 30 saniye bekliyor, Docker 40. saniyede öldürüyor. `chat`'inki ilk akan ucuyla gelecek.

## Denediklerim
Kod yazmadan önce küçük bir örneği `chat`'in imajında denedim.

- Tarayıcı bağlantıyı 1. saniyede kesti, üretici cevabı 4. saniyede tamamladı.
- Bugünkü ayarla açık bir akış varken konteyneri durdurdum. Süreç kapanamadı ve Docker onu zorla öldürdü (çıkış kodu 137).
- Önerilen düzenle (kısaltılmış sürelerle) durdurdum. Biten cevap tamamlandı, bitmeyen fark edildi ve süreç temiz kapandı (çıkış kodu 0). Bu sırada gelen yeni istek cevap alamadı.

## Testle göstereceklerim
- Tarayıcı bağlantıyı kesince cevap tamamlanıyor ve kaydediliyor.
- Yavaş bir izleyici üreticiyi durdurmuyor.
- Üreticide beklenmeyen bir hata olursa mesaj açık kalmıyor.
- Sınır doluyken gelen istek `503` alıyor ve kredi rezerv edilmiyor.
- Kapanışta süresi dolan cevap `failed` (`interrupted`) oluyor ve tek bir olay yayınlanıyor.
- Üretici ile bekçi görev aynı anda yazarsa yalnızca biri kazanıyor.

## Görsel cevabı (21 Aralık güncellemesi)
Faz 8'in başında görsel işlerinin sohbette nasıl duracağına karar verdim. Görselin kendisi ADR 0015'te.

- Görsel cevabı akmaz. Mesaj `pending` durumundan doğrudan `completed` ya da `failed` olur, `streaming` olmaz. `chat` tarayıcıya akış yerine mesajın kendisini döner, arayüz mesajı bugünkü gibi 2 saniyede bir okur.
- "Bir sohbette tek cevap" kuralı görselde de geçerli. Görsel beklerken aynı sohbette yeni mesaj ve yeniden üretme `409 answer_in_progress` alır. Görsel yaklaşık 10 saniye sürüyor, kullanıcı bu süre boyunca başka bir sohbete geçebilir.
- Başlamış görsel durdurulamaz. Sağlayıcıya giden istek geri alınamıyor ve parası ödeniyor. Durdurma ucu görsel cevabında `409 cannot_cancel` döner, arayüz düğmeyi göstermez.
- Sohbeti silmek de bekleyen görseli durdurmaz. Kalıcı silme bekleyen görseli beklemez (#357, 21 Aralık). Görselin olayını `media-jobs` yayınlıyor, sohbet silindikten sonra biten görselin dosyasını da kendisi siliyor. Beklenseydi olayı hiç gelmeyen bir görsel sohbetin silinmesini sonsuza kadar bekletirdi.
- Görsel mesajının son durumunu `media-jobs` belirler, `chat` bunu `media.*` olayından öğrenir. Görsel için `chat` `message.*` olayı yayınlamaz. Kredi ve kullanım kaydı yalnızca `media.*` ile yapılır.
- Olay gelmezse bekçi görev devreye girer. Olay ölü mektup kuyruğuna düşmüş ya da `media-jobs` uzun süre kapalı kalmış olabilir. Bekçi dakikada bir, 3 dakikadan eski ve hâlâ `pending` olan görsel mesajı için işin durumunu `media-jobs`'tan okur (`getJobByMessage`) ve olay işleyicisiyle aynı koşullu yazmayla mesaja geçirir. İş hâlâ sürüyorsa ya da `media-jobs`'a ulaşılamıyorsa bekler. İş hiç açılmadıysa mesaj `failed` (`not_started`) olur. Bekçi yalnızca bitmiş işin sonucunu yazar, kendisi bir sonuç uydurmaz.
- Bekçinin süresi ilk planda 10 dakikaydı. #357'de 3 dakikaya indirdim, çünkü arayüz bekleyen mesajı 10 dakika izliyor ve bekçi daha geç gelirse kullanıcı sonucu göremezdi. Kısa tutmanın zararı yok: bekçi süren işe yazmıyor, yalnızca soruyor. Görsel çoğunlukla 10 saniyede bitiyor ve olay hemen geliyor.
- `media-jobs` her işi en geç 2 + 6 dakika ve bir süpürme aralığı içinde bitirir. 10 dakikadan uzun süren iş için bekçi uyarı yazar (`chat.media_answer_stuck`), çünkü bu `media-jobs`'un süpürme görevinin çalışmadığını gösterir. Bekçinin kapattığı her mesaj da log'a girer (`chat.media_closed_by_watchdog`). Olayların kaybolduğunu bu sayıdan anlıyorum.
- Görsel yeniden oluşturulabilir, başarılısı da. Yeniden üretme ucu mesaja bakıp hangi akışa gideceğini seçer. Görselde aynı istek metni ve aynı ayarla yeni bir iş açılır ve yeni sürüm bekleyen mesaj olarak `201` ile döner (#635).
- Arayüz görseli seçilen oranda bir kartta bekler, süreyi mesajın `created_at`'inden sayar. Görsel beklerken yazı kutusu durdur yerine kapalı Gönder düğmesini gösterir (#637, #639).
- `media-jobs` kapanırken süren görselleri bekler. Yetişmeyen görsel `failed` (`interrupted`) olur, kullanıcıdan ücret alınmaz. 21 Aralık'ta (#354) seçtim: sağlayıcıyı bekleyen görsellere 15 saniye tanınır (medyan görsel ~10 saniye), kayıtlar 50 saniye beklenir. Docker'ın bekleme süresi 90 saniye (`services/media-jobs/SCHEMA.md`, "Kapanış"). `chat`'in bekçisi etkilenmez: kesilen iş en geç yine ~285. saniyede kapanır.

## Ne zaman yeniden değerlendirilir
- Kullanıcıların akan cevabı sayfa yenileyince de izlemesi istendiğinde.
- Video ya da 1 dakikadan uzun süren işler geldiğinde. O zaman görselin sohbeti bekletmesi ve durdurulamaması kullanıcıyı zorlayabilir.
