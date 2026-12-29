# web

Kullanıcının gördüğü arayüz. Next.js, TypeScript ve Tailwind ile yazılıyor. Düğme gibi ortak parçalar `packages/ui` paketinden, oturum, Keycloak ve gateway ile konuşan ortak sunucu kodu `packages/bff` paketinden geliyor.

Şu an kullanıcı üye olurken sözleşmeyi ve aydınlatma metnini onaylıyor, giriş yapıyor, mesaj yazıyor, isterse modeli kendisi seçiyor, cevabı akarken görüyor, isterse durduruyor, yeniden üretiyor ya da beğeniyor ve eski sohbetlerine kenar çubuğundan dönüyor. İsteğe bağlı izinlerini sonradan değiştirebiliyor, hesabını da kendisi silebiliyor.

## Çalıştırmak

Node.js 26 gerekir. Ayarlar kökteki `.env` dosyasından okunur: `WEB_URL`, `GATEWAY_URL`, `WEB_SESSION_SECRET`, `KEYCLOAK_ISSUER` ve `KEYCLOAK_WEB_CLIENT_SECRET`. Örnekleri `.env.example`'da. Giriş için Keycloak, gateway ve `account` da açık olmalı (`docker compose --profile "*" up -d --build --wait`).

Repo kökünde:

```
npm ci         # paketleri kurar
npm run dev    # http://localhost:3000 adresinde açar, dosya değişince sayfa kendiliğinden yenilenir
```

Adres olarak her zaman `localhost` kullan. Keycloak `127.0.0.1` adresinde çalışıyor ve tarayıcı çerezleri porta göre ayırmıyor. Arayüz de `127.0.0.1`'den açılsaydı ikisi aynı çerezleri paylaşırdı.

## Üye olmadan yazma

Misafirin yazması açıksa ve `.env`'de `TURNSTILE_SITE_KEY` varsa giriş yapmamış ziyaretçi doğrudan sohbet ekranını görür. Ayar `account`'un veritabanında duruyor, site onu `GET /v1/signup-options` ile okuyor (`lib/signup-options.ts`). Ayar kapalıysa ya da 1,5 saniyede okunamazsa giriş sayfası açılır. Kararların gerekçesi ADR 0014'te.

1. Ziyaretçi ilk mesajını gönderince tarayıcı Cloudflare Turnstile'ın bot denetiminden bir cevap alır (`lib/human-check.ts`). Çoğu ziyaretçi bunu fark etmez.
2. Bu cevap `/auth/trial/start` adresine gider. Orada `account`'ta bir deneme oturumu açılır. Dönen misafir token'ı şifreli bir çereze yazılır, sayfadaki kod onu görmez.
3. Mesaj `/api/v1/trial/` adresine gider, token'ı sunucu ekler. Cevap üyelerdeki gibi akar.
4. Sayfa yenilenince sunucu misafirin son sohbetini okur ve ekrana geri getirir.
5. "Sohbeti temizle" yalnızca misafir çerezini siler. Cihaz kimliği ayrı bir çerezde kalır, günlük hak bu yüzden yenilenmez.

### Üye olunca sohbetin hesaba geçmesi

1. Aynı gün ikinci mesaj geri döner ve üyelik penceresi açılır. Kullanıcı "Üye ol"a basınca mesajı `sessionStorage`'a yazılır, mesajın kimliği girişle birlikte gider (`lib/draft.ts`).
2. Girişten dönünce ana sayfa `/auth/trial/claim` adresine istek yollar. Sohbet hesaba geçer, misafir çerezi silinir.
3. Sohbetin sayfası açılır ve bekleyen mesaj kendiliğinden gönderilir. Sohbet bağlanamazsa mesaj gönderilmez, kullanıcı yeniden deneyebilir.
4. Kullanıcı girişe yarım kalan bir mesajla gelmediyse sohbeti yazan kişi o olmayabilir. Ona "Bu tarayıcıdaki sohbet senin mi?" diye sorulur. "Benim değil" derse sohbet bu tarayıcıdan kaldırılır.

## Giriş nasıl çalışıyor

