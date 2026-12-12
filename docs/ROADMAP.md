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

Sprintler birer haftadır. Tarihler tahminidir. 12 Aralık'ta gerçek hıza göre güncelledim.

| Sprint | Tarih | İş |
|---|---|---|
| 1 | 7–13 Ara | Faz 1 ve Faz 2 bitti. İlk plana göre Faz 2 24 Ocak'ta bitecekti. |
| 2 | 14–20 Ara | Faz 3, dilim A: 3.1–3.3 (token doğrulama, account, web iskeleti ve giriş) → **1. durak** |
| 3 | 21–27 Ara | 3.4–3.6 (model kataloğu, akan cevap, chat tabloları ve şifreleme) |
| 4 | 28 Ara–3 Oca | 3.7 (mesaj gönderme ve akan cevap; yılbaşı, hafif) |
| 5 | 4–10 Oca | 3.8–3.11 (sohbet ekranı, tüketici, usage) → **2. ve 3. durak, dilim A biter**, dilim B alt issue'lara bölünür |
| 6–7 | 11–24 Oca | Faz 3, dilim B. Sonunda dilim C alt issue'lara bölünür |
| 8–9 | 25 Oca–7 Şub | Faz 3, dilim C → **Faz 3 biter** |
| 10+ | 8 Şub → | Faz 4 (başında alt issue'lara bölünür) |

### Faz 3'ün dilimleri

Faz 3'ü katman katman değil, uçtan uca dilimlerle yazıyorum. Böylece parçaların uyuşmadığı yerler fazın sonunda değil, ilk haftalarda ortaya çıkar. Ayrıntılı liste #47'de.

- **Dilim A:** Kullanıcı giriş yapar, yazar ve cevap akar. Üç durağı var: ekranda giriş yapan kullanıcının adı, ekranda akan ilk mesaj, Grafana'da mesajın uçtan uca izi. Gerçek hıza ilk durakta bakıp tarihleri güncelleyeceğim.
- **Dilim B:** Günlük kullanılabilir sohbet. Durdurma, yeniden üretme, sohbet listesi, silme, uzun sohbeti kırpma, hız sınırı.
- **Dilim C:** Kişisel veri ve kapanış. Onay ekranı, hesap silme, beğeni butonları, güvenlik kontrolleri.

Dilim B ve C'nin alt issue'ları henüz açık değil. Bölünmelerini kapanış issue'ları güvenceye alıyor: #111 bitmeden dilim B'ye, dilim B'nin kapanış issue'su bitmeden dilim C'ye başlamayacağım. Dilim C bitene kadar dışarıdan kullanıcı almayacağım.

Faz 1'de yalnızca ilk mesajın ihtiyaç duyduğu API'ler (account, chat, model) yazılır. billing, usage ve media-jobs API'leri (1.13–1.15) kendi fazlarının başında yazılır: kod başlayınca öğrenilenler onları değiştirebilir (karar 2026-12-09).

İlk gerçek API anahtarı Ocak ortasına kadar gerekmez: LiteLLM önce para harcamayan sahte bir modelle kurulur.

## Dış kararlar

Yönetim, e-ticaret sorumlusu, muhasebeci, avukat ve KVKK danışmanından gelecek kararlar ve en geç hangi fazdan önce gelmeleri gerektiği issue #19'da (1.18) takip edilir.
