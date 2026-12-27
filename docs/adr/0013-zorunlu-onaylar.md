# 0013 — Zorunlu onaylar token'da taşınır

Durum: Kabul edildi, onay listesi danışman teyidine kadar geçici · Tarih: 2026-12-14

## Bağlam
Kullanıcı sohbete başlamadan önce kullanıcı sözleşmesini kabul etmeli ve aydınlatma metnini görmüş olmalı. Bunu yalnızca arayüz kontrol ederse API'yi doğrudan çağıran biri onay vermeden sohbet edebilir. Sunucu da bakmalı.

Onayların kaydı `account`'ta, cevabı üreten servis `chat`. `chat`, kullanıcının neyi onayladığını bir yerden öğrenmek zorunda.

## Karar

### Onay bilgisi token'la gelir
`account` onayı kaydedince kullanıcının zorunlu onaylarını Keycloak'ta `consents` özelliğine yazar. Keycloak bunu token'a ekler. `uid` ve `wids` de aynı yolla taşınıyor (ADR 0004).

Token'da metnin türü ve sürümü birlikte durur:

```json
"consents": ["terms:v1", "privacy_notice:v1"]
```

Servis kendi ayarındaki listeye (`REQUIRED_CONSENTS`) bakar. Listedekilerden biri token'da yoksa isteği `403 consent_required` ile reddeder. Örneğin sözleşmenin yeni sürümü `v2` olunca ayar `terms:v2` olur. Ayşe'nin token'ında `terms:v1` yazdığı için bir sonraki mesajı reddedilir ve onay ekranı açılır. Eski token'ların bitmesini beklemem gerekmez.

Ayarın varsayılan değeri yoktur. Unutulursa servis açılmaz, denetim sessizce kapanmaz. Bütün servisler aynı değeri okur.

### Onaylar kayıt formunda sorulur
15 Aralık 2026'da ekledim (#286). Önce her yeni üye, kayıttan sonra ayrı bir onay sayfası görüyordu. Alışılmış olan, kutuların kayıt formunda düğmenin hemen üstünde durmasıdır.

Kullanıcı sözleşmesi, aydınlatma metni ve ürünü geliştirme izni artık kayıt formundadır. Form Keycloak'ta olduğu için seçimler önce Keycloak'ta durur (`signup_terms`, `signup_privacy_notice`, `signup_product_improvement`). Her değer, gösterilen metnin sürümüdür. Kullanıcı ilk kez girince `account` bunları okur ve `tbl_consents`'e yazar. Kanıt kaydı yine yalnızca `account`'tadır.