1. Kullanıcı "Giriş yap"a basar. `/auth/login` rastgele üç değer üretir, onları şifreli ve kısa ömürlü bir çereze yazar ve kullanıcıyı Keycloak'a yollar.
2. Kullanıcı Keycloak'ın sayfasında giriş yapar. Keycloak onu tek kullanımlık bir kodla `/auth/callback` adresine geri yollar.
3. `/auth/callback` dönen değerleri çerezdekilerle karşılaştırır. Tutuyorsa kodu token'a çevirir ve token'ları şifreli oturum çerezine yazar.
4. Aynı yerde `account`'a `POST /v1/me` isteği gider. İlk girişte profil bu çağrıyla açılır ve kullanıcının kimlikleri Keycloak'a yazılır. Eldeki token'da bu kimlikler olmadığı için hemen yeni bir token alınır.
5. Token 5 dakika yaşar. Bitmesine 1 dakikadan az kalmışsa `proxy.ts`, sayfa açılmadan ya da `/api/` isteği iletilmeden onu yeniler.
6. "Çıkış yap" `/auth/logout` adresine gider. Keycloak'taki oturum kapanır, çerez silinir.

Üç değerin işi şöyle: `state` dönüşün bu tarayıcıda başlayan girişe ait olduğunu, `nonce` kimlik token'ının bu giriş için üretildiğini, PKCE de kodu ancak girişi başlatanın kullanabileceğini gösterir. Kararların gerekçesi ADR 0012'de.

Bir parça çalışmazsa kullanıcı girişini kaybetmez. `account` kapalıysa istek en fazla iki kez tekrarlanır, yine olmazsa ekranda "Tekrar dene" düğmesi çıkar. Oturum yalnızca Keycloak bittiğini söylediğinde silinir.

## Onay ekranı

Yeni üye onaylarını kayıt formunda verir (ADR 0013), bu ekranı görmez. Ekran, zorunlu bir onayı eksik olan kullanıcı içindir. Örneğin metnin yeni sürümü yayımlanmıştır.

1. Sayfa açılırken `account`'un `consents_required` cevabına bakılır. Doluysa kullanıcı sohbet yerine onay ekranını görür.
2. Her metnin kendi kutusu var ve hiçbiri işaretli gelmez. Daha önce karar verilmiş isteğe bağlı izin yeniden sorulmaz, boş bırakılan izin "hayır" olarak kaydedilir.
3. Ekran düz bir HTML formu. Zorunlu kutu boşsa uyarıyı tarayıcı verir. Form `/auth/consents` adresine gider.
4. Orada kararların hepsi tek istekte `account`'a kaydedilir, sonra token yenilenir. Kayıt başarısız olursa ekran hatayla yeniden açılır.

Onayı sunucu da denetler. `chat` bir soruyu `403 consent_required` ile geri çevirirse tarayıcı `/auth/renew` adresine gider. Orada profil yeniden okunur ve token yenilenir. Onay verilmiş ama token eski kalmışsa soru aynı anahtarla bir kez daha gönderilir, kullanıcı bir şey fark etmez. Onay gerçekten eksikse sayfa yenilenir ve onay ekranı açılır. Keycloak oturumu kapanmışsa, örneğin kullanıcı panelden çıkmışsa, site oturumu da silinir ve kullanıcıdan yeniden giriş yapması istenir.

Metinler `legal/<tür>/<sürüm>.md` dosyalarında, kullanıcı onları `/yasal/...` adreslerinde giriş yapmadan da okuyabilir. Yayımlanmış dosyayı değiştirmem. Metin değişince yeni sürüm dosyasını ekler ve `compose.yaml`'daki `REQUIRED_CONSENTS` ya da `OPTIONAL_CONSENTS` ayarında sürümü artırırım. Kayıt formunu da güncellerim (`infra/README.md`, "Kayıt formundaki onay kutuları"). Dosyası olmayan bir sürüm sorulursa kullanıcı okuyamadığı metni onaylamasın diye ekran açılmaz. Şimdiki `v1` metinleri taslak (ADR 0013).

## İzinler ekranı

1. Kullanıcı kenar çubuğunda adına basıp "İzinlerim"i seçer. `/hesap/izinler` sayfası açılır ve kararları `account`'un `GET /v1/me/consents` ucundan okur.
2. İsteğe bağlı her iznin tek düğmesi var. İzin verilmişse düğmede "İzni geri al", verilmemişse "İzin ver" yazar. Son kararın tarihi de görünür.
3. Düğme, onay ekranı gibi `/auth/consents` adresine gider. Adresin sonundaki `?ekran=izinler`, kayıttan sonra bu ekrana dönülmesini sağlar. Dönülecek adresi oradan okumuyorum, yalnızca bu tek değeri tanıyorum.
4. Sayfa değiştirilen iznin yanında açılır. Yoksa klavyeyle gezen kullanıcı her değişiklikten sonra en baştan başlardı.
5. Zorunlu onayların düğmesi yoktur. Onları geri almak için hesabın silinmesi gerektiği yazar.

