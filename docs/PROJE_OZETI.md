# Projenin kısa özeti

## Ne yapıyorum

Claude, GPT, Gemini ve DeepSeek gibi yapay zekâ modellerini tek ekranda toplayan bir platform yazıyorum. Kullanıcı her biri için ayrı üyelik almıyor. Sorusunu yazıyor, sistem o işe uygun modeli seçiyor. İsterse modeli kendisi seçiyor.

Para kazanma yolumuz aylık abonelik ve ek kredi paketi olacak. Yönetim panelinden modelleri, fiyatları ve maliyeti takip edeceğiz.

## Şu an ne çalışıyor

- Üye olma, giriş, onay ekranı ve hesap silme çalışıyor.
- Kullanıcı sohbet edebiliyor. Cevabı durdurabiliyor, yeniden üretebiliyor ve beğenebiliyor. Eski sohbetlerine dönebiliyor.
- Kullanıcı modeli kendisi seçebiliyor ve her cevabın hangi modelden geldiğini görüyor.
- Yönetim panelinde model eklenebiliyor, denenebiliyor, düzenlenebiliyor, açılıp kapatılabiliyor.
- Panelden modelin yeni fiyatı ileri bir tarih için girilebiliyor. Otomatik seçimin hangi modeli kullanacağı da panelden değişiyor.
- Panelde yapılan her değişiklik kimin yaptığıyla birlikte işlem geçmişinde duruyor.
- Her cevabın token sayısı ve maliyeti kaydediliyor.

Cevaplar şimdilik örnek metin. Gerçek modeller API anahtarları gelince bağlanacak.

## Henüz ne yok

- Gerçek modeller yok, API anahtarı bekliyor.
- Kredi, abonelik ve ödeme yok.
- Maliyet ve kullanım raporu ekranı yok. Veriler birikiyor, ekranını Faz 6'da yazacağım.
- Görsel üretimi yok.
- Sistem şu an yalnızca benim bilgisayarımda çalışıyor, internette yayında değil.
- Kullanıcı sözleşmesi ve KVKK metinleri taslak. Nihai metinler gelmeden dışarıdan kullanıcı almayacağım.

## Nasıl çalışıyor

Bir soru şu yolu izliyor:

1. Kullanıcı sitede sorusunu yazar.
2. Giriş kapısı (Traefik) isteği doğru parçaya yollar.
3. Sohbet servisi kullanıcının onaylarına bakar ve soruyu şifreleyip kaydeder.
4. Model servisi hangi modelin cevaplayacağına karar verir ve soruyu ona iletir.
5. Cevap yazıldıkça kullanıcının ekranına akar.
6. Cevap bitince kullanım servisi token sayısını ve maliyeti yazar. Bu servis mesajın içini görmez.

Sistemi küçük parçalara böldüm. Her parçanın tek bir işi ve kendi veritabanı var. Bir parçayı değiştirirken diğerlerini bozma ihtimalim azalıyor. Örneğin ödeme kısmını sohbetin koduna dokunmadan ekleyebileceğim.

| Parça | Ne yapar |
| --- | --- |
| Site | Kullanıcının gördüğü ekranlar |
| Yönetim paneli | Yalnızca yöneticilerin girebildiği ayrı ekranlar |
| `account` | Profil, çalışma alanı ve onaylar |
| `chat` | Sohbetler ve mesajlar |
| `model` | Model listesi, fiyatlar ve model seçimi |
| `usage` | Kullanım sayıları ve maliyet |
| `billing` | Kredi ve ödeme, henüz yazılmadı |
| `media-jobs` | Görsel ve video, henüz yazılmadı |

Servisleri Python ile, ekranları TypeScript ile yazdım. Giriş için Keycloak, modellere bağlanmak için LiteLLM kullanıyorum. İkisi de hazır ve açık kaynak programlar.

## Gelebilecek sorular

**Neden doğrudan ChatGPT kullanmıyoruz?** ChatGPT tek firmanın modellerini sunuyor. Bizde dört firmanın modeli tek yerde olacak ve basit sorular ucuz modele gidecek. Aradaki fark bizim kazancımız olabilir.

**Bu cevaplar gerçek mi?** Hayır, önceden yazılmış örnek metinler. Cevabın kendisi dışında her adım gerçek çalışıyor.

**Maliyeti nasıl kontrol edeceğiz?** Firmalardaki bakiye ön ödemeli olacak. Sistem her cevabın maliyetini ayrıca kaydediyor. Kredi sistemi gelince kredisi biten kullanıcının sorusu modele gitmeyecek.

**Mesajlar güvende mi?** Mesajları veritabanında şifreli saklıyorum. Kullanıcı hesabını silince sohbetleri de siliniyor. Gerçek modeller bağlanınca soru, cevabı yazan firmaya gitmek zorunda. Bunu kullanıcıya aydınlatma metninde söylüyoruz, hukuki tarafını KVKK danışmanına soracağım.

**Bir model bozulursa ne olur?** "Otomatik" seçiliyken sistem, tanımladığımız yedek modele geçebiliyor. Kullanıcı modeli kendisi seçtiyse başka modele geçmiyoruz, çünkü cevabı o modelden istedi. Hata mesajı görüyor ve başka bir model seçebiliyor.

**Yeni bir model çıkınca ne kadar iş?** Firma zaten bağlıysa ayar dosyasına birkaç satır ekliyorum, gerisini panelden yapıyorum.

**Kodun çalıştığını nereden biliyorsun?** Her değişiklikte otomatik testler çalışıyor. Servislerde 1.318, sitede 281, yönetim panelinde 251 test var. Testlerden biri bile kırmızıysa değişikliği ana koda almıyorum.

**Ne zaman biter?** Bu fazın sonunda, Ocak'ın son haftasında, gerçek modellerle ilk demoyu planlıyorum. Bu tarih API anahtarlarına bağlı. Yayın tarihi ödeme sağlayıcısına ve hukuki metinlere de bağlı olduğu için şimdiden söz veremiyorum. Sıralama [ROADMAP.md](ROADMAP.md) dosyasında.
