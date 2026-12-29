# 0012 — Arayüzde giriş: token'lar arayüzün sunucusunda kalır

Durum: Kabul edildi · Tarih: 2026-12-12

## Bağlam
Kullanıcının kimliği Keycloak'ta (ADR 0004) ve servisler her istekte bir erişim token'ı istiyor (`contracts/openapi/README.md`, 2. bölüm). Kullanıcının nerede giriş yapacağı, token'ın nerede duracağı ve kimin yenileyeceği hiçbir belgede yazmıyordu.

Token'ı tarayıcıdaki JavaScript tutarsa, sayfaya sızan kötü bir kod onu okuyup başka bir yerden kullanabilir. Sohbet ekranı modelden gelen metni göstereceği için bu tehlikeyi ciddiye alıyorum.

## Karar

### Kullanıcı Keycloak'ın sayfasında giriş yapar
Arayüz kullanıcıyı Keycloak'a yollar, kullanıcı girişten sonra geri döner. Parola bizim kodumuza hiç uğramaz. Kayıt, parola sıfırlama ve yanlış parolada kilitleme hazır gelir. Sayfa Türkçe. Logomuzu ve renklerimizi taşıyan temayı dışarıdan ilk kullanıcıyı almadan önce yazacağım.

### Token'ları Next.js'in sunucusu tutar
Bu düzenin adı BFF (backend for frontend). Tarayıcı servislere doğrudan değil, arayüzün sunucusu üzerinden ulaşır.

1. Kullanıcı Keycloak'tan tek kullanımlık bir kodla `/auth/callback` adresine döner.
2. Sunucu bu kodu token'a çevirir ve `POST /v1/me`'yi çağırır.
3. Sunucu token'ı yeniler, çünkü `uid` ve `wids` ilk token'da yoktur.
4. Erişim ve yenileme token'ları şifrelenip `httpOnly` bir çereze yazılır. Tarayıcıdaki JavaScript bu çerezi okuyamaz, okusa da içini açamaz.

Kimlik token'ını (ID token) saklamıyorum. Üçü birlikte bir çerezin sınırı olan 4 KB'ı aşıyor, ikisi yaklaşık 3 KB tutuyor.

### Güvenlik kuralları
- `codit-web` istemcisinin bir sırrı var ve yalnızca arayüzün sunucusu biliyor. Çalınan bir yenileme token'ı bu sır olmadan işe yaramaz. PKCE de açık kalıyor.
- Keycloak kullanıcıyı yalnızca `/auth/callback` adresine geri yollar.
- Giriş sırasında üretilen `state`, `nonce` ve PKCE değeri ayrı, kısa ömürlü ve şifreli bir çerezde durur, dönüşte silinir.
- Çerezler `SameSite=Lax` olur. Canlıda `Secure` ve `__Host-` öneki de eklenir.
- Çıkış yalnızca `POST` ile yapılır ve isteğin bizim sayfamızdan geldiğine bakılır.
- Girişten sonra gidilecek adres yalnızca site içinden olabilir.
- Yerelde arayüzün adresi hep `http://localhost:3000`. Keycloak `127.0.0.1`'de ve tarayıcı çerezleri porta göre ayırmıyor. Aynı adı kullansalardı çerezleri ortak olurdu.

### Oturum süresi
Kullanıcı 7 gün hiç gelmezse ya da girişinin üzerinden 30 gün geçerse yeniden giriş yapar. Keycloak'ın varsayılanı 30 dakikaydı, sohbet ürünü için çok kısa. Erişim token'ının ömrü 5 dakika olarak kalıyor.

### Token yenileme
Süresi dolmak üzere olan token'ı Next.js'in `proxy.ts` dosyası sayfa açılmadan önce yeniler. Oturumu yalnızca Keycloak `invalid_grant` derse silerim. Keycloak'a ulaşılamazsa oturum durur, kullanıcı dışarı atılmaz.

Keycloak yenileme token'ını her kullanımda geçersiz kılabiliyor (`revokeRefreshToken`). Bunu kapalı tutuyorum. Açık olsaydı iki sekme aynı anda yenilediğinde biri geçersiz token'la kalırdı ve kullanıcı dışarı atılabilirdi.

### Devre kesici istisnası
Kurallarımız her senkron çağrıda zaman aşımı, en fazla 2 tekrar ve devre kesici istiyor. Arayüzün sunucusunda devre kesici olmayacak. Traefik çalışmayan servise zaten istek göndermiyor. Tekrar yalnızca `GET` istekleri, `POST /v1/me` ve `DELETE /v1/me` için geçerli. Giriş kodunun token'a çevrilmesi tekrarlanmaz, çünkü kod tek kullanımlıktır.

### Yönetim paneli (2026-12-14)
Yönetim paneli ayrı bir uygulama ve aynı düzenle giriş yapıyor. Keycloak'ta kendi istemcisi (`codit-admin`), kendi sırrı ve kendi çerezleri var. Kullanıcı arayüzünden dört farkı var:

