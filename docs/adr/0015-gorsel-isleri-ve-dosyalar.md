# 0015 — Görsel işleri ve dosyalar

Durum: Kabul edildi · Tarih: 2026-12-21

## Bağlam
4. adımda sohbette görsel oluşturulacak. Yol haritası ilk gün iki karar istiyordu: uzun süren görsel işinin sohbette nasıl duracağı ve dosyaların tek sahibi. `media-jobs`'un şeması da fal.ai'ye göre yazılmıştı. O şemada iş sağlayıcıya verilir ve durumu ara ara sorulur.

Görsel denemesi (#350) başka bir şey gösterdi. OpenAI görseli LiteLLM üzerinden tek bir istekte, yaklaşık 10 saniyede veriyor. Ücreti token başına alıyor: metin girişinde 1 milyon token için 5 dolar, görsel çıkışında 30 dolar. Reddedilen istek `400` alıyor ve ücretli olup olmadığını bilmiyoruz. LiteLLM hata alan isteği tekrarlamıyor.

Bir kural da sırayı belirliyor: kullanıcının yazdığı metin yalnızca `chat`'te ve şifreli durur. `media-jobs` metni bir tabloya yazamaz.

Planı kod yazmadan önce bağımsız bir senior ve bir principal mühendise inceletim. İki tur sonra bu kararlarda anlaştık.

## Karar

### İş iki adımda açılır, metin yalnızca ikincide gelir
Metin cevabında sıra şöyle: tahmin, kredi rezervi, `chat`'in tek transaction'ı, sonra modele istek. Görselde de aynı sıra var, yalnızca tahmini ve rezervi `media-jobs` yapıyor.

1. `chat` → `media-jobs` iş açma ucu. `media-jobs` model'den fiyatı ve en kötü durumdaki tutarı alır. İşi önce `reserving` durumunda yazar, sonra `billing`'den yer ayırır. Kredi yetmezse satırı siler ve `billing`'in cevabı kullanıcıya kadar gider. Bu çağrıda metin yok.
2. `chat` kullanıcı mesajını ve `pending` cevabı tek transaction'da yazar.
3. `chat` → `media-jobs` başlatma ucu, metinle birlikte. Görseli bu isteği alan süreçteki bir görev üretir. Metin yalnızca o görevin belleğinde durur. Tabloya, log'a ya da olaya yazılmaz.

Sonuç `media.completed` ya da `media.failed` olayıyla gelir. Ayrıntılar `contracts/openapi/media-jobs.yaml` dosyasında.

Satırı `billing`'den önce yazmamın nedeni tekrar. `chat` cevap alamayıp aynı isteği yeniden gönderirse ikinci istek satırı bulur. Böylece ikinci bir rezerv açılmaz.

Bütün iç uçlar `chat`'in cevap mesajının kimliğiyle çalışıyor. İş açma isteğinin cevabı yolda kaybolursa `chat` işin kimliğini bilmeden de isteği tekrarlayabilir ya da iptal edebilir. İptal işten önce varırsa iz bırakılır ve geç gelen iş açma isteği reddedilir. `billing`'in rezerv iptali de böyle çalışıyor.

### Her iş tek bir olayla biter
`billing`'e dokunan her iş tam olarak bir `media.*` olayıyla biter. Hiç başlamadan iptal edilen iş de buna dahil: `media.failed`, `not_started`, tutar 0.

Bu kural takılı kalan mesajı önlüyor. `chat`'in transaction'ı yazılmış ama sonucu bağlantı koptuğu için belirsiz kalmış olabilir. `chat` o zaman işi iptal eder. Mesaj gerçekten yazıldıysa iptalin olayı onu kapatır.

`media-jobs-worker` sahipsiz işleri süpürür. 2 dakikadan eski `reserving` ve `reserved` işler `not_started` olur. Başlamasının üzerinden 6 dakika geçen iş `interrupted` olur. Her durum değişikliği koşullu yazılır. İki taraf aynı anda yazarsa ilk yazan kazanır.

### Görselin parası
Tutar token'dan hesaplanıyor. Kesinleştirme ve iade metindeki gibi olayla yapılıyor. Kullanıcıdan yalnızca tamamlanan görselin tutarı düşer. Sağlayıcının almış olabileceği ücret platform gideri olarak yazılır. Her sonucun tutarı `contracts/events/README.md`'deki tabloda.

Rezerv en kötü duruma göre açılıyor. Görselin metni en fazla 4.000 karakter. `chat` iş açarken metni değil, yalnızca metnin bayt sayısını gönderiyor ve rezervde her baytı bir token, üstüne 50 token pay sayıyorum. Metni token'lara bölen yöntem her token'a en az bir bayt verdiği için bu gerçek bir üst sınır. Kullanıcıya oluşturmadan önce gösterilen tutar ise tipik tutar: 200 token'lık metin ve görselin token'ı. Krediye çeviriyi `billing` yapıyor, `media-jobs` çeviri oranını bilmiyor.

21 Aralık güncellemesi (#351): İlk halinde rezervi her zaman 4.000 karakterlik metinle hesaplıyordum. Orta kalite kare görselin rezervi 0,0635 dolar oluyordu ve ücretsiz günlük sınır 0,10 dolar olduğu için bir üye günde ancak bir orta görsel oluşturabiliyordu. Bayt sayısıyla rezerv 0,0447 dolara iniyor, günde iki orta ya da üç düşük kalite görsel sığıyor.

Görsel isteği hata alınca kendiliğinden tekrarlanmıyor. Yoksa aynı görsele iki kez para ödenebilirdi.

### Dosyaların tek sahibi `media-jobs`
Üretilen görsel de, ileride kullanıcının yükleyeceği görsel de `media-jobs`'ta durur. İkisi aynı tabloyu, aynı depoyu, aynı dosya kimliğini ve aynı silme kuralını kullanır. STATUS'ta yüklemeyi `chat`'e koymayı önermiştim. Bu kararla o öneriyi değiştiriyorum. İki servis aynı depoya yazsaydı silme kuralı ikiye bölünürdü.

Hangi dosyanın hangi mesaja ait olduğunu `chat` tutar. `media.completed` olayındaki dosya kimliklerini ayrı bir tabloya yazar (aşağıdaki "Güncelleme" bölümü). Bilgi tek yönde akıyor. `media-jobs` mesajın içeriğini bilmiyor.

Silme kuralı tek: hesap silinince çalışma alanının bütün dosyaları silinir. Sohbet kalıcı olarak silinince o sohbetin dosyaları silinir. Hiçbir sohbete bağlanmamış dosyayı ayrı bir kontrol bulur. Süreler `docs/DATA_RETENTION.md`'de (#352, #356).

Yükleme ucu bu adımda yazılmıyor, 6. adımda gelecek.

25 Aralık güncellemesi (#902): Dosya ucu üretilen görseli istenen boyutta da verebiliyor. Boyutlandırılmış hali saklanmıyor, bu yüzden silme kuralı değişmedi (ADR 0022).

### Dosyalar şifreli durur
Görsel, mesajın içeriği sayılır. ADR 0009 mesaj içeriğinin şifreli durmasını istiyor. `media-jobs` dosyayı depoya yazmadan önce şifreler. Yöntem `chat`'teki zarf şifrelemenin aynısı: AES-256-GCM, veri anahtarları `media-jobs`'un veritabanında, ana anahtar `media-jobs`'un `.env` dosyasında. Her şifreli dosya kendi kimliğine bağlıdır. Dosyanın başında bir sürüm baytı var.

21 Aralık güncellemesi (#352): Dosyalar paylaşılan veri anahtarıyla şifrelenmiyor. Her dosyanın kendi anahtarı var. Anahtar ana anahtarla şifrelenip dosyanın satırında duruyor ve dosya silinince satırla birlikte gidiyor. Böylece depoda kalan bir kopya da açılamaz. Gerekçesi ve yazma ile silme sırası ADR 0016'da.

Depo yalnızca şifreli bayt görüyor. Bu yüzden depo seçimi (#352) şifrelemeyi etkilemiyor. Depodaki dosyanın adı `{workspace_id}/{file_id}`. İlk halinde bu adın kişisel veri taşımadığını yazmıştım. Ama `workspace_id` takma adlı bir kimlik ve deponun log'unda görünüyor (ADR 0016).

Dosyayı tek parça şifreliyorum, çünkü görsel birkaç MB. Video gelmeden önce parça parça şifrelemeye geçmem gerekecek, yoksa video ileri sarılamaz.

### Dosya kendi sitemizden, oturum çereziyle açılır
Tarayıcı dosyayı `media-jobs`'tan arayüzün sunucusu ve gateway üzerinden ister. `media-jobs` dosyanın sahibine bakar, şifresini çözer ve baytları gönderir. İmzalı bir depo adresi yok.

Issue #352 "kısa süreli bir adres" diyordu. O maddenin amacı dosyayı yalnızca sahibinin açabilmesi. Bunu oturum çerezi sağlıyor. İmzalı adres üç sorun getirirdi. Depoyu dışarıya açmam ve sayfanın güvenlik kuralına (CSP) depo adresini eklemem gerekirdi. Adres birkaç dakika boyunca log'lardan okunabilirdi. Şifreli dosyayı depo kendisi açamazdı.

Dosya kendi adresimizden açıldığı için cevapta güvenlik başlıkları var. Tür kayıtlı türdür ve yalnızca PNG, JPEG ya da WebP olabilir. SVG ve HTML hiçbir zaman kabul edilmez. Tarayıcı türü tahmin etmez (`nosniff`). Dosya doğrudan açılsa bile içinde betik çalışmaz (`sandbox`). Bunlar yükleme gelince önemli olacak, kuralı şimdiden koyuyorum.

### Sağlayıcının metni de saklanmaz
Sağlayıcının hata metni log'a ve olaya yazılmaz, çünkü içinde isteğin metni olabilir. Görsel sağlayıcıları metni değiştirip geri verebiliyor (`revised_prompt`). Bu alanı da gizleme listesine ekledim.

21 Aralık güncellemesi (#354): LiteLLM 1.114.2'nin istek kaydetmeme ayarının görsel ucunu da kapsadığını denedim. İçinde işaret olan bir metinle bütün sahte görsel modellerine istek gönderdim: başarı, sayısız başarı, red, `500`, `429`, kopan bağlantı ve istemcinin beklemeyi bıraktığı takılan istek. Varsayılan log düzeyinde işaret LiteLLM'in log'unda hiç geçmedi. DEBUG düzeyinde isteğin gövdesi yazılıyor, bu yüzden DEBUG hiç açılmıyor (ADR 0010, "Log"). Deneme `scripts/litellm_image_check.py`'de, LiteLLM'in her sürüm değişikliğinde yeniden çalışır.

## Değerlendirdiğim diğer yollar
- **Tek çağrı, metin dahil.** `chat` işi açar açmaz görsel üretilmeye başlardı. Ama `chat`'in transaction'ı kaybederse görselin parası ödenmiş olurdu. Rezervden önce satır yazmak da reddedilen isteğin satır bırakmaması kuralını bozardı.
- **Görseli `media-jobs-worker` üretsin.** Metin kuyruktan geçmek zorunda kalırdı, kuyruk da onu diske yazar.
- **Yüklemenin sahibi `chat` olsun.** Bu durumda iki servis aynı depoya yazardı.
- **Depo kendisi şifrelesin.** Depoya erişen herkes dosyayı açık görürdü. Depo seçimi de şifrelemeye bağlanırdı.
- **İmzalı adres.** Gerekçesi yukarıda.

## Güncelleme (21 Aralık): dosya kimlikleri ayrı tabloda

İlk halinde dosya kimliklerini mesajın şifreli parça listesine (`{"type": "image", "file_id": "…"}`) yazacaktım. #355'te bunu değiştirdim. Kimlikler artık şifresiz `tbl_message_media_files` tablosunda duruyor.

Olayı `chat-worker` işliyor. Onun ana anahtarı bilerek yok, bu yüzden şifreli içeriğe yazamıyor. Anahtarı ona verseydim worker bütün sohbetleri çözebilirdi. Dosya kimliği rastgele bir numara, görseli de istek metnini de göstermiyor. Şifrelemeye ihtiyacı yok. Üçüncü yol kimlikleri her okumada `media-jobs`'tan sormaktı. O zaman sohbetin açılması `media-jobs`'un ayakta olmasına bağlı kalırdı.

Görsel mesajının içerik satırı yok. Mesaj uçları dosyaları `files` alanında döner (#357). Ayrıntı `services/chat/SCHEMA.md`'de.

## Sonuçlar
- Artı: Metin cevabındaki sıra, iptal ve tekrar kuralları görselde de geçerli. Yeni bir kavram yok.
- Artı: Görselin son durumunu tek bir servis belirliyor. "`chat` hata dedi ama kredi düştü" gibi bir çelişki çıkmıyor.
- Artı: Depo şifreli bayt görüyor, değiştirmesi kolay.
- Eksi: Görselin baytları `media-jobs`'tan ve arayüzün sunucusundan geçiyor. Görsel başına birkaç MB, bugünkü yük için sorun değil. Yük artarsa önbellek ya da başka bir yol düşüneceğim.
- Eksi: Görsel `media-jobs`'un API sürecinde üretiliyor. Süreç aniden ölürse o görsel yarıda kalır ve parası platforma kalabilir. Kullanıcıdan ücret alınmaz.
- Eksi: Bir sohbette görsel beklerken yeni mesaj yazılamıyor (ADR 0011).

## Ne zaman yeniden değerlendirilir
- Video geldiğinde: parça parça şifreleme, uzun işler ve bekletme kuralı.
- fal.ai eklendiğinde: sağlayıcının işi sonradan bildirdiği düzen için durum sorgusu ya da webhook.
- Görsel trafiği arayüzün sunucusunu zorlarsa.
