# Yol haritası

Fazlar sırayla ilerler. Her fazın sonunda gösterilebilir bir çıktı olur. İşlerin ayrıntısı GitHub panosundadır: https://github.com/users/zuhrekorhn/projects/2 (her faz bir milestone; Faz 3–10 için bir üst issue, içinde kontrol listesi).

1. **Sözleşmeler ve kararlar.** Olay şemalarının düzeltilmesi, OpenAPI taslakları, RabbitMQ topolojisi, dış kararların soru listeleri. Çıktı: onaylı `contracts/` klasörü.
2. **Platform iskeleti.** CI ve pre-commit, docker-compose (PostgreSQL, Redis, RabbitMQ, Keycloak, Traefik, LiteLLM, izleme), `libs/platform` (log, izleme, veritabanı, outbox, tüketici, HTTP istemcisi), servis iskeletleri. Çıktı: tek komutla ayağa kalkan, birbirini görebilen boş servisler.
3. **Uçtan uca ilk mesaj.** Giriş ve onay ekranı, chat ve model servisleri, tek model, streaming, durdurma, kullanım olayı, hesap silme işleyicileri, beğeni butonları. Çıktı: giriş yapan kullanıcının sohbet edebildiği ekran, mesajın izi Grafana'da.
4. **Çoklu model ve katalog.** Admin'den model ekleme ve pasifleştirme, 4 metin modeli, model seçici, yedek modele geçiş, Türkçe eval seti v0. Çıktı: **ilk demo**.
5. **Kredi ve ücretsiz deneme.** Kredi defteri, rezerv/kesinleştir akışı, ücretsiz ilk mesaj ve kötüye kullanım korumaları, kayıt sonrası sohbetin hesaba bağlanması, staging ve yedekleme.
6. **Admin analiz paneli.** Model, kullanıcı ve güne göre kullanım, maliyet, hata oranı, alarmlar. Fiyat tablosu taslağı (para birimi ADR 0006'daki karara göre).
7. **Router v1 ve değerlendirme seti.** "Otomatik" seçeneği, iş türü × zorluk tablosu, genişletilmiş Türkçe eval seti.
8. **Görsel üretimi.** fal.ai ile asenkron iş akışı, medya depolama, görsel girişi.
9. **Ödeme ve fatura.** Sanal POS test ortamı, sonra canlı. e-Arşiv entegrasyonu, mutabakat.
10. **Yayın hazırlığı.** Nihai KVKK metinleri, içerik denetimi, güvenlik taraması, yük testi, canlıya çıkış.

Görsel üretimi ödemeden önce gelir, çünkü ödeme fazı dışarıdan gelecek bilgilere (POS sağlayıcısı, e-Arşiv entegratörü) bağlıdır. Bu bilgiler erken gelirse sıra değişebilir.

Yayın sonrası: video üretimi, PDF/doküman yükleme, router v2 (beğeni verisiyle), kendi GPU'larımızda vLLM, kurumsal plan, ajan özellikleri.

## Sprint takvimi

Sprintler birer haftadır. Tarihler tahminidir. 14 Aralık'ta gerçek hıza göre yeniden güncelledim.

| Sprint | Tarih | İş |
|---|---|---|
| 1 | 7–13 Ara | Faz 1, Faz 2 ve Faz 3'ün dilim A'sı (3.1–3.10). Son plana göre dilim A 3 Ocak'ta bitecekti. |
| 2 | 14–20 Ara | Dilim B'nin kapanışı (3.22) ve dilim C'nin tamamı (3.23–3.38). **Faz 3 bitti.** Haftanın kalanında Faz 4'ün dilim A'sına başlıyorum (4.1–4.2). |
| 3 | 21–27 Ara | Modelin admin uçları (4.3–4.4) |
| 4 | 28 Ara – 3 Oca | Admin panelinin iskeleti (4.5), yılbaşı haftası hafif |
| 5 | 4–10 Oca | Admin ekranları, model seçici ve **yönetime ara gösterim** (4.6–4.7, 4.16–4.17). API anahtarlarını gösterimden sonra istiyorum. |
| 6 | 11–17 Oca | Yedeğe geçiş, sohbet araması, Türkçe soru seti (4.8–4.9, 4.12) |
| 7 | 18–24 Oca | Soru seti çalıştırıcısı, görev türü tahmini, ilk gerçek model ve önbellek düzeni (4.10–4.11, 4.18–4.19) |
| 8 | 25–31 Oca | Dört gerçek model ve **ilk demo** (4.13–4.15), API anahtarlarına bağlı |

Faz 3'ün üç dilimi de 14 Aralık'ta bitti. İlk planda 10 Ocak'ta bitecekti. KVKK danışmanının cevapları gelene kadar saklama süreleri ve onay listesi geçici. Faz 4'ün gerçek model isteyen işleri API anahtarlarını bekler. Anahtarlar Ocak ortasında gelmezse o işler gecikir, hızlı çalışmam bunu değiştirmez.

### Faz 3'ün dilimleri

Faz 3'ü katman katman değil, uçtan uca dilimlerle yazıyorum. Böylece parçaların uyuşmadığı yerler fazın sonunda değil, ilk haftalarda ortaya çıkar. Ayrıntılı liste #47'de.

- **Dilim A:** Kullanıcı giriş yapar, yazar ve cevap akar. Üç durağı var: ekranda giriş yapan kullanıcının adı, ekranda akan ilk mesaj, Grafana'da mesajın uçtan uca izi. Gerçek hıza ilk durakta ve dilimin sonunda baktım, tarihleri güncelledim.
- **Dilim B:** Günlük kullanılabilir sohbet. Durdurma, yeniden üretme, sohbet listesi, silme, uzun sohbeti kırpma, hız sınırı.
- **Dilim C:** Kişisel veri ve kapanış. Onay ekranı, hesap silme, beğeni butonları, güvenlik kontrolleri.

Dilim B'nin alt issue'ları #163–#173, dilim C'ninkiler #191–#205 ve #213. Dışarıdan kullanıcı almadan önce danışman teyidi, nihai metinler, veri indirme ve Keycloak'ın e-posta ayarı da bitmiş olacak (Faz 5).

### Faz 4'ün dilimleri

Ayrıntılı liste #48'de, alt issue'lar #232–#250.

- **Dilim A:** Admin modeli yönetir. Denetim kaydı, katalog, fiyat ve kural uçları, admin paneli.
- **Dilim B:** Kullanıcı modeli seçer, yönetim görür. Model seçici ve örnek modellerle yönetime ara gösterim.
- **Dilim C:** Anahtar beklerken yaptıklarım. Yedeğe geçiş, sohbet başlıklarında arama, Türkçe soru seti, görev türü tahmini.
- **Dilim D:** Gerçek modeller ve demo. Önce tek gerçek model, sonra önbellek düzeni, dört model ve soru setinin sonuçları.

Dilim A, B ve C sahte modellerle yapılabiliyor, bu yüzden API anahtarlarını beklemiyor. Anahtarları, yönetim çalışan ekranları gördükten sonra isteyeceğim. Dört modeli birden eklemeden önce tek modeli deniyorum, çünkü sahte modeller gerçek bir sağlayıcının nasıl davrandığını göstermiyor.

Faz 1'de yalnızca ilk mesajın ihtiyaç duyduğu API'ler (account, chat, model) yazılır. billing, usage ve media-jobs API'leri (1.13–1.15) kendi fazlarının başında yazılır: kod başlayınca öğrenilenler onları değiştirebilir (karar 2026-12-09).

İlk gerçek API anahtarı Ocak ortasına kadar gerekmez: LiteLLM önce para harcamayan sahte bir modelle kurulur.

## Dış kararlar

Yönetim, e-ticaret sorumlusu, muhasebeci, avukat ve KVKK danışmanından gelecek kararlar ve en geç hangi fazdan önce gelmeleri gerektiği issue #19'da (1.18) takip edilir.
