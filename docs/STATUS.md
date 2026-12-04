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

## Sıradaki adım
- `gh auth login` ile GitHub girişi, VS Code'da önerilen eklentilerin kurulumu.
- `git init`, `.gitattributes` (LF satır sonu), ilk commit ve GitHub reposu.
- GitHub Projects panosu ve 10 fazın milestone'ları.
- Veritabanı şemaları ve olay şemaları (Faz 1).

## Açık sorular ve engeller
- Python monorepo düzeni (tek uv workspace mı, servis başına ayrı ortam mı) henüz kararlaştırılmadı; Faz 2'de.
- Repo şimdilik kişisel GitHub hesabında; Codit organizasyonu açılınca oraya taşınacak.
- Sanal POS sağlayıcısının adı, API bilgileri, tekrarlayan ödeme desteği (e-ticaret sitelerini yöneten kişiye sorulacak).
- e-Arşiv entegratörü ve KDV (muhasebe).
- KVKK metinleri ve yurt dışı aktarım (avukat/danışman).
- Aylık API bütçesi ve maliyet alarm eşiği (yönetim).

## Bu hafta öğrendiklerim
- ...
