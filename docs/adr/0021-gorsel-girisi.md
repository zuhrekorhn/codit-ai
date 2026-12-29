# 0021 — Sohbete görsel ekleme

Durum: Kabul edildi · Tarih: 2026-12-23

## Bağlam
Üye mesajına görsel ekleyecek ve model onu okuyacak (#358). Dosyaların tek sahibi `media-jobs` (ADR 0015). Burada görselin mesaja nasıl bağlandığını, modele nasıl gittiğini ve kaç kredi ayrılacağını kararlaştırdım.

Görselin kaç token tuttuğunu gerçek modellerle ölçtüm (`scripts/image_input_check.py`). GPT-6 Luna, GPT-6.1 Terra ve GPT-6.2 Sol aynı sonucu verdi:

| Görsel | Token |
| --- | --- |
| 512 × 512 | 307 |
| 1024 × 1024 | 1.228 |
| 2048 × 1536 | 2.941 |
| 2048 × 2048 | 3.000 |

Aramalı cevabın ucu bunlardan bir fazla sayıyor. Bu, OpenAI'ın belgesindeki hesapla aynı. Görsel 32 piksellik karelere bölünüyor, kare başına 1,2 token sayılıyor ve `detail: high` ile en çok 2.500 kare oluyor.

## Karar

### Yükleme
- Tarayıcı görselin uzun kenarını 2048 piksele indirir ve dosyayı `media-jobs`'a gönderir. Daha büyüğünü model zaten küçültüyor.
- `media-jobs` türü dosyanın ilk baytlarından bulur, ölçüyü dosyanın başlığından okur. JPEG, PNG ve WebP kabul eder. Hareketli görseli kabul etmez. Dosya en fazla 5 MB, kenarı en fazla 4096 piksel olabilir.
- Konum, cihaz ve tarih gibi bilgileri (EXIF, XMP) sunucu da siler. Yalnızca tarayıcıya güvenseydim oradaki bir hata yüzünden fotoğrafın çekildiği yer bizde kalabilirdi.
- Sunucu görseli çözmez, yalnızca dosyanın bölümlerini gezer. Bu yüzden görsel kütüphanesi gerekmiyor ve açılınca belleği dolduran bir dosya sunucuya zarar veremez. Sonradan eklediğim Pillow yalnızca üretilen görseli açıyor (ADR 0022).
- Yükleme zorunlu onayları ister. Bir çalışma alanı saatte en fazla 60 görsel yükleyebilir. Bu sayıyı 29 Aralık'tan beri panelden değiştirebiliyorum (#1044).

### Mesaja bağlama
- `chat` kredi ayırmadan önce `media-jobs`'a sorar: bu görseller bu çalışma alanının mı, hâlâ duruyor mu, başka bir mesaja bağlanmış mı? Bu soru hiçbir şeyi değiştirmez.
- `chat` mesajı yazarken aynı transaction'da `conversation.files_attached` olayını da yazar. `media-jobs` olay gelince dosyaya sohbetin kimliğini koyar.
- Bağlanmayan yükleme 24 saat sonra silinir. `chat` 12 saatten eski yüklemeyi kabul etmez. Aradaki fark olayın kuyrukta gecikmesine paydır.
- Bağlamayı doğrudan bir çağrıyla yapmadım. Çağrı başarılı olup mesaj yazılamasaydı görsel var olmayan bir sohbete bağlı kalırdı ve kullanıcı onu yeniden gönderemezdi.
- Mesajın görselleri `chat`'in `tbl_message_media_files` tablosunda durur. Üretilen görseller de orada.

### Modele gitme
- Görseli `chat` okur ve `model`'e verir. `model` `media-jobs`'u çağırmaz, çünkü `media-jobs` zaten `model`'i çağırıyor ve iki servis birbirine bağımlı olurdu.
- `chat` okuyamadığı görseli yine de bildirir, ama içeriğini boş bırakır. `model` onu tutar hesabında görsel gibi sayar ve sağlayıcıya yerine kısa bir not gönderir. Saymasaydı tahminde atılan mesajlar cevapta geri gelebilir ve ayrılan kredi yetmezdi.
- Geçmişteki görseller her soruda yeniden gider, yoksa model onları unuturdu. En fazla 10 görsel gider. Sınır aşılınca en eski 5'i birden nota döner. Her seferinde bir tanesi çıksaydı sağlayıcının önbelleği her görselde bozulurdu.
- Cevap alamamış eski sorunun görseli nota döner. Yoksa modelin reddettiği bir görsel sohbetteki bütün sonraki soruları da reddettirirdi.
- Bir cevapta giden görsellerin toplamı en fazla 20 MB olur.

### Kredi
- Rezervde görsel başına sabit 3.000 token sayılır. Ölçüye göre hesaplasaydım kazanç küçük olurdu, yanlış okunan bir ölçü de rezervi eksik bırakırdı. Kesinleşen tutar sağlayıcının saydığı gerçek token'dır.
- Yarıda kesilen cevapta token sayısı gelmez. O zaman görselin token'ı ölçüsünden hesaplanır.

### Hangi modeller
- Model, katalogda `vision` yeteneği varsa ve firmasının görsel sınırını ölçtüysem görsel okuyabilir sayılır. Bugün bu yalnızca OpenAI. Başka bir firmanın modeline geçmeden önce ölçümü onunla da yaparım.
- Kullanıcı görsel okuyamayan bir modeli elle seçtiyse mesaj `model_cannot_see_images` koduyla reddedilir. Arayüz bunu göndermeden önce söyler.
- Görsel yalnızca eski mesajlardaysa mesaj reddedilmez, model görselin yerinde not görür.

### Çizim isteğiyle karışmaması
Mesajda ekli görsel varsa yeni görsel çizilmez. Çizim yalnızca metinden yapılıyor, "bunu karikatür yap" isteğine alakasız bir görsel çıkardı. Model bunu yapamadığını yazıyla söyler. Yönlendirici eski mesajlardaki görselleri de not olarak görür.

## Sonuçlar
- Görselli mesaj `media-jobs`'un ayakta olmasını ister. O kapalıyken yazılı sohbet sürer, geçmişteki görsellerin yerine not gider.
- 10 görselli bir sohbete ara verip dönen kullanıcının ilk sorusu Terra'da yaklaşık 37 kredi fazla tutar. Sağlayıcının önbelleği sürerken bu fark yaklaşık 1,5 kredidir.
- Görsel OpenAI'a da gider. Aydınlatma metnine yüklenen görseller eklenmeli.
- Misafir görsel ekleyemez. Dosyalar çalışma alanına bağlı, misafirin çalışma alanı yok.

## Değerlendirdiğim diğer yollar
- **Görseli `model`'in okuması:** Baytlar bir servisten az geçerdi. İki servis birbirine bağımlı olurdu.
- **Görseli sunucuda yeniden kodlamak:** Bozuk dosyayı kesin ayıklardı. Yeni bir kütüphane ve sunucuda görsel çözme yükü getirirdi.
- **Görseli yalnızca eklendiği mesajda göndermek:** Ucuz olurdu. Kullanıcı görsel hakkında ikinci bir soru soramazdı.

## Ne zaman yeniden değerlendirilir
- OpenAI dışında bir firmanın modeli eklendiğinde.
- Görsel düzenleme eklendiğinde.
- PDF yükleme geldiğinde.
