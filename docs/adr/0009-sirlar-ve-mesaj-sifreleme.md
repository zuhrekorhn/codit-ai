# 0009 — Sırların yönetimi ve mesaj şifreleme

Durum: Kabul edildi · Tarih: 2026-12-10

## Bağlam
#34 iki soruya cevap istiyor. Sırlar (parolalar, anahtarlar) her ortamda nerede duracak? Mesaj içeriklerini şifreleyen anahtar nerede duracak ve nasıl değiştirilecek?

Mesaj metni ve sohbet başlığı `chat` veritabanında şifreli tutuluyor (`services/chat/SCHEMA.md`). Her şifreli değerin yanında, onu hangi anahtarın şifrelediğini söyleyen bir `key_id` sütunu var. Şemada anahtarın kendisi yok.

Kararı verirken önce neye karşı korunduğumuzu yazdım:

- Veritabanının bir kopyası ya da bir yedeği çalınabilir.
- Sunucuya ya da veritabanına yetkisiz biri girebilir.
- Mesaj içeriği log'a sızabilir.

`chat` servisinin kendisi bu listede yok. İçeriği kullanıcıya göstermek, admin panelde yetkiyle göstermek ve ileride izinli mesajları model eğitimi için dışa aktarmak, `chat` üzerinden yapılan meşru kullanımlardır. Şifreleme bu kullanımları engellemez.

Mesaj anahtarı için üç seçeneği karşılaştırdım:

- **Anahtar `chat`'in ayarlarında.** Basit, yeni bir sistem gerekmiyor. Ama sunucuya giren biri anahtarı da görebilir.
- **Ana anahtar bir anahtar kasasında (bulut KMS ya da Vault).** En güçlü seçenek bu, ama ya bir bulut sağlayıcısına bağlanıyor ya da Vault'u işletmeyi gerektiriyor. Canlı ortamın sunucusu henüz seçilmedi.
- **Şifrelemeyi veritabanına bırakmak (pgcrypto ya da disk şifreleme).** Veritabanına giren biri metni okuyabiliyor, anahtar da SQL sorgularıyla log'a düşebiliyor. Bu seçenek "içerik şifreli" kuralını karşılamıyor.

## Karar

### Mesaj şifreleme
Zarf şifreleme (envelope encryption) kullanacağım. İki tür anahtar var:

- **Veri anahtarları** mesajları ve başlıkları şifreler. `chat` veritabanındaki `tbl_data_keys` tablosunda dururlar. Tabloda her anahtar, ana anahtarla şifrelenmiş haliyle durur. Mesajdaki `key_id` bu tablonun satırını gösterir.
- **Ana anahtar** yalnızca veri anahtarlarını şifreler. Bugün `chat`'in `.env` dosyasında durur. Canlı ortamın sunucusu seçilince bir anahtar kasasına (KMS) taşınacak.

Ana anahtarı kullanan kısım `ports/` altında bir arayüzdür. Arayüz ana anahtarın kendisini vermez, yalnızca veri anahtarını kilitler ve açar, çünkü KMS de anahtarını dışarı vermez. Bugün ana anahtarı `.env`'den okuyan bir adapter yazacağım. KMS'e geçince yeni bir adapter ekleyeceğim. Mesaj okuyan ve yazan kod bu geçişten etkilenmez.

Ayrıntılar:

- Yöntem AES-256-GCM. Bu yöntem metni gizler ve metnin değiştirilip değiştirilmediğini de denetler. Python'da `cryptography` kütüphanesini kullanacağım. Kütüphaneyi şifreleme kodunu yazdığım PR'da ekleyeceğim.
- Her şifreli değer kendi satırına bağlanır. Mesaj içeriği `message_id`'ye, sohbet başlığı sohbetin kimliğine bağlanır. Değerin başlık mı içerik mi olduğu da bağa girer. Tekrarlanan istekleri tanıyan hash de aynı yolla şifrelenir ve cevabın kimliğine bağlanır (13 Aralık 2026'da ekledim). Biri veritabanında iki satırın şifreli değerini yer değiştirirse `chat` değeri açmaz ve hata verir.
- Şifreleme ve çözme yalnızca `chat`'te yapılır. Anahtarlar, açılmış içerik ve şifreli değerler log'a yazılmaz. Tek istisna dosyalardır: görselleri `media-jobs` aynı yöntemle ve kendi ana anahtarıyla şifreler. Her dosyanın kendi veri anahtarı var (ADR 0015, ADR 0016, 21 Aralık).
- Her kullanıcıya ya da çalışma alanına ayrı anahtar verilmez. Silinen bir kullanıcının yedeklerdeki verisi, yedeklerin saklama süresi dolunca yedekle birlikte imha edilir. İleride kullanıcı başına anahtar gerekirse anahtar değiştirme görevi bu geçişi de yapabilir.

### Anahtar değiştirme
- **Veri anahtarını değiştirmek:** `tbl_data_keys`'e yeni bir anahtar eklenir ve yeni mesajlar onunla şifrelenir. Eski mesajlar eski anahtarla açılmaya devam eder. Eski anahtar o anda emekliye ayrılır. Bir komut eski mesajları yeni anahtarla yeniden şifreler (#969). Veri anahtarını yılda bir kez ve sızıntı şüphesinde değiştireceğim.
- **Ana anahtarı değiştirmek:** Yalnızca veri anahtarları yeni ana anahtarla yeniden şifrelenir. Mesajlara dokunulmaz, bu yüzden iş birkaç satırla biter. Ana anahtarı sızıntı şüphesinde ve KMS'e geçerken değiştireceğim. Sızıntı şüphesinde veri anahtarı da değişir ve eski mesajlar yeniden şifrelenir. Adımların sırası `services/chat/README.md`'de.
- Anahtar değiştirme adımlarını şifreleme kodunu yazarken `services/chat/README.md`'ye yazacağım.