Verilmiş bir onayın bağlantısı, kullanıcının onayladığı sürümü açar. Metin sonradan değiştiyse ekranda yazar. Yeni izin her zaman güncel sürüme verilir.

Zorunlu onayı eksik olan kullanıcı da bu adresi açabilir, çünkü izin her zaman geri alınabilmeli.

## Hesap silme

1. Kullanıcı kenar çubuğunda adına basıp "Hesabımı sil"i seçer. Onay vermemiş kullanıcı aynı bağlantıyı onay ekranında bulur. İkisi de `/hesap/sil` sayfasını açar.
2. Ekran ne silineceğini söyler. Düğmesi `/auth/delete-account` adresine gider, orası da `account`'a `DELETE /v1/me` isteği yollar.
3. `account` parolanın son 5 dakikada girilmediğini görürse `401 reauth_required` döner. O zaman kullanıcı `prompt=login` ile Keycloak'a gider. Bu değer, oturumu açık olan kullanıcıya da parola sordurur.
4. Dönüşte silme ekranı yeniden açılır ve kullanıcı düğmeye bir kez daha basar. Parola girmek hesabı kendiliğinden silmez, çünkü silmenin her zaman kullanıcının kendi tıklamasıyla olmasını istedim.
5. Silme bitince oturum çerezi silinir ve açılış sayfası açılır.

Dönülecek sayfa, giriş denemesinin şifreli çerezinde durur. Adresten okumuyorum, yoksa biri kullanıcıyı girişten sonra başka bir siteye yollayabilirdi.

## Cevap nasıl akıyor

1. Tarayıcı soruyu `/api/v1/...` adresine gönderir. Arayüzün sunucusu isteğe token'ı ekler ve gateway'e iletir.
2. Cevap parça parça gelir, sunucu parçaları biriktirmez.
3. Bağlantı koparsa cevap `chat`'te hazırlanmaya devam eder. Tarayıcı iki saniyede bir mesajı sorar, bitince tamamını alır.
4. Sunucu 45 saniye boyunca hiçbir şey göndermezse bağlantıyı kopmuş sayarım. Wi-Fi değişince tarayıcı kopmayı kendisi fark etmeyebiliyor.
5. İlk parçayla birlikte adres `/sohbet/<kimlik>` olur. Sayfa yenilenirse eski mesajlar okunur ve hazırlanan cevap aynı şekilde beklenir.
6. Soru sunucuya hiç ulaşmazsa en fazla iki kez daha gönderilir. Her denemede aynı `Idempotency-Key` gittiği için ikinci bir cevap üretilmez.
7. "Durdur" düğmesi `chat`'ten cevabı kesmesini ister. Akış `chat` cevabı kapatınca biter, o ana kadar gelen metin ekranda kalır ve kaydedilir. İstek ulaşmazsa cevap akmaya devam eder ve düğmeye yeniden basılabilir.

## Model seçimi

1. Seçici mesaj kutusunun sağ altında, "Gönder"in yanında durur. "Otomatik" seçiliyse modeli `model` servisi seçer. Yeni sohbet her zaman "Otomatik" ile başlar.
2. Yeni sohbette seçim ilk soruyla birlikte gider. Açılmış sohbette seçim hemen `chat`'e kaydedilir ve sayfa yenilenince yerinde durur. Soru, yeni seçim kaydedilmeden gönderilmez.
3. Seçim kaydedilemezse ekran son kaydedilen modele döner ve nedenini yazar.
4. Model listesi sayfayla birlikte gelir. Menü açılınca yeniden okunur, bu yüzden admin'in yeni açtığı model sayfa yenilenmeden görünür.
5. Seçili model sonradan kapatıldıysa kullanıcı bunu modelin adıyla görür ve başka bir model seçer. Kapatılmış modelin adı listede olmadığı için `GET /v1/models/{model_id}` ucundan okunur.
6. Biten her cevabın altında onu yazan modelin adı görünür. "Otomatik" seçiliyken yedek model cevapladıysa yedeğin adı yazar.

