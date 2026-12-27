# 0005 — Kredi defteri ve çalışma alanı (workspace)

Durum: Kabul edildi · Tarih: 2026-12-04

## Bağlam
Gelir modeli aylık abonelik ve ek kredi paketi. Aboneliğin içinde aylık kredi var. Ödeme ile model çağrısı farklı servislerde duruyor. İlk sürüm bireysel kullanıcıya, sonrası kurumsal müşteriye açılacak.

## Karar
- Krediyi bir bakiye alanında değil, satırları silinmeyen bir hareket defterinde (ledger) tutuyorum. Bakiye, hareketlerin toplamıdır.
- Her kredinin kaynağını (abonelik, ek paket, deneme, düzeltme) ve son kullanma tarihini tutuyorum. Önce süresi en erken dolan kredi harcanır.
  - *Güncelleme (2026-12-19):* Hoş geldin kredisini bu sıradan ayırdım. Ücretli kredi yetiyorsa önce o harcanır. Krediyi de binde bire kadar tutuyorum, çünkü kısa bir mesaj 1 kredinin çok altında kalıyor.
  - *Güncelleme (2026-12-27):* 1 doların kaç kredi olduğu panelden değişiyor (#958). Defterin birimi sabit: 1 milikredi 100 mikro-cent. Oran yalnızca ekrandaki sayıyı değiştirdiği için eski ve yeni krediler aynı bakiyede toplanabiliyor, satış başlayınca oranı kilitlemek de gerekmiyor.
- Mesajdan önce tahmini tutar rezerve edilir, cevap bitince gerçek maliyetle kesinleştirilir. Rezervin süresi dolunca ayrılan kredi kendiliğinden serbest kalır.
- Parayı ve maliyeti tam sayı tutuyorum. Maliyet USD mikro-cent, fiyat TL kuruş.
  - *Güncelleme (2026-12-09):* Fiyatı dolar gösterip TL tahsil etmek gündeme geldi. Bu yüzden satış fiyatını şimdilik USD cent (`price_usd_cents`), tahsilatı TL kuruş tutuyorum. Kesin karar ADR 0006'da verilecek.
- Kullanıcıya ait bütün veriyi `workspace_id`'ye bağlıyorum. İlk sürümde her kullanıcının tek, kişisel bir çalışma alanı var.

## Sonuçlar
- Artı: Denetimde her kuruşun izini sürebiliyorum. Kurumsal sürüme geçmek için yalnızca üyelik eklemem yetiyor. Bakiye eksiye düşmüyor.
- Eksi: Sorgular tek bir bakiye alanına göre biraz daha karmaşık. Bakiye için özet ya da önbellek gerekebilir.
