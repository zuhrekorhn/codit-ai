# 0005 — Kredi defteri ve çalışma alanı (workspace)

Durum: Kabul edildi · Tarih: 2026-12-04

## Bağlam
Gelir modeli aylık abonelik (içinde aylık kredi) + ek kredi paketi. Ödeme ve model çağrısı farklı servislerde. İlk sürüm bireysel kullanıcıya, ileride kurumsal müşteriye açılacak.

## Karar
- Kredi bir bakiye alanı değil, silinmeyen hareket defteri (ledger). Bakiye hareketlerin toplamı.
- Her kredinin kaynağı (abonelik, ek paket, deneme, düzeltme) ve son kullanma tarihi tutulur; önce süresi en erken dolan kredi harcanır.
- Mesajdan önce tahmini tutar rezerve edilir, cevap bitince gerçek maliyetle kesinleştirilir; rezerv zaman aşımında kendiliğinden düşer.
- Para ve maliyet tam sayı: maliyet USD mikro-cent, fiyat TL kuruş.
  - *Güncelleme (2026-12-09):* Fiyatların dolar gösterilip TL tahsil edilmesi gündeme geldiği için satış fiyatı şimdilik USD cent (`price_usd_cents`) tutuluyor, tahsilat TL kuruş. Kesin karar ADR 0006'da verilecek.
- Kullanıcıya ait tüm veri `workspace_id`'ye bağlı. İlk sürümde her kullanıcının tek, kişisel çalışma alanı var.

## Sonuçlar
- Artı: denetimde her kuruşun izi sürülür; bakiye eksiye düşmez; kurumsala geçiş sadece üyelik eklemek demek.
- Eksi: tek bir bakiye alanına göre sorgular biraz daha karmaşık; bakiye için özet/önbellek gerekebilir.