Model adlarını `lib/use-models.tsx` tutar. Seçimin nasıl kaydedildiği `lib/use-model-choice.ts` dosyasında.

## Kalan kredi

Kalan kredi kenar çubuğunda adın altında durur (`lib/use-credits.tsx`). Sayfa krediyi beklemeden açılır. `billing` cevap vermezse sayı hiç görünmez. Süren cevap için ayrılan krediyi de sayıya katıyorum, yoksa sayı cevap boyunca düşüp sonra geri çıkardı. Harcanan kredi bir olayla düştüğü için sayıyı cevap bittikten 1,5 saniye sonra yeniden okuyorum.

Mesaj kredi ya da günlük sınır yüzünden geri dönerse yazı kutusunun üstünde bir kart çıkar (`components/spending-notice.tsx`). Kart nedeni kalan krediye bakarak yazar. Kredi yetmediğinde Otomatik modele geçmeyi ve mesajı yeni sohbette yazmayı önerir. Cevabı yeniden üretirken de aynı kart çıkar. Ödeme henüz olmadığı için kartta satın alma düğmesi yok.

Geri dönen metin kutuda kalır. Sayfa yenilenince kaybolmasın diye bir saat boyunca sekmenin `sessionStorage`'ında da durur ve yalnızca yazıldığı sohbette geri gelir. Kendiliğinden gönderilmez. Kullanıcı kutuyu boşaltınca ya da mesaj gönderilince silinir.

## Cevabı yeniden üretmek

1. Son cevabın altında "Yeniden üret" düğmesi var. Cevap hata verdiyse aynı düğmede "Yeniden dene" yazar. İkisi de aynı isteği gönderir.
2. Yeni cevap eskisinin yerine akar. Eskisi silinmez, oklarla cevaplar arasında gezilir. Diğer cevaplar ancak oka basılınca okunur.
3. Sohbet her zaman son başarılı cevapla devam eder. Kullanıcı başka bir cevaba bakıyorsa ekran bunu söyler.
4. Yeni cevap hata verirse ya da boş gelirse önceki cevap ekrana geri döner. `chat` de sayfa yenilenince onu gösterir, iki durumda da aynı cevap görünür.
5. İstek kabul edilmezse sonraki deneme aynı `Idempotency-Key` ile gider.

## Cevabı beğenmek

1. Biten her cevabın altında "Beğendim" ve "Beğenmedim" düğmeleri var. İşaretli düğmeye yeniden basmak seçimi geri alır. Metni olmayan cevapta düğmeler görünmez.
2. Seçim ekranda hemen görünür, `chat`'e arkada kaydedilir. Kaydedilemezse önceki seçim geri gelir ve altında nedeni yazar.
3. Kullanıcı art arda basarsa istekler sırayla gider ve en son seçim kaydedilir. İkisi birden gitseydi geç varan eski seçim kalabilirdi.
4. Her cevap sürümünün seçimi ayrıdır. Yeniden üretilen cevap seçimsiz gelir.

## Cevabın görünümü

Model cevabı markdown ile yazıyor. `react-markdown` bunu başlığa, listeye ve tabloya çeviriyor, `remark-gfm` tabloları, `rehype-highlight` da kod renklerini ekliyor.

1. Cevaba güvenmiyorum. İçindeki HTML çalışmaz, yazı olarak görünür. Bağlantılar yalnızca `http`, `https` ve `mailto` adreslerine gider.
2. Cevaptaki görsel kendiliğinden yüklenmez, yerine bağlantısı çıkar. Yüklenseydi kullanıcının IP adresi o siteye giderdi.
3. Yarım gelen satır, ne olduğu belli olana kadar bekletilir. Yoksa tablo önce düz yazı gibi görünür, sonra ekran zıplardı.
4. Metin bloklara bölünür ve yalnızca değişen blok yeniden işlenir. Uzun cevapta yazı kutusu bu yüzden takılmaz.
5. Kullanıcının kendi sorusu yazdığı gibi, düz metin olarak kalır.
6. Modelin `\(..\)` ve `\[..\]` ile yazdığı formülleri KaTeX çiziyor. `lib/math-text.ts` formülleri bulup `remark-math`'in tanıdığı biçime çeviriyor, `rehype-katex` de çiziyor. Bu paketler yalnızca formül olan cevapta yüklenir (yaklaşık 85 KB). Yüklenemezse formülün yazısı görünür.
7. Dolar işareti formül başlatmaz, çünkü cevaplarda para için kullanılıyor. `$..$` ile formül yazan bir model eklenirse bu kurala yeniden bakılmalı.
8. Formüle de güvenmiyorum. Bağlantı ve görsel ekleyen komutlar kapalı, ölçüler sınırlı. Yarım formül tamamlanana kadar görünmez, geniş formül yalnızca kendi kutusunu kaydırır.