### Sırlar
Her ortamın kendi sırları vardır. Bir ortamın anahtarı ya da parolası başka bir ortamda kullanılmaz.

| Ortam | Sırlar nerede |
| --- | --- |
| Geliştirme | Repo kökündeki `.env` (repoya girmez). Örneği `.env.example`'da. |
| CI | GitHub Secrets. Bugün CI yalnızca geçici bir test parolası kullanıyor. |
| Staging ve canlı | Sunucuda, yalnızca servisin kullanıcısının okuyabildiği bir `.env` dosyası. Asıl kopyası bir parola yöneticisinde durur. |

- Ana anahtarın yedeği parola yöneticisinde durur, veritabanı yedeklerinin yanında durmaz. Ana anahtar kaybolursa bütün mesajlar okunamaz hale gelir. Ana anahtar yedekle aynı yerde durursa şifrelemenin bir anlamı kalmaz.
- Canlıdaki gerçek veriler staging'e kopyalanmaz. Staging kendi deneme verisiyle çalışır.
- Ayrı bir sır yönetim sistemi (Vault gibi) şimdilik kurulmaz.

### Mesajların model eğitiminde kullanılması
Mesajları ileride kendi modelimi eğitmek için kullanmayı planlıyorum. Dışa aktarma işini bugün yazmıyorum. Ama sonradan değiştirmesi zor olan kuralları şimdi koyuyorum:

- Yalnızca dışa aktarma anında `product_improvement` izni açık olan üyelerin mesajları alınır (`services/account/SCHEMA.md`, `tbl_consents`). İznini geri alan kullanıcının mesajları bir sonraki dışa aktarmaya girmez.
- Ücretsiz deneme mesajları hiç alınmaz, çünkü misafirin hesabı ve verilmiş bir izni yok.
- Mesajlardaki kişisel bilgiler (ad, telefon, e-posta, kimlik numarası gibi) eğitim verisine girmeden temizlenir.
- Eğitim veri seti ayrı ve sürümlü tutulur. Her sürüm hangi mesajları içerdiğini kaydeder. Bir silme talebi gelince bir sonraki sürüm o mesajlar olmadan üretilir.
- Bir model bir kez eğitildikten sonra o veriyi modelin içinden çıkarmak mümkün değil. Bu durumun hukuki karşılığını avukata soracağım.
- Dışa aktarma işinin hangi serviste çalışacağına ve nasıl çalışacağına eğitim zamanı gelince ayrı bir ADR ile karar vereceğim.
- Dışa aktarma işi yazılana kadar silinen sohbet, izni açık olan kullanıcınınki bile olsa eğitim için de kayboluyor. Bunu sonradan düzelteceğim: izinli mesajları kişisel bilgilerini temizleyip düzenli olarak ayrı bir veri setine almayı planlıyorum. Avukatın cevabı gelene kadar silme kuralları olduğu gibi kalıyor.

## Sonuçlar
- Artı: Çalınan bir veritabanı kopyası ya da yedek okunamaz, çünkü ana anahtar onlarla birlikte durmuyor.
- Artı: Şemada `key_id` dışında bir değişiklik gerekmiyor. Yalnızca `chat`'e `tbl_data_keys` tablosu ekleniyor.
- Artı: KMS'e geçmek yalnızca yeni bir adapter yazmak demek.
- Eksi: Bugün ana anahtar sunucuda duruyor. Sunucuya giren biri onu okuyabilir. KMS'e geçene kadar bu riski kabul ediyorum.
- Eksi: Veritabanı şifreli metinde arama yapamaz. Arama `chat`'in içinde, o çalışma alanının verisi çözülerek yapılır (`services/chat/SCHEMA.md`). Arama yavaşlarsa ayrı bir arama indeksini ADR ile değerlendireceğim.
- Eksi: Ana anahtar kaybolursa mesajlar kurtarılamaz. Bu yüzden ana anahtarın yedeği zorunlu.

## Avukata sorulacaklar
- Mesajları model eğitiminde kullanmak için açık rıza yeterli mi? Rıza metni neyi söylemeli?
- Kullanıcı iznini geri alırsa ya da hesabını silerse daha önce eğitilmiş modeller için ne yapmam gerekiyor?
- Sohbetlerin yarısı Claude, GPT ve Gemini'nin cevapları. Sağlayıcıların kullanım şartlarının çoğunda, çıktılarını rakip bir model geliştirmek için kullanmayı kısıtlayan maddeler var. Model cevaplarını eğitimde kullanabilir miyim, yoksa yalnızca kullanıcının kendi mesajlarını mı kullanmalıyım?
- Hesabını silen kullanıcının mesajlarını eğitim için saklayabilir miyim? Saklayabilirsem sözleşmede ve rıza metninde ne yazmalı? Mesajın içinde ad, telefon ya da sağlık bilgisi olabilir, bu yüzden yalnızca hesabın adını silmek metni anonim yapmıyor.
- Kişisel bilgileri temizlenmiş ve gerçekten anonim hale gelmiş mesajlar, kullanıcı hesabını sildikten sonra eğitim veri setinde kalabilir mi? Bir metnin anonim sayılması için ne yapmam gerekiyor?

Kullanıcı sözleşmesini ve rıza metnini avukatın cevaplarına göre hazırlatacağım.

## Ne zaman yeniden değerlendirilir
- Canlı ortamın sunucusu ya da bulut sağlayıcısı seçildiğinde (KMS'e geçiş).
- Ekibe yeni bir geliştirici katıldığında (sırların paylaşılması).
- Avukatın cevapları eğitim kurallarını değiştirdiğinde.
