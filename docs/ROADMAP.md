# Yol haritası

Fazlar sırayla ilerler. Her fazın sonunda gösterilebilir bir çıktı olur. İşlerin ayrıntısı GitHub panosundadır: https://github.com/users/zuhrekorhn/projects/2 (her faz bir milestone; Faz 3–10 için bir üst issue, içinde kontrol listesi).

1. **Sözleşmeler ve kararlar.** Olay şemalarının düzeltilmesi, OpenAPI taslakları, RabbitMQ topolojisi, dış kararların soru listeleri. Çıktı: onaylı `contracts/` klasörü.
2. **Platform iskeleti.** CI ve pre-commit, docker-compose (PostgreSQL, Redis, RabbitMQ, Keycloak, Traefik, LiteLLM, izleme), `libs/platform` (log, izleme, veritabanı, outbox, tüketici, HTTP istemcisi), servis iskeletleri. Çıktı: tek komutla ayağa kalkan, birbirini görebilen boş servisler.
3. **Uçtan uca ilk mesaj.** Giriş ve onay ekranı, chat ve model servisleri, tek model, streaming, durdurma, kullanım olayı, hesap silme işleyicileri, beğeni butonları. Çıktı: giriş yapan kullanıcının sohbet edebildiği ekran, mesajın izi Grafana'da.
4. **Çoklu model ve katalog.** Admin'den model ekleme ve pasifleştirme, 4 metin modeli, model seçici, yedek modele geçiş, Türkçe eval seti v0. Çıktı: **ilk demo**.
5. **Kredi ve ücretsiz deneme.** Kredi defteri, rezerv/kesinleştir akışı, ücretsiz ilk mesaj ve kötüye kullanım korumaları, kayıt sonrası sohbetin hesaba bağlanması, staging ve yedekleme.
6. **Admin analiz paneli.** Model, kullanıcı ve güne göre kullanım, maliyet, hata oranı, alarmlar. TL fiyat tablosu taslağı.
7. **Router v1 ve değerlendirme seti.** "Otomatik" seçeneği, iş türü × zorluk tablosu, genişletilmiş Türkçe eval seti.
8. **Görsel üretimi.** fal.ai ile asenkron iş akışı, medya depolama, görsel girişi.
9. **Ödeme ve fatura.** Sanal POS test ortamı, sonra canlı. e-Arşiv entegrasyonu, mutabakat.
10. **Yayın hazırlığı.** Nihai KVKK metinleri, içerik denetimi, güvenlik taraması, yük testi, canlıya çıkış.

Görsel üretimi ödemeden önce gelir, çünkü ödeme fazı dışarıdan gelecek bilgilere (POS sağlayıcısı, e-Arşiv entegratörü) bağlıdır. Bu bilgiler erken gelirse sıra değişebilir.

Yayın sonrası: video üretimi, PDF/doküman yükleme, router v2 (beğeni verisiyle), kendi GPU'larımızda vLLM, kurumsal plan, ajan özellikleri.

## Sprint takvimi

Sprintler birer haftadır. Tarihler tahminidir; ilk iki sprintten sonra gerçek hıza göre güncellenir.

| Sprint | Tarih | İş |
|---|---|---|
| 1 | 7–13 Ara | 1.1–1.6: sözleşme düzeltmeleri ve kararlar; erken bittiği için 1.8 öne alındı |
| 2 | 14–20 Ara | 1.9–1.12: account / chat / model taslakları |
| 3 | 21–27 Ara | 1.13–1.21: kalan taslaklar, kararlar → **Faz 1 biter** |
| 4 | 28 Ara–3 Oca | 2.1–2.5: monorepo, CI, Dependabot, Docker hazırlığı (yılbaşı, hafif); 2.2'den sonra 1.7 (örnek olaylar ve testi, Python ortamı gerektirdiği için buraya taşındı) |
| 5 | 4–10 Oca | 2.6–2.11: PostgreSQL, RabbitMQ, chat iskeleti, `libs/platform` başlangıcı |
| 6 | 11–17 Oca | 2.12–2.18: LiteLLM, Keycloak, Traefik, izleme |
| 7 | 18–24 Oca | 2.19–2.24: outbox, tüketici, HTTP istemcisi → **Faz 2 biter** |
| 8+ | 25 Oca → | Faz 3 (başında alt task'lara bölünür) |

## Dış kararlar

Yönetim, e-ticaret sorumlusu, muhasebeci, avukat ve KVKK danışmanından gelecek kararlar ve en geç hangi fazdan önce gelmeleri gerektiği issue #19'da (1.18) takip edilir.