## Sohbetlerde arama

Kenar çubuğunda "Yeni sohbet"in altında bir arama kutusu var. Sonuçlar listenin yerine iki bölüm halinde gelir, kutu temizlenince liste geri döner. "Başlıklarda" bölümü kullanıcı yazmayı bıraktıktan 250 milisaniye sonra, "Mesajlarda" bölümü 500 milisaniye sonra aranır. İki bölümün isteği ayrıdır. Biri yavaşlarsa ya da hata verirse diğerinin sonucu görünür.

- Yeni bir aramaya başlayınca eski isteği durdururum, geç gelen eski cevap ekrana yazılmaz.
- "Yeni sohbet" aramayı temizler. Sonuçlardan bir sohbet açmak temizlemez.
- Sohbetin adı değişince ya da sohbet silinince aramayı yenilerim.
- Telefonda Esc önce yazılanı siler, kutu boşsa menüyü kapatır.
- Hiç sohbeti olmayan kullanıcı kutuyu görmez.
- Mesajlarda aramak için en az üç harf gerekir. Bu arama daha pahalı olduğu için yeni bir cevap gelince yenilenmez.
- Mesaj sonucunda sohbetin adı ve eşleşen yerin çevresi görünür. Eski mesajlara bakılamadıysa altında bu yazar.

Mesaj sonucuna basınca sohbet `/sohbet/<kimlik>?mesaj=<sıra>` adresiyle açılır. `lib/use-jump-to-message.ts` o mesaj ekranda değilse gelene kadar eski mesajları yükler, ekranı oraya getirir ve mesajın arka planını kısa süre renklendirir. Kullanıcı bu sırada yeni bir şey gönderirse gitmekten vazgeçer. Adres sayfa yenilenince ve geri tuşunda da çalışır.

## Web araması

Model internette ararken "İnternette aranıyor" yazar (akıştaki `search` olayı). Kaynaklar iki yerde görünür.

- Cümlenin sonunda sitenin adını taşıyan küçük bir bağlantı durur. Model kaynağı metnin içine `([site.com](adres))` biçiminde yazıyor, `lib/citations.ts` onu dönüştürüyor. Sitenin adını modelin yazdığından değil adresten okuyorum, çünkü model başka bir ad yazabilir.
- Cevabın altında kaynakların listesi durur (`components/sources.tsx`). İlk dördü açık gelir. Sitelerin simgelerini göstermiyorum, yoksa tarayıcı onlar için başka sunuculara istek atardı.

Üye aramayı "+" menüsünden kapatabilir. Kapalıyken yazı kutusunda bunu söyleyen bir düğme durur. Ayar sohbete kaydedilir, model seçimiyle aynı kodu kullanır (`lib/use-saved-choice.ts`). Misafirde ayar yoktur, onda arama hep açıktır.

## Doluluk halkası ve özet

Halka yazı kutusunda, model seçicinin solunda durur (`components/context-ring.tsx`). Basınca açılan menüde "Topla" vardır. Durumu `lib/use-conversation-context.ts` okur. Her cevaptan sonra bir kez, özet çıkarken iki saniyede bir sorar.

- "Düşünceler toplandı" yazısı mesajların arasında durur (`components/summary-note.tsx`). Özet ekran açıkken yenilendiyse yazı son cevabın altında kalır. Sohbet sonradan açıldıysa özetin bittiği yerde görünür.
- `chat` özelliği kapattıysa halka hiç görünmez.
- Misafirde halka yoktur.

## Güvenlik başlığı

Her sayfa Content-Security-Policy (CSP) başlığıyla gider. Bu başlık tarayıcıya sayfanın neyi yükleyip çalıştırabileceğini söyler. Kurallar `packages/bff/src/content-security-policy.ts` dosyasında, başlığı `proxy.ts` ekliyor.

