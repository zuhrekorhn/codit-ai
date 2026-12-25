# 0022 — Görseli kullanıcının yazdığı boyutta verme

Durum: Kabul edildi · Tarih: 2026-12-25

## Bağlam
Kullanıcı mesajına "100x100 piksel olsun" yazınca o boyutta bir dosya almasını istiyorum (#902). OpenAI'ın görsel modeli bu kadar küçük bir boyutu üretmiyor (#607). ChatGPT görseli büyük üretip sonra Python koduyla küçültüyor.

ChatGPT'de iki boyut denedim. 800x200 istediğimde yaklaşık 3:1 oranında geniş bir görsel üretti ve tam piksel ölçüsünü garanti etmediğini yazdı. 4000x4000 istediğimde kare bir görsel verdi, boyuttan söz etmedi.

Planı kod yazmadan önce bağımsız bir senior ve bir principal mühendise incelettim.

## Karar

### Boyutu `chat` okur
- Boyutu kullanıcının kendi metninden bir kural okur, yapay zekâ kullanmaz. Yazılan boyut, menüde seçilen oranın yerine geçer.
- `chat` boyutu mesajda iki sayı olarak saklar. Bu sayılar oran ve kalite gibi bir ayardır, mesajın içeriği değildir, bu yüzden şifrelenmez.
- `media-jobs`'un işi, olayları ve rezervi istenen boyutu bilmez. Kredi, üretilen görselin oranı ve kalitesiyle hesaplanır.

### Yalnızca boyut istenirse görsel yeniden çizilmez
- "Bunu 500x500 yap" gibi bir mesajda `chat` yeni bir cevap yazar ve ona önceki görselin dosyasını bağlar. Yönlendiriciye sormaz, iş açmaz, kredi harcanmaz.
- Mesajın yalnızca boyut istediğini de bir kural söyler. Boyutun dışında kalan her sözcük kısa bir listede olmalıdır. Listede olmayan bir sözcük varsa ("arka planı mavi olsun") görsel eskisi gibi yeniden çizilir.
- Bu cevapta "Yeniden oluştur" önceki görselin tarifini çizer ve ücretlidir.

### Boyutlandırılmış dosya saklanmaz
- `getFileContent` ucu `width` ve `height` alır. Görseli o anda özgün dosyadan hazırlar.
- Dosyayı ayrıca saklasaydım ikinci bir anahtar ve ikinci bir silme işi gerekirdi. Özgün görsel silinince boyutlandırılmış hali de alınamaz.
- Tarayıcıda da yapabilirdim, ama sonuç tarayıcıya göre değişirdi.
- Yalnızca üretilen görsel boyutlandırılır. Kullanıcının yüklediği görseli sunucu yine açmaz (ADR 0021).

### Görsel esnetilmez
- Oran farklıysa kenarlar ortadan kırpılır.
- Kenarlardan %10'dan fazlası kesilecekse görsel modeline bir not gider. Notta kesilecek iki kenarda boşluk bırakmasını ve konuyu ortalamasını isterim. Not kaydedilmez. Önce konunun kaplayacağı oranı yazıyordum, ama model geniş görselde bunu çok aştı ve elmanın altı kesildi. Boşluk istediğim iki denemede elma bütünüyle sığdı.
- Görsel büyütülebilir, bir kenar en fazla 4096 piksel olur. Büyütmek ayrıntı eklemez, arayüz bunu yazıyor.
- Oranı görselin çoğunu kestirecek kadar uzak olan boyutu `chat` çizmeden önce söylüyor ve kredi düşmüyor.

### Pillow
- Görseli açıp boyutlandırmak için Pillow'u ekledim. Standart kütüphanede bunu yapan bir araç yok.
- Aynı anda en fazla iki görsel açılır. Fazlası beş saniye bekler, sonra 503 alır.
- Ölçü pikseller açılmadan önce dosyanın başlığından okunur. 16,8 milyon pikselden büyük görsel açılmaz.

### Yapay zekâ etiketi
OpenAI'ın dosyaya koyduğu içerik kaydı (C2PA) yeniden kaydedince kayboluyor, eldeki gerçek görsellerle denedim. Dosyanın yapay zekâyla üretildiği belli olsun diye IPTC'nin `trainedAlgorithmicMedia` etiketini yazıyorum. Etiket C2PA gibi imzalı değildir. Yasal olarak yetip yetmediğini yayından önce danışmana soracağım. Özgün dosyada C2PA duruyor.

## Sonuçlar
- Her indirme sunucuda işlem yapar. 4000x4000 bir dosya kendi bilgisayarımda yaklaşık 2 saniye sürdü, 800x200 bir dosya 0,2 saniyeden kısa sürdü.
- 4000x4000 bir PNG yaklaşık 12 MB tutar.
- Yatay görselden 800x200 çıkarınca %62'si kesiliyordu. Bunun için boyut tablosuna geniş (3:1) ve uzun (1:3) oranları ekledim. Geniş görselde kesilen kısım %25'e iniyor.
- Geniş ve uzun oran her modelde olmayabilir. Modelin tablosunda yoksa `chat` görseli kare, yatay ve dikeyden en yakınıyla çizdirir. Bu iki oran menüde yoktur, yalnızca boyut yazılınca kullanılır.
- Orta kalitede geniş ve uzun görsel 443 token tuttu, yatay görsel 1132 token tutuyor. Yani bu görseller daha ucuz.

## Ne zaman yeniden bakarım
- Kullanıcılar çok sık büyük dosya indirirse.
- Görsel düzenleme eklendiğinde.