- `account` forma yalnızca kullanıcının hiç kararı yokken bakar. Yoksa sonradan geri alınan bir izin her girişte geri gelirdi.
- Formdaki sürüm güncel değilse o onay sayılmaz ve kullanıcı onay ekranını görür.
- Kullanıcı e-postasını formdan sonra doğrular (#329). `account` onayı ilk girişte yazdığı için kayıttaki zaman, kutunun işaretlendiği andan bir gün kadar geç olabilir.
- İşaretlenmeyen isteğe bağlı kutu kaydedilmez. Kampanya izni formda sorulmaz, "İzinlerim" ekranından verilir.
- Onay ekranı yedek olarak kalır. Metnin yeni sürümü çıkınca eski kullanıcılar onu görür.

Keycloak'ın kendi "zorunlu alan" ayarını kullanamadım, çünkü işaretlenmiş kutuyu da boş sayıyor. Onun yerine alanın en az bir değer taşımasını istiyorum. Keycloak'ın her girişte profili denetleyen adımını da (`VERIFY_PROFILE`) kapattım. Açık kalsaydı kutuları hiç görmemiş eski kullanıcılar girişte durdurulurdu.

### Yalnızca yeni cevap üreten uçlar onay ister
Sohbet açma, mesaj gönderme ve yeniden üretme onay ister. Görsel üretme ucu gelince o da isteyecek.

Profil, onay ve hesap silme uçları onaysız çalışır. Yeni metni kabul etmeyen kullanıcı hesabını silebilmelidir. Eski sohbetlerini okumak, silmek ve akan cevabı durdurmak da onaysız çalışır, çünkü bunlar kullanıcının kendi verisi üzerindeki haklarıdır.

### Onay verince token hemen yenilenir
1. Arayüz kararların hepsini tek istekle `POST /v1/me/consents`'e gönderir. Ayrı isteklerle gönderseydi iki istek Keycloak'taki listeyi aynı anda değiştirip birbirini ezebilirdi.
2. `account` satırları tek transaction'da yazar, sonra Keycloak'ı günceller.
3. Arayüzün sunucusu token'ı yeniler. Kullanıcı yeniden giriş yapmaz.

Keycloak'a yazılamazsa onay kaydı kalır ve istek `503` alır. Arayüz `POST /v1/me`'yi çağırır. Bu uç token'daki onaylarla tablodakileri karşılaştırır ve farklıysa Keycloak'ı yeniden günceller.

Kullanıcı `consents` özelliğini kendisi göremez ve değiştiremez. Bu kural `uid` ve `wids` için de var.

### Hangi onaylar var

| Tür | Zorunlu mu | Kullanıcı ne der |
| --- | --- | --- |
| `terms` | evet | "Kullanıcı sözleşmesini kabul ediyorum." |
| `privacy_notice` | evet | "Aydınlatma metnini okudum ve anladım." Bu bir izin değil, bilgilendirildiğinin kaydıdır. |
| `product_improvement` | hayır | "Mesajlarımın ürünü geliştirmek için kullanılmasına izin veriyorum." |
| `marketing` | hayır | "Kampanya e-postaları almak istiyorum." |
| `cross_border_transfer` | şimdilik sorulmaz | Aşağıya bkz. |

Her metnin kendi kutusu vardır ve hiçbiri işaretli gelmez. Kişisel Verileri Koruma Kurulu'nun 18 Şubat 2026 tarihli ilke kararı (2026/347), aydınlatma ile açık rızanın tek kutuda toplanmasını yasaklıyor. İşlem rızaya dayanmıyorsa rıza sorulmamasını da istiyor. Kararın resmi metnine ulaşamadım, hukuk bürolarının özetlerinden okudum.

Yurt dışına aktarımı bu yüzden sormuyorum. Her mesaj yurt dışındaki bir modele gidiyor. Kullanıcı "hayır" dese bile ürün başka türlü çalışamaz, yani gerçek bir seçenek sunmuş olmam. Aktarımı aydınlatma metninde açıkça yazacağım. Hukuki dayanağını danışman söyleyecek (#19). Tür sözleşmede kalıyor, gerekirse ayardan açılır.

Benzer ürünlerde de şartlar ürünü kullanmanın koşulu. ChatGPT ve Claude'un şartları, hizmeti kullananın onları kabul etmiş sayıldığını söylüyor. Bir kullanıcının açtığı hata kaydına göre Claude'un sunucusu, yeni şartları kabul etmeyen kullanıcının isteğini reddediyor. Benim seçtiğim yol da bu.

### Metinler
Metinler `apps/web/legal/<tür>/<sürüm>.md` dosyalarında durur. Yayımlanmış bir dosya değiştirilmez ve silinmez, değişiklik yeni bir sürüm dosyasıdır. Kullanıcının hangi metni onayladığı yıllar sonra da gösterilebilir.

Nihai metinler gelene kadar `v1` taslaktır ve ekranda öyle yazar. Nihai metin `v2` olur. O zaman test sırasında verilmiş onaylar geçersiz kalır ve herkese yeniden sorulur.

## Danışman başka bir şey derse

| Ne değişir | Nereye dokunacağım |
| --- | --- |
| Bir onay zorunlu ya da isteğe bağlı olur | `REQUIRED_CONSENTS` ve `OPTIONAL_CONSENTS` ayarları |
| Yurt dışı aktarım için onay gerekir | Aynı ayarlara `cross_border_transfer` eklerim, metnini yazarım |
| Metin değişir | Yeni sürüm dosyası eklerim, ayardaki ve kayıt formundaki sürümü artırırım (`infra/README.md`) |
| Kutunun yanındaki cümle değişir | Onay ekranı (#194) ve Keycloak temasının metinleri |
| Onaysız kullanılabilen uçlar değişir | Ucun onay denetimi (#195) ve `contracts/openapi/README.md` |

`OPTIONAL_CONSENTS` ayarını yalnızca `account` okur.

## Değerlendirdiğim diğer yollar
- **Her mesajda `account`'a sormak.** Onay anında etkili olurdu, ama her mesaj bir ağ çağrısı daha beklerdi ve `account` çökünce kimse yazamazdı. Zorunlu onay geri alınamadığı için token'ın birkaç dakika eski kalmasının bir zararı da yok.
- **Olayla her serviste kopya tutmak.** Her servise bir tablo ve bir dinleyici eklerdi. Onay veren kullanıcı olayın ulaşmasını beklerdi.
- **Token'a yalnızca "onayladı" bilgisini yazmak.** Metnin sürümü değişince bütün kullanıcıların Keycloak kaydını tek tek güncellemem gerekirdi.

## Sonuçlar
- Artı: Servisler denetimi kendileri yapıyor, `account` kapalıyken sohbet devam ediyor.
- Artı: Danışmanın cevabı çoğunlukla tek bir ayar değişikliği.
- Eksi: Ayardaki sürüm değişince bütün servisler yeniden başlamalı. Arada birkaç saniye farklı sürümlere bakabilirler.
- Eksi: Token biraz büyüyor. Oturum çerezinin sınırı 4 KB ve bugün yaklaşık 3 KB dolu (ADR 0012). İki onay 100 karakterden az ekliyor, ama token'a yeni bilgi koymadan önce buna bakmalıyım.
- Misafirin ücretsiz mesajı bu kararın dışında. Misafir onay ekranı görmüyor. Ona ne gösterileceğine Faz 5'te karar vereceğim (#19).