1. Her istekte rastgele bir değer (nonce) üretilir ve Next.js onu kendi betiklerine yazar. Bu değeri taşımayan betik çalışmaz, yani sayfaya sızan yabancı bir JavaScript engellenir.
2. Nonce her istekte değiştiği için hiçbir sayfa derlenirken üretilmez. Sayfaların çoğu oturuma baktığı için zaten böyleydi, yalnızca `/yasal/...` ve 404 sayfaları değişti. İleride sayfaları CDN'de saklamak istersem bu kararı yeniden düşünmem gerekecek.
3. Sayfa başka bir sitenin içine (iframe) alınamaz. Yoksa biri bizim düğmelerimizi kendi sayfasının altına gizleyip kullanıcıya bastırabilirdi.
4. Formlar yalnızca bize ve Keycloak'a gider. Keycloak'ın adresi gerekiyor, çünkü hesap silme formu kullanıcıyı parola için oraya yönlendirebiliyor.
5. Stil için kural daha gevşek. Açılan pencereler sayfaya kendi stilini ekliyor, tablolar da hizayı stille veriyor. Stil kod çalıştıramaz ve başka bir adresten bir şey yükleyemez, bu yüzden bunu kabul ettim.
6. Geliştirme modunda `eval` açıktır, çünkü React hataları gösterirken onu kullanıyor. Canlıda kapalıdır.
7. Görsel yalnızca bizim adresimizden ve `blob:` adresinden gelir. `blob:` tarayıcının kendi belleğindeki dosyadır. Kullanıcının eklediği görsel yüklenmeden önce onunla gösterilir.

Sayfaya başka bir adresten betik, görsel ya da yazı tipi ekleyeceksem önce o adresi kurallara yazmam gerekir. Yazmazsam tarayıcı onu engeller ve nedenini konsola yazar.

## Mesaja görsel ekleme

1. Görsel "+" menüsünden seçilir, kutuya yapıştırılır ya da pencereye sürüklenip bırakılır. Bir mesaja en fazla 5 görsel eklenir.
2. Tarayıcı görseli önce küçültür (`lib/shrink-image.ts`). Fotoğraf her zaman yeniden çizilir. Yoksa `media-jobs` yön bilgisini sildiği için telefonda çekilen fotoğraf yan dururdu.
3. Görsel seçilince hemen yüklenir (`lib/use-attachments.ts`). Mesajla yalnızca dosyanın kimliği gider. Yükleme bitmeden Gönder açılmaz.
4. Gönderilemeyen mesajın görselleri kutuya geri döner ve yeniden yüklenmez.
5. Görsel eklenmişken "Görsel oluştur" kapalıdır, çünkü yeni görsel yalnızca metinden çiziliyor (ADR 0021).
6. Seçili model görsel okuyamıyorsa uyarı çıkar ve Gönder açılmaz. Bunu model listesindeki `can_see_images` alanı söyler.
7. Misafir görsel ekleyemez, ona kayıt penceresi açılır. Kutudaki metni girişten sonra geri gelir ama kendiliğinden gönderilmez.

## Sohbetler arasında gezinme

1. Sayfa açılırken sunucu listenin ilk 30 sohbetini okur. Adres bir sohbete aitse onun mesajlarını da okur.
2. Kullanıcı listede aşağı inince tarayıcı devamını ister.
3. Sohbet değişince sayfa baştan açılmaz, yalnızca adres değişir. Liste bu yüzden yerinde kalır. Hangi sohbetin açık olduğunu her zaman adres söyler, geri ve ileri tuşları da böyle çalışır.
4. Açılan sohbetin mesajları her seferinde yeniden okunur. Saklasaydım geri tuşu, sonradan gelen mesajları göstermezdi.
5. Sohbetin yanındaki üç noktalı düğme adını değiştirmeyi ve silmeyi açar. Silmeden önce onay sorulur. Adı değişen sohbet listede yerinde kalır. İşlem başarısız olursa pencere açık kalır ve nedeni yazar.
6. Uzun sohbetin önce son 100 sorusu açılır. En üstteki düğme öncekileri yükler, okunan satır yerinden kaymaz.
7. Cevap akarken başka sohbete geçen kullanıcı cevabını kaybetmez. Geri dönünce cevap beklenir ve tamamı görünür.

## Ekranın tasarımı

Tasarıma başlamadan önce ChatGPT, Claude, Gemini ve Abacus ChatLLM'in arayüzlerini, kullanıcı yorumlarıyla birlikte karşılaştırdım. Aldığım kararlar şunlar:

