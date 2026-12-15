# Yol haritası

Fazlar sırayla ilerler. Her fazın sonunda gösterilebilir bir çıktı olur. İşlerin ayrıntısı GitHub panosundadır: https://github.com/users/zuhrekorhn/projects/2 (her faz bir milestone; Faz 3–10 için bir üst issue, içinde kontrol listesi).

1. **Sözleşmeler ve kararlar.** Olay şemalarının düzeltilmesi, OpenAPI taslakları, RabbitMQ topolojisi, dış kararların soru listeleri. Çıktı: onaylı `contracts/` klasörü.
2. **Platform iskeleti.** CI ve pre-commit, docker-compose (PostgreSQL, Redis, RabbitMQ, Keycloak, Traefik, LiteLLM, izleme), `libs/platform` (log, izleme, veritabanı, outbox, tüketici, HTTP istemcisi), servis iskeletleri. Çıktı: tek komutla ayağa kalkan, birbirini görebilen boş servisler.
3. **Uçtan uca ilk mesaj.** Giriş ve onay ekranı, chat ve model servisleri, tek model, streaming, durdurma, kullanım olayı, hesap silme işleyicileri, beğeni butonları. Çıktı: giriş yapan kullanıcının sohbet edebildiği ekran, mesajın izi Grafana'da.
4. **Çoklu model ve katalog.** Admin'den model ekleme ve pasifleştirme, 4 metin modeli, model seçici, yedek modele geçiş, Türkçe eval seti v0. Çıktı: **ilk demo**.
5. **Kredi ve ücretsiz deneme.** Kredi defteri, rezerv/kesinleştir akışı, ücretsiz ilk mesaj ve kötüye kullanım korumaları, kayıt sonrası sohbetin hesaba bağlanması, staging ve yedekleme. Yöneticiler için iki adımlı giriş de bu fazda (#306): paroladan sonra telefondaki uygulamanın kodu istenecek. Dışarıdan gerçek kullanıcı almadan önce bitmiş olacak.
6. **Admin analiz paneli.** Model, kullanıcı ve güne göre kullanım, maliyet, hata oranı, alarmlar. Panelde "Yöneticiler" sayfası (#305): yönetici e-postasıyla yeni yönetici ekleyecek ve yetki kaldırabilecek. Son yönetici kendini kaldıramayacak, her değişiklik işlem geçmişine yazılacak. Fiyat tablosu taslağı (para birimi ADR 0006'daki karara göre).
7. **Router v1 ve değerlendirme seti.** "Otomatik" seçeneği, iş türü × zorluk tablosu, genişletilmiş Türkçe eval seti.
8. **Görsel üretimi.** fal.ai ile asenkron iş akışı, medya depolama, görsel girişi.
9. **Ödeme ve fatura.** Sanal POS test ortamı, sonra canlı. e-Arşiv entegrasyonu, mutabakat.
10. **Yayın hazırlığı.** Nihai KVKK metinleri, içerik denetimi, güvenlik taraması, yük testi, canlıya çıkış.

Görsel üretimi ödemeden önce gelir, çünkü ödeme fazı dışarıdan gelecek bilgilere (POS sağlayıcısı, e-Arşiv entegratörü) bağlıdır. Bu bilgiler erken gelirse sıra değişebilir.

Yayın sonrası: video üretimi, PDF/doküman yükleme, router v2 (beğeni verisiyle), kendi GPU'larımızda vLLM, kurumsal plan, ajan özellikleri.

## Sprint takvimi

Sprintler birer haftadır, tarihler tahminidir. 15 Aralık'ta takvimi gerçek hızıma göre yeniden yazdım. İlk planda 10 Ocak'ta olmayı beklediğim yere 14 Aralık'ta geldim. Yine de sonraki fazlara pay bıraktım, çünkü kredi, sunucu ve ödeme işlerini ilk kez yapacağım.

| Sprint | Tarih | İş |
|---|---|---|
| 1 | 7–13 Ara | Faz 1, Faz 2 ve Faz 3'ün ilk dilimi. **Bitti.** |
| 2 | 14–20 Ara | Faz 3'ün kalanı, admin paneli ve model seçici **bitti**. Üye olmadan ücretsiz mesajı Faz 5'ten bu haftaya aldım. Haftanın kalanında yedeğe geçiş, sohbet araması, Türkçe soru seti, soru seti çalıştırıcısı ve görev türü tahmini var (4.8, 4.9, 4.12, 4.19, 4.11). |
| 3 | 21–27 Ara | **Yönetime ara gösterim** (4.17). Faz 5'in başı: `billing` sözleşmesi, kredi defteri ve rezerv. |
| 4 | 28 Ara – 3 Oca | Faz 5: `chat`'in kredi istemesi, planlar ve aylık kredi. Yılbaşı haftası olduğu için işi az tuttum. |
| 5 | 4–10 Oca | Faz 5'in kalanı: staging, yedekleme, e-posta ayarı, yöneticiler için iki adımlı giriş ve veri indirme |
| 6 | 11–17 Oca | Faz 6: kullanım ve maliyet raporları, alarmlar, panelde "Yöneticiler" sayfası |
| 7 | 18–24 Oca | Faz 7: otomatik model seçimi |
| 8 | 25–31 Oca | Faz 8: görsel üretimi |
| 9–10 | 1–14 Şub | Faz 9: ödeme ve fatura |
| 11–12 | 15–28 Şub | Faz 10: yayın hazırlığı |

Takvimin dışarıdan gelecek bilgilere bağlı kısımları var. Bu bilgiler gecikirse o işler de gecikir, hızlı çalışmam bunu değiştirmez.

- **API anahtarları:** İlk gerçek modeli (4.18, 4.10) ilk anahtar gelince, dört modeli ve **ilk demoyu** (4.13–4.15) dört anahtar da gelince birer hafta içinde yapmayı planlıyorum. Sahte modellerle yapabildiğim işleri 20 Aralık'ta bitirmeyi hedefliyorum, bu yüzden anahtarları gösterimden hemen sonra isteyeceğim. Faz 7 gerçek modellerin sonuçlarına dayanıyor, anahtarlar gelmeden bitmez.
- **Kredi birimi ve plan fiyatları:** Faz 5'in planlar kısmı bunları bekliyor.
- **Sanal POS ve e-Arşiv bilgileri:** Faz 9 bunları bekliyor.
- **Hukuki metinler ve saklama süreleri:** Danışmanın cevapları gelene kadar süreler ve onay listesi geçici. Dışarıdan kullanıcı almadan önce nihai halleri hazır olacak.

### Faz 4'ün dilimleri

Ayrıntılı liste #48'de, alt issue'lar #232–#250.

- **Dilim A (bitti):** Admin modeli yönetir. Denetim kaydı, katalog, fiyat ve kural uçları, admin paneli.
- **Dilim B:** Kullanıcı modeli seçer, yönetim görür. Model seçici bitti, örnek modellerle yapacağım ara gösterim kaldı.
- **Dilim C (sırada):** Anahtar beklerken yapacaklarım. Yedeğe geçiş, sohbet başlıklarında arama, Türkçe soru seti, görev türü tahmini.
- **Dilim D:** Gerçek modeller ve demo. Önce tek gerçek model, sonra önbellek düzeni, dört model ve soru setinin sonuçları.

Dilim A, B ve C sahte modellerle yapılabiliyor, bu yüzden API anahtarlarını beklemiyor. Anahtarları, yönetim çalışan ekranları gördükten sonra isteyeceğim. Dört modeli birden eklemeden önce tek modeli deniyorum, çünkü sahte modeller gerçek bir sağlayıcının nasıl davrandığını göstermiyor.

`billing`, `usage` ve `media-jobs` API'lerini (1.13–1.15) kendi fazlarının başında yazacağım. Kod yazarken öğrendiklerim onları değiştirebilir (9 Aralık kararı).

## Dış kararlar

Yönetim, e-ticaret sorumlusu, muhasebeci, avukat ve KVKK danışmanından gelecek kararlar ve en geç hangi fazdan önce gelmeleri gerektiği issue #19'da (1.18) takip edilir.