- **Her girişte parola sorar.** Keycloak oturumu iki uygulamada ortak. Sormasaydı siteye girmiş bir admin panele parolasız geçerdi. Panel parolayı `prompt=login` ile istiyor. Bu değer adresten silinebildiği için dönüşte `auth_time`'a, yani parolanın o giriş başladıktan sonra girildiğine de bakıyor. Sunucuların saati biraz farklı olabilir diye 30 saniyelik bir pay var. 29 Aralık'tan beri panelin Keycloak'taki akışında çerez adımı yok, bu yüzden `prompt` silinse de parola sorulur.
- **Oturumu kısa.** Panel 1 saat boş kalınca ya da 12 saat sonra kapanır.
- **Admin rolü yalnızca panelin token'ında yazar.** Sitenin sunucusu her adresi servislere iletiyor, servisler de yalnızca role bakıyor. Rol sitenin token'ında da dursaydı admin uçlarına 30 günlük site oturumuyla, parola sorulmadan ulaşılırdı. Sohbet sayfasına sızan bir JavaScript de aynı yetkiyi alırdı.
- **Rolü olmayan kullanıcı girişi tamamlar ama yalnızca yetkisi olmadığını söyleyen ekranı görür.** Her sayfa role sunucuda kendisi bakıyor.

### Yöneticinin iki adımlı girişi (2026-12-29)
Panele giren yönetici paroladan sonra telefonundaki doğrulama uygulamasının kodunu da girer. İlk girişinde telefonunu tanıtır. Site üyelerinin girişi değişmedi.

Keycloak'ın hazır akışları yetmedi. Onlarla kodu atlatan üç yol buldum:

- Parola sıfırlama bağlantısı, yöneticinin e-postasına ulaşan birine yeni telefon ekletiyordu.
- Açık bir site oturumu, kod sormadan ikinci bir telefon ekletiyordu.
- Telefon ekleme isteğiyle başlatılan bir giriş parola sıfırlamaya çevrilince yine kod sorulmuyordu.

Bu yüzden realm dosyasına kendi akışlarımı yazdım. Panel her girişte parolayı ve kodu sorar. Telefonu olan kişi yeni telefon eklerken ve parolasını sıfırlarken de kodunu girer.

Servisler giriş sayfasına güvenmez. Token'ın `acr` alanında `mfa` yazmıyorsa yönetici uçları `401 second_factor_required` döner. Adresteki kademeyi değiştirip kodu atlayan kişinin token'ında `password` yazar.

Telefonunu kaybeden yöneticinin telefonunu sunucuda bir komut siler. Komut parolayı da siler ve oturumları kapatır. Yönetici e-postasından yeni parola koyar, sonra yeni telefonunu tanıtır. Kurtarma kodu vermiyorum, çünkü denediğimde kod sayfası yalnızca parolayla açılıyordu. Panelin en az iki yöneticisi olmalı.

Bilinen sınırlar:

- Telefonunu hiç tanıtmamış bir yöneticide parolayı bilen ilk kişi kendi telefonunu tanıtabilir. Panel internete açılmadan her yönetici telefonunu tanıtmış olmalı.
- Keycloak'ın kendi yönetim ekranı yalnızca parolayla açılıyor. Bu ekran internete açılmamalı (#326).
- Aynı tarayıcıda siteye başka bir hesapla girilmişse panel önce siteden çıkılmasını ister. İki uygulama aynı Keycloak oturumunu kullanıyor.