- **Sakin bir başlangıç.** Boş ekranda yalnızca yazı kutusu ve üç örnek soru var. ChatGPT ve Claude da böyle açılıyor. Abacus'un çok özellikli ekranı için yorumlarda "öğrenmesi zor" deniyor.
- **Tek sütun.** Soru sağda bir balonda, cevap çerçevesiz düz metin olarak duruyor. Uzun cevap böyle daha rahat okunuyor.
- **Sayfa kullanıcıyı çekmiyor.** Cevap akarken sayfanın kendi kendine aşağı kayması ChatGPT kullanıcılarının sık yazdığı bir şikâyet. Burada kullanıcı yukarı kaydırınca takip duruyor, en alta inince yeniden başlıyor.
- **Yazılan metin kaybolmuyor.** Soru gönderilemezse kutuya geri dönüyor.
- **Ekran okuyucu cevabı bitince okuyor.** Her parçayı okusaydı cevap anlaşılmazdı.

Renkler, yazı tipi ve köşe yuvarlaklığı `packages/ui/src/styles/globals.css` dosyasında. Tema değişince o dosya ve giriş sayfasının renkleri (`infra/keycloak/themes/codit/login/resources/css/codit.css`) birlikte değişir. Keycloak bizim dosyamıza ulaşamadığı için renklerin orada bir kopyası var, ikisi farklı olursa test hata verir. Bir bileşene elle renk yazarsam ESLint hata verir.

## Kontroller

CI'da çalışanların aynısı, repo kökünden:

```
npm run lint          # kod hataları (ESLint)
npm run format        # biçimi düzeltir (Prettier)
npm run typecheck     # türler
npm test              # testler (Vitest)
npm run build         # canlıya çıkacak hali derler
```

## Dosyalar

