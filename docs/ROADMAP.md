# Yol haritası

Fazlar sırayla ilerler. Her fazın sonunda gösterilebilir bir çıktı olur.

1. **Sözleşmeler ve kararlar.** OpenAPI ve olay şemalarının ilk sürümü, veritabanı şemaları. Çıktı: onaylı `contracts/` klasörü.
2. **Platform iskeleti.** docker-compose (PostgreSQL, Redis, RabbitMQ, Keycloak, Traefik, LiteLLM, Grafana), `libs/platform` (log, izleme, outbox), CI. Çıktı: tek komutla ayağa kalkan, birbirini görebilen boş servisler.
3. **Uçtan uca ilk mesaj.** Giriş, chat servisi, model servisi, tek model, streaming, kullanım olayı. Çıktı: giriş yapan kullanıcının sohbet edebildiği ekran, mesajın izi Grafana'da.
4. **Çoklu model ve katalog.** Admin'den model ekleme ve pasifleştirme, 4 metin modeli, model seçici.
5. **Kredi ve ücretsiz deneme.** Kredi defteri, rezerv/kesinleştir akışı, ücretsiz ilk mesaj, kayıt sonrası sohbetin hesaba bağlanması.
6. **Admin analiz paneli.** Model, kullanıcı ve güne göre kullanım, maliyet, çalışma sayısı, hata oranı. TL fiyatlarının belirlenmesi.
7. **Router v1 ve değerlendirme seti.** "Otomatik" seçeneği, iş türü × zorluk tablosu, Türkçe eval seti.
8. **Ödeme ve fatura.** Sanal POS test ortamı, sonra canlı. e-Arşiv entegrasyonu.
9. **Görsel üretimi.** fal.ai ile asenkron iş akışı, medya depolama.
10. **Yayın hazırlığı.** KVKK maddeleri, güvenlik taraması, yük testi, yedekten geri yükleme denemesi, canlıya çıkış.

Sonrası: router v2 (beğeni verisiyle), kendi GPU'larımızda vLLM, kurumsal plan, ajan özellikleri.

## İlk hafta (7–11 Aralık 2026)

- **Pazartesi:** kurulum, repo, çalışma kuralları, `docs/`, GitHub Projects panosu ve milestone'lar
- **Salı:** veritabanı şemaları, olay listesi ve olay şemaları (`contracts/events/`)
- **Çarşamba:** servislerin OpenAPI taslakları (`contracts/openapi/`)
- **Perşembe:** `infra/docker-compose.yml` (PostgreSQL, Redis, RabbitMQ), LiteLLM ile ilk model isteği
- **Cuma:** `libs/platform` iskeleti, ilk servis (`chat`: `/health`, Dockerfile, test), GitHub Actions, kurucuya demo