### Yönetici eklemek ve yetki kaldırmak (2026-12-29)
Yönetici, başka bir üyeyi panelden yönetici yapabilir, bir yöneticinin yetkisini kaldırabilir ve telefonunu sıfırlayabilir (#305).

**Rolü `account` yazar ve rol yalnızca Keycloak'ta durur.** Bugünkü `manage-users` yetkisi rol vermeye ve almaya yetiyor, ama yöneticileri listelemeye yetmiyor. Bunun için `account-service` istemcisine Keycloak'ın `view-realm` yetkisini ekliyorum. Bu yetki realm'in ayarlarını da okutuyor. Geçici bir Keycloak'ta denediğimde e-posta sunucusunun parolası ve özel anahtarlar görünmedi, ayarlar değiştirilemedi.

İki yolu eledim:

- **Yönetici listesini `account`'un veritabanında tutmak.** Rol iki yerde durur ve zamanla birbirinden ayrılırdı. Keycloak'tan elle eklenen yönetici de listede görünmezdi.
- **Keycloak'ta bir yönetici grubu açmak.** `view-realm` gerekmezdi, denediğimde çalıştı. Ama rolü grupsuz almış bir yönetici listede görünmezdi. Güvenlik için bakılan bir listenin eksik olmasını istemiyorum.

**Yeni yönetici yeni bir parola koyar.** Kişi siteye üye olmalı ve e-postasını doğrulamış olmalı. Rol verilmeden önce parolası, oturumları ve telefonları silinir. Silmeseydim eski parolasını bilen biri ondan önce panele girip kendi telefonunu tanıtabilirdi. Sıra önemli: önce parola, sonra oturumlar, sonra telefonlar, en son rol. İşlem yarıda kalırsa kişi yönetici olmaz ve parolasını e-postasıyla yeniler. Telefon sıfırlama da ilk üç adımı aynı sırayla yapar.

**En az bir yönetici hep kalır.** Kimse kendi yetkisini kaldıramaz. Yönetici işlemleri birbirini bekletmez, aynı anda yalnızca biri yürür ve ikincisi reddedilir. Her işlem, isteği yapanın hâlâ yönetici olduğuna token'dan değil Keycloak'tan bakar. Bu yüzden iki yönetici birbirini aynı anda kaldırsa da biri kalır. Yetkisi kaldırılan kişi elindeki token'la kendini geri ekleyemez. Yönetici, yetkisi kaldırılmadan engellenemez. Son yönetici hesabını silemez.

Bilinen sınırlar:

- Yetkisi kaldırılan kişinin elindeki token diğer yönetici uçlarında en fazla 5 dakika daha geçer.
- Keycloak cevap vermezken üye engellenebilir ve hesap silinebilir. O sırada kişinin yönetici olup olmadığına bakılamaz. Hiç yönetici kalmazsa sunucudaki `keycloak_admin.py grant-admin` komutu yeni bir yönetici açar. İlk yönetici de bu komutla açılır.

### Çıkış
Panelden çıkmak Keycloak oturumunu da kapatır, site en geç 5 dakika içinde çıkış yapmış olur. Tersi de aynı. Yalnızca paneli kapatabilirdim, ama ortak kullanılan bir bilgisayarda çıkış yaptığını sanan admin'in site oturumu açık kalırdı.

## Değerlendirdiğim diğer yollar
- **Kendi giriş formumuz.** Parolayı bizim almamız gerekirdi. Google ile giriş ve iki adımlı doğrulama da zorlaşırdı.
- **Token'ı tarayıcıda tutmak.** Daha az kod olurdu, ama sızan bir JavaScript token'ı okuyabilirdi. Traefik'te CORS ayarı da gerekirdi.
- **Oturumu Redis'te tutmak.** Çerez boyutu sorun olmazdı ve çıkış anında etkili olurdu. Şimdilik ikisine de ihtiyacım yok, arayüzü Redis'e bağlamak istemedim.
- **Auth.js ve Better Auth.** Auth.js'in yeni sürümü hâlâ beta ve token yenilemeyi hazır sunmuyor. Better Auth kendi kullanıcı sistemini getiriyor. Onların yerine yalnızca OpenID Connect konuşan `openid-client`'ı ve çerezi şifreleyen `iron-session`'ı kullanacağım.

## Sonuçlar
- Artı: Token tarayıcıdaki koda hiç çıkmıyor, CORS ayarı gerekmiyor.
- Artı: Yeni bir altyapı parçası gelmiyor.
- Eksi: Her istek arayüzün sunucusundan geçiyor. Akan cevabı da biriktirmeden iletmesi gerekecek.
- Eksi: Traefik bütün kullanıcıları arayüzün IP'sinden görecek. IP başına hız sınırı ve misafirin deneme hakkı IP'ye bakıyor. Gerçek IP'nin nasıl taşınacağını en geç Faz 5'teki misafir denemesinden önce çözeceğim.
- Eksi: Çıkıştan önce çalınmış bir erişim token'ı en fazla 5 dakika daha geçerli kalır. Yenileme token'ı çıkışta hemen geçersiz olur.

## Denediklerim
Geçici bir Keycloak'ta bu realm dosyasıyla giriş akışını baştan sona denedim.

- Giriş sayfası Türkçe açıldı ve giriş `/auth/callback` adresine döndü.
- Sır olmadan kod token'a çevrilmedi, token da yenilenmedi (`401`).
- Başka bir dönüş adresi ve PKCE'siz istek reddedildi.
- Yenileme token'ının ömrü 7 gün geldi. Aynı token'la art arda iki yenileme de çalıştı.
- Çıkıştan sonra yenileme `invalid_grant` aldı.

Panelin istemcisini yerelde gateway ile denedim. Admin uçları aynı admin'e panelin token'ıyla `200`, sitenin token'ıyla `403` döndü. Normal kullanıcı ikisinde de `403` aldı. Geçici bir Keycloak'ta panelden çıkınca sitenin token'ı yenilenmedi, parola sorulunca ise site oturumu açık kaldı.

## Ne zaman yeniden değerlendirilir
- Kurumsal sürümde. Kullanıcı çok sayıda çalışma alanına üye olursa `wids` listesi uzar ve çerez sınıra yaklaşır. O zaman oturumu Redis'e taşımayı düşüneceğim.
- Çıkışın bütün cihazlarda anında etkili olması istendiğinde.