| Dosya                                  | Görevi                                                                                |
| -------------------------------------- | ------------------------------------------------------------------------------------- |
| `app/layout.tsx`                       | Bütün sayfaların dış çerçevesi                                                        |
| `app/page.tsx`                         | Ana sayfa. Giriş yapan kullanıcıya sohbeti, diğerlerine `app/home.tsx`'i gösterir     |
| `app/sohbet/[id]/page.tsx` | Kayıtlı bir sohbet. Sayfa yenilenince konuşma buradan devam eder |
| `app/not-found.tsx` | Olmayan adreslerde çıkan sayfa |
| `components/chat-app.tsx` | Giriş yapan kullanıcının ekranı. Adrese bakıp doğru sohbeti gösterir |
| `components/sidebar.tsx` | Kenar çubuğu: sohbet listesi, yeni sohbet, hesap menüsü ve çıkış. Telefonda menü olarak açılır |
| `components/conversation-search.tsx` | Arama kutusu, bulunan yerin metni ve sonuçların altındaki yazı |
| `components/conversation-actions.tsx` | Sohbetin menüsü, ad değiştirme penceresi ve silme onayı |
| `components/saved-conversation.tsx` | Listeden seçilen sohbetin mesajlarını okur, sonra sohbet ekranını açar |
| `components/chat.tsx`                  | Tek bir sohbetin ekranı: mesajlar ve yazı kutusu |
| `components/older-messages.tsx` | Uzun sohbette eski mesajları yükleyen düğme |
| `components/composer.tsx`              | Yazı kutusu                                                                           |
| `components/turn.tsx`                  | Bir soru ve cevabı                                                                    |
| `components/markdown.tsx` | Cevabın markdown görünümü ve güvenlik kuralları |
| `components/code-block.tsx` | Kod bloğu ve kopyalama düğmesi |
| `lib/markdown-text.ts` | Yarım satırı bekletir, metni bloklara böler |
| `components/answer-actions.tsx` | Cevabın altındaki satır: oklar, beğenme, yeniden üretme ve modelin adı |
| `lib/use-rating.ts` | Cevabı beğenme ve seçimin kaydedilmesi |
| `lib/use-versions.ts` | Bir sorunun cevapları arasında gezme |
| `lib/use-chat.ts`                      | Ekrandaki sohbetin durumu                                                             |
| `lib/turns.ts` | Kayıtlı mesajları soru-cevap çiftlerine çevirir |
| `components/model-picker.tsx` | Yazı kutusundaki model seçici |
| `lib/models.ts` | Modelleri `model` servisinden okur |
| `lib/use-models.tsx` | Model adları ve seçilebilen modellerin listesi |
| `lib/use-saved-choice.ts` | Sohbette yapılan bir seçimi kaydeder, kaydedilemezse geri alır |
| `lib/use-model-choice.ts` | Sohbetin model seçimi |
| `lib/use-search-choice.ts` | Sohbetin web araması ayarı |
| `lib/citations.ts` | Metnin içindeki kaynakları bağlantıya dönüştürür |
| `components/sources.tsx` | Cevabın altındaki kaynak listesi |
| `lib/credits.ts`, `lib/use-credits.tsx` | Kalan krediyi okur ve cevap bitince yeniler |
| `components/spending-notice.tsx` | Mesaj kredi ya da günlük sınır yüzünden dönünce çıkan kart |
| `lib/use-conversations.ts` | Kenar çubuğundaki listenin durumu |
| `lib/use-conversation-search.ts` | Başlıklarda ve mesajlarda aramanın durumu |
| `lib/use-jump-to-message.ts` | Aramadan seçilen mesaja gider |
| `lib/use-older-messages.ts` | Uzun sohbetin eski mesajlarını yükler |
| `lib/conversation.ts` | Sohbet listesini ve mesajları okur, sohbetin adını değiştirir ve siler |
| `lib/use-follow-bottom.ts`             | Cevap akarken kaydırma                                                                |
| `app/auth/login`, `callback`, `logout` | Giriş, Keycloak'tan dönüş ve çıkış adresleri                                          |
| `app/auth/auth.test.ts`                | Giriş ve çıkış kurallarının testleri                                                  |
| `app/consent.tsx` | Onay ekranı ve kutuların yanındaki cümleler |
| `app/auth/consents` | Onay ekranının ve izinler ekranının formlarını kaydeder |
| `app/hesap/izinler` | İzinler ekranı: verilen kararlar ve izni değiştiren düğmeler |
| `app/hesap/sil` | Hesap silme ekranı |
| `app/auth/delete-account` | Hesabı siler, gerekirse parolayı yeniden sordurur |
| `app/auth/renew` | Onayı eksik görünen token'ı yeniler |
| `app/yasal/[slug]/[version]` | Sözleşme ve aydınlatma metinlerinin sayfası |
| `legal/` | Metinlerin sürümlü dosyaları |
| `lib/legal.ts` | Metinleri dosyadan okur, adreslerini verir |
| `app/api/v1/[...path]`                 | Tarayıcının servislere ulaştığı kapı. İsteğe token'ı ekleyip iletir                   |
| `proxy.ts`                             | Her sayfadan önce çalışır, süresi bitmek üzere olan token'ı yeniler, güvenlik başlığını ekler |
| `lib/profile.ts`                       | Profili okur, eksik onayları ve verilmiş kararları bulur                                                                  |
| `lib/answer.ts`                        | Tarayıcıda çalışır. Soruyu gönderir, akan cevabı okur, bağlantı koparsa cevabı bekler |
| `lib/problem-text.ts`                  | Hata kodlarının Türkçe karşılığı                                                      |
| `lib/bff.ts` | Sitenin giriş ayarları: ortam değişkenlerinin, çerezlerin ve Keycloak istemcisinin adı, oturum süresi |
| `test/fake-servers.ts` | Testlerin sitenin ayarlarıyla açtığı sahte Keycloak ve gateway. Kendileri `packages/bff`'te |
| `next.config.ts`                       | Next.js ayarları                                                                      |

`app/` altındaki her klasör bir adrestir. Örneğin `app/sohbet/[id]/page.tsx` dosyası `/sohbet/...` adreslerinde açılır, köşeli parantez değişen kısmı gösterir. `route.ts` ise sayfa göstermez, isteğe cevap döner.

## İmaj

CI sitenin Docker imajını her PR'da derler, açar ve bir sayfasını dener. Yerelde elle derlemek için:

```
docker build -f apps/web/Dockerfile -t codit-web .
```

İmajın içinde ayar yoktur. `.env.example`'daki değerler konteyner açılırken ortam değişkeni olarak verilir. Yerelde imaj kullanmıyorum, site `npm run dev` ile çalışıyor. Yeni bir workspace eklenince onun `package.json` satırı iki Dockerfile'a da yazılır.
