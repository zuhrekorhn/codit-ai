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

## Ne zaman yeniden değerlendirilir
- Kullanıcıların akan cevabı sayfa yenileyince de izlemesi istendiğinde.
- Faz 8'de. Görsel ve video işleri 7 dakikadan uzun sürebilir. Bekçi görevin ve "bir sohbette tek cevap akar" kuralının bu işlere nasıl uygulanacağına o fazın başında karar vereceğim.
