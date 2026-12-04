# STATUS

Güncelleme: 2026-12-04
Faz: 0 bitti → Faz 1 (Sözleşmeler ve kararlar) başlıyor

## Son yapılanlar
- WrongStack reposu incelendi; temel alınmayacak, provider katmanı fikir kaynağı.
- Mimari plan v2 hazırlandı: mikroservis, 6 iş servisi (bkz. `docs/ARCHITECTURE.md`).
- Teknik kararlar verildi ve ADR olarak yazıldı (`docs/adr/0001`–`0005`).
- Repo iskeleti ve dokümanlar oluşturuldu.
- Çalışma kuralları `docs/CONTRIBUTING.md` dosyasında toplandı.
- Geliştirme araçları kuruldu: Git, Docker Desktop, VS Code, uv 0.13, Python 3.12.16 (uv ile), Node.js 26 LTS, GitHub CLI. Git kimliği ve `init.defaultBranch=main` ayarlandı.
- `.vscode/extensions.json` (önerilen eklentiler) ve `.vscode/settings.json` (Ruff, mypy, Prettier ayarları) eklendi; `.gitignore` bu iki dosyaya izin verecek şekilde düzenlendi.
- GitHub girişi yapıldı, VS Code'da önerilen 12 eklenti kuruldu.
- Git deposu başlatıldı, `.gitattributes` (LF satır sonu) eklendi, özel GitHub reposu açıldı: https://github.com/zuhrekorhn/codit-ai
- 10 fazın her biri için GitHub milestone'u ve "Codit AI" Projects panosu oluşturuldu: https://github.com/users/zuhrekorhn/projects/2
- `chat` servisinin veritabanı şeması taslak v1 yazıldı: `services/chat/SCHEMA.md` (sohbet başlığı da şifreli; anonim sohbet `trial_session_id` ile).

## Sıradaki adım
- Faz 1: diğer servislerin veritabanı şemaları (sıradaki: `billing`, kredi defteri).
- Faz 1: olay listesi ve olay şemaları (`contracts/events/`).
- Faz 1: servislerin OpenAPI taslakları (`contracts/openapi/`).
- Faz 1 işlerini panoya issue olarak eklemek.

## Açık sorular ve engeller
- Python monorepo düzeni (tek uv workspace mı, servis başına ayrı ortam mı) henüz kararlaştırılmadı; Faz 2'de.
- Repo şimdilik kişisel GitHub hesabında; Codit organizasyonu açılınca oraya taşınacak.
- Sanal POS sağlayıcısının adı, API bilgileri, tekrarlayan ödeme desteği (e-ticaret sitelerini yöneten kişiye sorulacak).
- e-Arşiv entegratörü ve KDV (muhasebe).
- KVKK metinleri ve yurt dışı aktarım (avukat/danışman).
- Aylık API bütçesi ve maliyet alarm eşiği (yönetim).
- Silinen ve anonim sohbetlerin saklama süreleri (öneri 30 / 7 gün; KVKK danışmanı).
- Mesaj şifreleme anahtarlarının yönetimi (nerede tutulacak, nasıl değiştirilecek); Faz 2.

## Bu hafta öğrendiklerim
- Servis = program, veritabanı = onun dolabı, tablo = çekmece. Her servisin kendi şeması var.
- Tablo, sütun türleri, birincil anahtar (PK), yabancı anahtar (FK), NULL, CHECK, index.
- Bire-çok ilişkide FK "çok" tarafına konur (mesaj sohbetini gösterir).
- Hesaplanabilen veri saklanmaz. Soft delete. Şifreleme ≠ hash.
- Outbox ve processed_events tablolarının neden gerektiği.
