# STATUS

Güncelleme: 2026-12-07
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
- Tablo adlarına `tbl_` öneki kararı verildi, kural `docs/CONTRIBUTING.md`'ye yazıldı ve chat şemasına uygulandı.
- `billing` servisinin şeması 1. bölüm yazıldı: `services/billing/SCHEMA.md` (kredi girişleri, kredi hareketleri, rezervler).
- Fiyatlar dolar olarak gösterilip o günün kuruyla TL tahsil edilecek (yasal teyit bekliyor; ADR billing 2. bölümde yazılacak).

- `billing` şemasına plan, paket ve abonelik tabloları eklendi. Kararlar: zam yenilemede uygulanır, iptal dönem sonunda geçerli olur, ek paket yalnızca abonelere satılır.
- `model` servisinin şeması yazıldı: `services/model/SCHEMA.md` (katalog, fiyat geçmişi, router kuralları, eval).

## Sıradaki adım
- Faz 1: `billing` ödeme ve fatura tabloları (sanal POS ve e-Arşiv bilgileri gelince); dolar fiyat / TL tahsilat için ADR 0006.
- Faz 1: diğer servislerin veritabanı şemaları (sıradaki: `account`; sonra `usage`, `media-jobs`).
- Faz 1: bütün şemalar bitince genel inceleme: her servisin tabloları ve sütunları baştan sona birlikte gözden geçirilecek, olay şemalarına bundan sonra geçilecek.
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
- Fiyatı dolar gösterip TL tahsil etmek yasal olarak uygun mu, e-Arşiv faturası nasıl kesilecek (muhasebeci/avukat).
- 1 kredi neye eşit olacak (kredi birimi) ve gerçek kredi tutarı `message.completed` olayına nereden gelecek. Diğer billing soruları `services/billing/SCHEMA.md` içinde.

## Bu hafta öğrendiklerim
- Servis = program, veritabanı = onun dolabı, tablo = çekmece. Her servisin kendi şeması var.
- Tablo, sütun türleri, birincil anahtar (PK), yabancı anahtar (FK), NULL, CHECK, index.
- Bire-çok ilişkide FK "çok" tarafına konur (mesaj sohbetini gösterir).
- Hesaplanabilen veri saklanmaz. Soft delete. Şifreleme ≠ hash.
- Outbox ve processed_events tablolarının neden gerektiği.
- Kredi defteri: giriş (tahsis) ve düşüş (hareket) ayrı satırlar. Satır silinmez, süresi dolan kredi yeni bir eksi satırla düşer.
- Defter bakiyesi ile kullanılabilir bakiye farkı (kartta provizyon gibi); rezerv ve kesinleştirme.
- Tekrar gelen olay tutarla değil, mesajın kimliğiyle (UNIQUE) tanınır.
- Model fiyatı: giriş ve çıkış token'ı ayrı, 1 milyon token başına. Para float değil, küçük birimde tam sayı (mikro-cent).
- Fiyat geçmişi: yeni fiyat yeni satırdır; mesaja, gönderildiği andan önce başlayan en son fiyat uygulanır.
- Router kural tablosu ve yedek model; kuralda kullanılan model, yerine başkası seçilmeden pasifleştirilemez.
- Plan bir menü, abonelik bir sipariştir. Fiyat satış anında kayda kopyalanır, böylece geçmiş bozulmaz.
