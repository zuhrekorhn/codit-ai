# 0008 — Admin denetim kaydı: her servis kendi tablosunda

Durum: Kabul edildi · Tarih: 2026-12-10

## Bağlam
Admin panelden yapılan işlemlerin değiştirilemez bir kaydı tutulacak (`docs/ARCHITECTURE.md`, "Güvenlik ve KVKK"). Örneğin bir model fiyatı değiştiğinde "kim, ne zaman, önceki değer neydi, yeni değer ne oldu" sorusunun cevabı bu kayıttan okunacak.

Yetkili işlemler birkaç servise dağılıyor:

- `model`: model kataloğu, fiyatlar ve yönlendirme kuralları (`contracts/openapi/model.yaml`).
- `account`: ücretsiz deneme ayarları, ileride kullanıcı engelleme.
- `billing`: plan ve paket tanımları, elle kredi verme.
- `chat`: bir sohbetin içeriğinin görüntülenmesi. Bunun için ayrı bir yetki var ve bu yetki içerik denetçisi rolünde de bulunabilir (`docs/ARCHITECTURE.md`, ADR 0004).

İki seçeneği karşılaştırdım:

- **Her servis kendi kaydını kendi veritabanında tutar.** İşlemi yapan servis, kaydı da yazar.
- **Kayıtlar tek bir yerde toplanır.** Servisler işlemi bir olayla bildirir, bir servis bütün kayıtları toplar.

İkinci seçenekte kayıtlar tek listede durur. Ama çalışma kurallarına göre yeni servis açılmıyor (`docs/CONTRIBUTING.md`). Bu işin mevcut bir servise yüklenmesi gerekir ve iş hiçbir servisin asıl görevine uymuyor. Ayrıca değişiklik ile kayıt ayrı ayrı yazılır, arada kısa bir gecikme olur.

## Karar
Her servis, yetkili işlemlerin kaydını kendi veritabanındaki `tbl_audit_logs` tablosunda tutar.

