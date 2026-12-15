# Yönetime gösterim

Bu belge gösterimde sırayla ne yapacağımı anlatır. Gösterim 10 dakika kadar sürer. Projeyi kısaca anlatan metin [PROJE_OZETI.md](PROJE_OZETI.md) dosyasında, anahtar isteğim [API_ANAHTARLARI.md](API_ANAHTARLARI.md) dosyasındadır.

## Başlamadan önce

1. Docker Desktop'ı açarım ve repo kökünde `docker compose --profile "*" up -d --build --wait` komutunu çalıştırırım.
2. Bir terminalde `npm run dev`, başka bir terminalde `npm run dev:admin` çalıştırırım.
3. Siteyi (http://localhost:3000) normal pencerede, paneli (http://localhost:3002) gizli pencerede açarım. İkisi ayrı pencerede olunca iki farklı hesapla aynı anda girebiliyorum.
4. Panele `admin@codit.test` ile girerim. Parolası `.env` dosyasındaki test kullanıcılarının parolasıdır.
5. Sitede ve panelde birer kez her sayfaya girerim. Geliştirme modunda bir sayfa ilk açılışta yavaş gelir, bunu gösterimde yaşamak istemiyorum.
6. Panelde "Örnek model" ve "Ayrıntılı örnek model"in aktif, diğer sahte modellerin pasif olduğuna bakarım.

`fake-demo` adını önceden denemem. Katalogdan model silinmediği için bu ad bir kez kullanılabiliyor. Model eklemeyi önceden denemek istersem formu doldurur, "Ekle"ye basmam.

## İlk cümlem

"Göreceğiniz cevaplar önceden yazılmış örnek metinler. Henüz gerçek bir yapay zekâ bağlı değil, çünkü API anahtarı istiyor. Geri kalan her şey gerçekten çalışıyor: üyelik, sohbet, kayıt, maliyet hesabı ve yönetim paneli."

## Akış

| Adım | Ne yaparım | Ne söylerim |
| --- | --- | --- |
| 1 | Sitede "Giriş yap"a, sonra "Üye ol"a basarım. Formu doldururum. E-posta olarak `gosterim@codit.test` gibi uydurma bir adres yazarım. | Parolayı bizim kodumuz görmüyor. Giriş işini Keycloak adlı hazır ve yaygın bir program yapıyor. |
| 2 | Formun altındaki iki zorunlu kutuyu işaretler, "Üye ol"a basarım. Sohbet ekranı açılır. | Hiçbir kutu önceden işaretli gelmiyor. Verilen her karar tarihiyle saklanıyor. Metinler şimdilik taslak. |
| 3 | "Merhaba" yazıp Enter'a basarım. | Model seçmedim, "Otomatik" yazıyor. Modeli sistem seçti. Cevabın altında hangi modelin cevapladığı yazıyor. |
| 4 | Mesaj kutusundaki "Otomatik"e basar, "Ayrıntılı örnek model"i seçer ve yeni bir soru sorarım. | Kullanıcı isterse modeli kendisi seçiyor. Cevaplarda başlık, tablo ve kod düzgün görünüyor. |
| 5 | Cevabı beğenirim, sonra "Yeniden üret"e basarım. | Beğeniler, hangi modelin daha iyi cevap verdiğini anlamamıza yarayacak. |
| 6 | Panele geçer, model listesini gösteririm. | Hangi modellerin açık olacağına ve fiyatlarına kod yazmadan buradan karar veriyoruz. |
| 7 | "Model ekle"ye basar, aşağıdaki değerleri yazar ve "Ekle"ye basarım. | Yeni model test durumunda başlıyor. Biz açana kadar kullanıcı onu görmüyor. |
| 8 | Modelin sayfasında "Dene"ye basarım, cevap gelince "Modeli aç"a ve "Aç"a basarım. | Kullanıcıya açmadan önce modelin cevap verdiğini görüyorum. |
| 9 | Siteye döner, model listesini yeniden açarım. Yeni modeli seçip soru sorarım. | Az önce eklediğim model kullanıcının listesine geldi. |
| 10 | Panelde modelin sayfasındaki üç nokta menüsünden "Modeli kapat"ı seçer, "Kapat"a basarım. Sonra sitede sayfayı yenilerim. | Eski cevap ve üzerindeki model adı duruyor. Kullanıcıya bu modelin artık kullanılamadığı yazıyor. |
| 11 | Panelde menüden "İşlem geçmişi"ne geçerim. | Az önce yaptığım her değişiklik, kimin yaptığı ve eski değeriyle burada duruyor. Bu kayıtlar silinemiyor. |

7. adımda forma şunları yazarım:

| Alan | Değer |
| --- | --- |
| Görünen ad | Gösterim modeli |
| Kod | `gosterim-modeli` |
| Sağlayıcı | Anthropic |
| Geçit adı | `fake-demo` |
| Bağlam penceresi | 128000 |
| En uzun cevap | 4096 |
| Giriş | 3 |
| Çıkış | 15 |

Önbellek alanlarını boş bırakırım. Fiyatlar örnektir, gerçek fiyatları anahtarlar gelince sağlayıcıların listesinden yazacağım.

## Son cümlem

"Ekranlar hazır. Gerçek modelleri bağlamak için API anahtarlarına ihtiyacım var." Sonra [API_ANAHTARLARI.md](API_ANAHTARLARI.md) dosyasındaki açıklamayı gösteririm.

## Bir şey ters giderse

| Ne olur | Ne yaparım |
| --- | --- |
| Sayfa açılmaz ya da "Tekrar dene" yazar | `docker compose ps` ile bütün parçaların açık olduğuna bakar, kapalı olanı `docker compose --profile "*" up -d --wait` ile açarım. |
| Yeni model listede görünmez | Panelde modelin aktif olduğuna bakar, sitede sayfayı yenilerim. |
| "Dene" hata verir | Geçit adının `fake-demo` olduğuna bakarım. |
| Üyelik adımı takılır | `kullanici@codit.test` ile girer, 3. adımdan devam ederim. |

## Göstermeyeceklerim

Kredi, ödeme, görsel üretimi ve kullanım raporu ekranları henüz yok. Sorulursa yol haritasındaki yerlerini söylerim.
