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

Sprintler birer haftadır. Tarihler tahminidir; ilk iki sprintten sonra gerçek hıza göre güncellenir.

| Sprint | Tarih | İş |
|---|---|---|
| 1 | 7–13 Ara | 1.1–1.6, 1.8, 1.9: sözleşme düzeltmeleri ve kararlar; 1.22: dış inceleme düzeltmeleri |
| 2 | 14–20 Ara | 1.10–1.12: account / chat / model API taslakları; 1.18 soru listeleri; **Faz 2 başlar**: 2.1–2.4 (uv, kök yapılandırma, CI, Dependabot) |
| 3 | 21–27 Ara | 1.7, 1.16, 1.17, 1.19–1.21 → **Faz 1 biter**; 2.5–2.7 (Docker hazırlığı, PostgreSQL, RabbitMQ) |
| 4 | 28 Ara–3 Oca | 2.8–2.11: chat iskeleti, `libs/platform` başlangıcı (yılbaşı, hafif) |
| 5 | 4–10 Oca | 2.12–2.15: sırlar, LiteLLM (önce sahte model), Keycloak, JWT kararı |
| 6 | 11–17 Oca | 2.16–2.19: Traefik, izleme, outbox |
| 7 | 18–24 Oca | 2.20–2.24: relay, tüketici, HTTP istemcisi, iskeletler → **Faz 2 biter** |
| 8+ | 25 Oca → | Faz 3 (başında alt task'lara bölünür) |

Faz 1'de yalnızca ilk mesajın ihtiyaç duyduğu API'ler (account, chat, model) yazılır. billing, usage ve media-jobs API'leri (1.13–1.15) kendi fazlarının başında yazılır: kod başlayınca öğrenilenler onları değiştirebilir (karar 2026-12-09).

İlk gerçek API anahtarı Ocak ortasına kadar gerekmez: LiteLLM önce para harcamayan sahte bir modelle kurulur.

## Dış kararlar

Yönetim, e-ticaret sorumlusu, muhasebeci, avukat ve KVKK danışmanından gelecek kararlar ve en geç hangi fazdan önce gelmeleri gerektiği issue #19'da (1.18) takip edilir.