### Neler kaydedilir
- Admin uçlarından (`/v1/admin/...`) yapılan her değişiklik.
- Değişmeyen bir şeyin kaydı tutulmaz. Örneğin aynı istek tekrar gönderildiğinde ve önceki değer ile yeni değer aynı olduğunda yeni satır yazılmaz.
- Okumalar kaydedilmez. İki istisna var: sohbet içeriğinin görüntülenmesi ve kullanıcı raporunun indirilmesi. Panelde üyelerin e-postası da okunuyor (#498) ve bunun kaydı tutulmuyor. *Güncelleme (2026-12-29):* İkinci yönetici gelmeden önce bunu yeniden değerlendirdim. E-posta görmeyi kaydetmiyorum, çünkü her sayfa açılışı bir kayıt üretirdi ve önemli kayıtlar bunların arasında kaybolurdu. Kullanıcı raporunu indirmeyi ise kaydediyorum, çünkü üyelerin adları o dosyayla panelin dışına çıkıyor (#1080, *30 Aralık'ta yazdım*). Dışarıdan ilk kullanıcı gelmeden önce e-posta kararına yeniden bakacağım.
- Admin verisini değiştiren zamanlanmış bir iş yazılırsa o da kaydeder, işlemi yapan olarak sistemi yazar.
- Veritabanına elle ya da migration ile yapılan değişiklikler bu kaydın kapsamında değildir. Onların izi migration dosyalarında ve git geçmişinde durur.

### Nasıl yazılır
- Kayıt, değişiklikle aynı veritabanı transaction'ında yazılır. Kayıt yazılamazsa değişiklik de geri alınır.
- Yönetici ekleme, yetki kaldırma ve telefon sıfırlama bu kuralın dışındadır (*güncelleme 2026-12-29, #305*). Bu değişiklikler Keycloak'ta yapılıyor ve veritabanıyla aynı transaction'a giremiyor. Kaydı bu yüzden Keycloak'a yazmadan önce, kendi transaction'ında yazıyorum. Kayıt yazılamazsa Keycloak'a hiç gidilmez. Keycloak hata verirse sonucu yeniden okuyup ikinci bir satır (`user.admin_change_failed`) ekliyorum. O satır değişikliğin yapılmadığını ya da sonucun bilinmediğini söyler.
- Sohbet içeriği görüntülemede kayıt, içerik gönderilmeden önce yazılır. Kayıt yazılamazsa içerik gösterilmez.
- Kullanıcı raporunda da sıra aynıdır (#1080). Panel satırları okur, `account`'a kaydı yazdırır, sonra dosyayı verir. Kayıt yazılamazsa dosya inmez. Satır, dosyanın verilmek üzere olduğunu söyler. Bağlantı tam o anda koparsa dosya inmemiş olabilir. Kayıt panelin indirme düğmesini kapsar. Bir yönetici aynı adları üye listesinde de görüyor ve oradan kopyalarsa kaydı olmaz.
- Tabloya yalnızca yeni satır eklenir. Satırı değiştirme ve silme denemesini veritabanı bir tetikleyiciyle (trigger) reddeder. Tabloyu tümden boşaltma (`TRUNCATE`) satır tetikleyicisine takılmadığı için onu da ayrı bir tetikleyici reddeder. İki tetikleyiciyi de `libs/platform`'daki ortak migration yardımcısı açar, böylece hiçbir servis birini unutmaz.
- Kaydı yazan ortak kod `libs/platform` içindedir. Neyin kaydedileceği ise her servisin kendi kararıdır.

### Bir satırda ne var

| Alan | Anlamı |
| --- | --- |
| `id` | Kaydın kimliği. Zamana göre sıralanabilen bir UUID (UUIDv7). |
| `occurred_at` | İşlemin zamanı. Saat dilimli (`timestamptz`), değerini veritabanı verir. |
| `actor_type` | İşlemi kimin yaptığı: `user` (bir kişi) ya da `system` (zamanlanmış iş). |
| `actor_user_id` | İşlemi yapan kişinin bizdeki kimliği, token'daki `uid`. `system` işlemlerinde boş. |
| `actor_roles` | İşlem anında kişinin token'daki rolleri, ör. `admin`, `moderator` (`contracts/openapi/README.md`). |
| `action` | Ne yapıldığı, ör. `model.price_created`, `model.deactivated`, `conversation.content_viewed`. |
| `target_type`, `target_id` | İşlemin neye yapıldığı, ör. `model` ve modelin kimliği. |
| `before`, `after` | Değişen alanların önceki ve sonraki değerleri (JSON). Yeni kayıtta `before`, silmede `after` boştur. |
| `trace_id` | İsteğin izleme kimliği. |

`before` ve `after` alanlarına her servis yalnızca kendi seçtiği alanları yazar, satırın tamamını kopyalamaz. Serbest metin alanlarının (ör. elle verilen kredinin notu) değeri yazılmaz, yalnızca değiştiği yazılır. Üyeyi engelleme nedeni serbest metin değil, sabit bir listeden seçiliyor. Bu yüzden onun değeri kayda yazılıyor (*güncelleme 2026-12-27, #974*). Kayda mesaj içeriği, sohbet başlığı, e-posta, parola, token ya da anahtar hiçbir zaman yazılmaz.

### Nasıl okunur
Her servis kendi kayıtlarını adında servisin geçtiği bir uçtan verir, ör. `GET /v1/admin/model/audit-logs` (14 Aralık 2026'da düzelttim). Önce bütün servisler için aynı adresi yazmıştım. Traefik isteği adrese bakarak dağıttığı için aynı adres iki servise birden gidemezdi. Uç kayıtları `(occurred_at, id)` sırasıyla, imleçli sayfalamayla döner. Admin panel servislerden gelen listeleri zamana göre birleştirerek gösterir. Veritabanları arasındaki küçük saat farkları bu birleştirmede kabul edilebilir. *Güncelleme (2026-12-20):* Listeleri birleştirmekten vazgeçtim, panelde her servisin kaydı ayrı bir sekmede duruyor. Birleşik listede sayfa sayfa gezmek için iki servisin imlecini birlikte taşımak gerekiyordu ve biri cevap vermeyince liste sessizce eksik kalıyordu (#504). Bu uçlar admin panel yazılırken (Faz 4) sözleşmelere eklenecek.

Doğrudan Keycloak'ın yönetim ekranında ya da sunucudaki betikle yapılan işlemler bu kararın dışındadır. *Güncelleme (2026-12-29):* Önce bunları Keycloak'ın kendi olay kaydının tuttuğunu yazmıştım. Realm dosyasında o kaydı açan bir ayar yok. Sunucuyu hazırlarken açacağım (#998). *Güncelleme (2026-12-31):* Kaydı realm dosyasında açtım (#1110). Değişikliğin ayrıntısı da yazılıyor ve kayıt 20 gün sonra siliniyor. Dosya yalnızca realm ilk kez yüklenirken okunduğu için daha önce yüklenmiş realm'de kaydı `keycloak_admin.py update-settings` komutu açıyor (#1111). Panelden verilen ve kaldırılan yönetici yetkisi artık `account`'un kaydında duruyor.

## Sonuçlar
- Artı: hiçbir değişiklik kayıtsız kalmaz, çünkü kayıt ile değişiklik birlikte yazılır.
- Artı: "her servis yalnızca kendi veritabanına erişir" kuralı bozulmaz, yeni servis gerekmez.
- Eksi: kayıtlar servislere dağılır. Bütün kayıtları tek listede görmek için admin panelin birkaç servise sorması gerekir.
- Eksi: servisin veritabanı kullanıcısı tablonun sahibi olduğu için tetikleyicileri kapatabilir. Tetikleyiciler yanlışlıkla yapılan değişikliğe karşı korur, kasıtlı bir müdahaleye karşı korumaz. *Güncelleme (2026-12-30):* Servisler artık tablonun sahibi olmayan ikinci bir kullanıcıyla bağlanıyor, ör. `chat_app` (#369). Bu kullanıcı denetim kaydını yalnızca okuyor ve ona satır ekliyor. Tetikleyicileri kapatamıyor, kaydın kimliğini ve tarihini de seçemiyor. Sahip kullanıcıyı yalnızca `migrate` adımları kullanıyor.
- Eksi: ele geçirilen bir servis denetim kaydına sahte satır ekleyebilir ve kendi iş verisini değiştirebilir. Var olan kaydı ise bozamaz. Sunucuya ya da `.env`'e ulaşan biri iki kullanıcının parolasını da okur.

## Kişisel veri ve açık soru
Kayıtlarda kişiler yalnızca kimlikleriyle geçiyor. Ama `account` bu kimlikleri bir kişiyle eşleştirebildiği için bu kimlikler de kişisel veri sayılıyor. Çalışma kurallarına göre kişisel veri tutan her tablonun `user.deleted` işleyicisi olmalı.

Denetim kaydı bu kurala bilinçli ve geçici bir istisnadır. Kayıtlar kaç yıl saklanacak ve hesap silinince o kişinin kimliği kayıtta kalabilir mi, KVKK danışmanına soracağım (#19). Cevap gelene kadar kayıtlar silinmez ve `user.deleted` olayında kayıt tablosuna dokunulmaz. Cevaba göre bu bölümü güncelleyeceğim.

## Ne zaman yeniden değerlendirilir
- Admin panelde bütün servislerin kayıtlarını birleştirmek yavaşlar ya da zorlaşır.
- Yasal bir zorunluluk, kayıtların merkezi ve ayrı korunan bir yerde tutulmasını ister.
