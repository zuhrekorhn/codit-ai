# Projenin kısa özeti

## Ne yapıyorum

Claude, GPT, Gemini ve DeepSeek gibi yapay zekâ modellerini tek ekranda toplayan bir platform yazıyorum. Kullanıcı her biri için ayrı üyelik almıyor. Sorusunu yazıyor, sistem o işe uygun modeli seçiyor. İsterse modeli kendisi seçiyor.

Para kazanma yolumuz aylık abonelik ve ek kredi paketi olacak. Yönetim panelinden modelleri, fiyatları ve maliyeti takip edeceğiz.

## Neredeyim

İşi 10 faza böldüm. İlk üç fazı bitirdim, dördüncü fazın yönetim paneli ve model seçimi kısmını da yazdım. Üçüncü fazı ilk planda 10 Ocak'ta bitirecektim, 14 Aralık'ta bitirdim.

| Faz | Ne yapıyorum | Durum |
| --- | --- | --- |
| 1 | Kararlar, veritabanı tasarımları ve servislerin birbiriyle konuşma kuralları | Bitti |
| 2 | Bütün sistemin üzerinde durduğu altyapı | Bitti |
| 3 | Üyelik, sohbet, onaylar ve hesap silme | Bitti |
| 4 | Yönetim paneli, model seçimi ve gerçek modeller | Sürüyor |
| 5 | Kredi, ücretsiz deneme ve sunucu kurulumu | Sırada |
| 6 | Maliyet ve kullanım raporları | Sırada |
| 7 | Soruya göre en uygun modeli seçme | Sırada |
| 8 | Görsel üretimi | Sırada |
| 9 | Ödeme ve fatura | Sırada |
| 10 | Yayın hazırlığı | Sırada |

İlk üç faz en çok temel isteyen kısımdı. Sonraki fazlar bu temeli kullanacak.

## Neler hazır

**Kullanıcı tarafı**

- Kullanıcı üye oluyor, giriş yapıyor ve onaylarını veriyor. İsterse hesabını siliyor.
- Sohbet ediyor ve cevap yazıldıkça ekranda akıyor. Cevabı durdurabiliyor, yeniden üretebiliyor ve beğenebiliyor.
- Eski sohbetlerine dönebiliyor.
- Modeli kendisi seçebiliyor ve her cevabı hangi modelin yazdığını görüyor.

**Yönetim paneli**

- Yönetici model ekliyor, deniyor, düzenliyor, açıyor ve kapatıyor.
- Modelin fiyatını değiştiriyor. Yeni fiyatı ileri bir tarih için de girebiliyor.
- Otomatik seçimin hangi modeli kullanacağını belirliyor.
- Yapılan her değişikliği, kimin yaptığıyla birlikte işlem geçmişinde görüyor.

**Altyapı**

Altyapıyı bütün servisler için ortak kurdum. Bugün sohbet ve yönetim paneli bunun üzerinde çalışıyor. Kredi, ödeme ve görsel üretimi de aynı altyapıyı kullanacak.

| Araç | Ne işe yarıyor |
| --- | --- |
| Keycloak | Üyeliği, girişi ve yönetici yetkisini yönetiyor. |
| Traefik | Sistemin giriş kapısı. Gelen isteği doğru servise yolluyor. |
| RabbitMQ | Servisler arasında haber taşıyor. Bir servis kapalıysa haber bekliyor, kaybolmuyor. |
| LiteLLM | Bütün yapay zekâ modellerine tek yerden bağlanmamı sağlıyor. |
| PostgreSQL | Verileri saklıyor. Her servisin kendi veritabanı var. |
| Grafana | Bir isteğin nereden geçtiğini ve nerede hata aldığını gösteriyor. |

- **Mesajlar korunuyor.** Mesajları veritabanında şifreli saklıyorum. Kullanıcı hesabını silince sohbetleri de siliniyor.
- **Maliyet kaydediliyor.** Sistem her cevabın token sayısını ve maliyetini yazıyor, günlük toplamları da kendisi çıkarıyor.
- **Her değişiklik denetleniyor.** Kod değişince 1.800'den fazla otomatik test çalışıyor. Testlerden biri bile hata verirse değişikliği ana koda almıyorum.

## Sırada ne var

- **Gerçek modeller:** Bağlantı yolu hazır. Cevaplar şimdilik örnek metin, API anahtarları gelince gerçek modelleri bağlayıp deneyeceğim.
- **Kredi ve ödeme:** Veritabanı tasarımını yaptım, kodunu yazacağım. Sohbet servisi, kredi için gereken bilgileri şimdiden gönderiyor.
- **Maliyet raporu:** Altyapısı hazır ve veriler birikiyor. Yalnızca ekranı kaldı, onu Faz 6'da yazacağım.
- **Görsel üretimi:** Veritabanı tasarımını yaptım, kodunu Faz 8'de yazacağım.
- **Hukuki metinler:** Kullanıcı sözleşmesinin ve KVKK metinlerinin taslakları var, nihai halleri hazırlanacak.

## Nasıl çalışıyor

Bir soru şu yolu izliyor:

1. Kullanıcı sitede sorusunu yazar.
2. Giriş kapısı (Traefik) isteği doğru parçaya yollar.
3. Sohbet servisi kullanıcının onaylarına bakar ve soruyu şifreleyip kaydeder.
4. Model servisi hangi modelin cevaplayacağına karar verir ve soruyu ona iletir.
5. Cevap yazıldıkça kullanıcının ekranına akar.
6. Cevap bitince kullanım servisi token sayısını ve maliyeti yazar. Bu servis mesajın içini görmez.

Sistemi küçük parçalara böldüm. Her parçanın tek bir işi ve kendi veritabanı var. Bir parçayı değiştirirken diğerlerini bozma ihtimalim azalıyor. Örneğin ödeme kısmını sohbetin koduna dokunmadan ekleyebileceğim.

| Parça | Ne yapar | Durum |
| --- | --- | --- |
| Site | Kullanıcının gördüğü ekranlar | Çalışıyor |
| Yönetim paneli | Yalnızca yöneticilerin girebildiği ayrı ekranlar | Çalışıyor |
| `account` | Profil, çalışma alanı ve onaylar | Çalışıyor |
| `chat` | Sohbetler ve mesajlar | Çalışıyor |
| `model` | Model listesi, fiyatlar ve model seçimi | Çalışıyor |
| `usage` | Kullanım sayıları ve maliyet | Çalışıyor |
| `billing` | Kredi ve ödeme | Tasarımı hazır |
| `media-jobs` | Görsel ve video | Tasarımı hazır |

Servisleri Python ile, ekranları TypeScript ile yazdım. Altyapıda hazır ve yaygın kullanılan programları seçtim.
