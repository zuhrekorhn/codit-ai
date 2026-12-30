# Akışlar

Bu belge ürünün nasıl işlediğini kullanıcının gözünden anlatır. Her akışta Ayşe adlı bir kullanıcının ne yaptığı, ne gördüğü ve arkada ne olduğu yazar. Kuralların ayrıntısı servislerin `SCHEMA.md` dosyalarında, teknik akışlar [ARCHITECTURE.md](ARCHITECTURE.md) dosyasındadır.

Bir akış değişince bu belgeyi de aynı işte güncellerim. Henüz yazmadığım adımların yanında **planlanan** yazar.

Tablolarda adı geçen parçalar:

| Ad | Ne iş yapar |
| --- | --- |
| Keycloak | Giriş programı. E-posta ve parola burada durur. |
| `account` | Ayşe'nin profilini, çalışma alanını ve onaylarını tutar. |
| `chat` | Sohbetleri ve mesajları tutar. |
| `model` | Soruyu yapay zekâ modeline iletir. |
| `usage` | Hangi modelin ne kadar kullanıldığını sayar, mesajları görmez. |

## 1. Üye olma ve ilk giriş

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | "Giriş yap" düğmesine basar. | Arayüz onu Keycloak'ın sayfasına yollar. Sayfa bizim logomuzu ve renklerimizi taşır. |
| 2 | Adını ve e-postasını yazar. Kullanıcı sözleşmesi ve aydınlatma metni kutularını işaretler, isterse ürünü geliştirme iznini de verir. "Üye ol"a basar. | Keycloak kaydını açar, işaretlenen metinlerin sürümünü saklar ve e-postasına bir bağlantı gönderir. |
| 3 | E-postasındaki bağlantıyı açar ve parolasını belirler. | Bağlantı 1 gün geçerlidir. Keycloak e-postayı doğrulanmış sayar ve onu bize geri gönderir. |
| 4 | Bekler, bu bir iki saniye sürer. | `account` profilini ve kişisel çalışma alanını açar, formdaki onayları kendi kaydına yazar, kimliklerini Keycloak'a yazar. Diğer servisler onu bu kimliklerle tanır. |
| 5 | Sohbet ekranını görür. | Hoş geldin kredisi ilk isteğinde hesabına yazılır. Üçüncü akış başlar. |

**E-posta gelmezse:** Spam klasörüne bakması söylenir. 30 saniyede bir yeniden isteyebilir.

**Bağlantıyı başka bir cihazda açarsa:** Parolasını orada belirler ve "Hesabın güncellendi" yazısını görür. Sonra istediği cihazda giriş yapar.

**Yarıda bırakırsa:** Parolası olmadığı için giriş yapamaz. Giriş sayfasındaki "Parolanı mı unuttun?" bağlantısıyla üyeliğini tamamlar. E-postasını henüz doğrulamadıysa iki e-posta alır, ikincisi doğrulama içindir. Yeniden üye olmak isterse sayfa ona bu yolu söyler.

**Bir şey ters giderse:** Zorunlu bir kutuyu boş bırakırsa formda "Üye olmak için bu kutuyu işaretle" yazar. Profil hazırlanamazsa "Hesabın henüz hazır değil" yazısını ve "Tekrar dene" düğmesini görür. Giriş yarıda kalırsa ana sayfada "Giriş tamamlanamadı" yazar. E-postasıyla açılmış bir hesap varsa üye olma sayfası giriş yapmasını söyler.

**Bakılacak dosyalar:** [auth-routes.ts](../packages/bff/src/auth-routes.ts), [messages_tr.properties](../infra/keycloak/themes/codit/login/messages/messages_tr.properties), [open_profile.py](../services/account/account_service/application/open_profile.py)

### Parolasını unutursa

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Giriş sayfasında "Parolanı mı unuttun?" bağlantısına basar ve e-postasını yazar. | Keycloak o adreste bir hesap varsa e-posta gönderir. |
| 2 | "Bu e-postayla bir hesap varsa birazdan sana bir bağlantı gelecek" yazısını görür. | Hesap olmasa da aynı yazı çıkar. Yoksa başkası bir adresin üye olup olmadığını buradan öğrenirdi. |
| 3 | E-postadaki bağlantıyı açar ve yeni parolasını iki kez yazar. | Bağlantı 15 dakika geçerlidir ve bir kez kullanılır. |
| 4 | Girişi tamamlanır. Bağlantıyı başka bir tarayıcıda açtıysa "Hesabın güncellendi" yazısını görür ve siteye dönüp giriş yapar. | "Diğer cihazlardan çıkış yap" kutusu işaretli gelir. İşareti kaldırmadıysa bütün eski oturumları kapanır. |

E-postalar şimdilik yalnızca yerelde, Mailpit'te görünüyor. Gerçek adreslere alan adı alınınca gidecek (#329).

**Bakılacak dosyalar:** [e-postanın metni](../infra/keycloak/themes/codit/email/messages/messages_tr.properties), [infra/README.md](../infra/README.md#giden-e-postalar)

## 2. Onay ekranı

Ayşe onaylarını üye olurken verir. Bu ekranı yalnızca zorunlu bir onayı eksikse görür. Örneğin sözleşmenin yeni sürümü yayımlanmıştır ya da hesabı, kutular kayıt formuna eklenmeden önce açılmıştır.

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Eksik olan zorunlu metinlerin ve daha önce karar vermediği isteğe bağlı izinlerin kutularını görür. Hiçbiri önceden işaretli değildir. | `account` hangi onayların eksik olduğunu söyler. |
| 2 | Kutuları işaretleyip "Devam et" düğmesine basar. | Her karar, metnin sürümüyle birlikte yeni bir satır olarak yazılır. "Hayır" da kaydedilir. |
| 3 | Sohbet ekranına geçer. | Zorunlu onaylar Keycloak'a da yazılır. `chat` her soruda onlara bakar. |

**Onaylamazsa:** Soru soramaz. İsterse çıkış yapabilir ya da aynı ekrandaki "Hesabımı sil" ile hesabını silebilir (5. akış).

**Fikrini değiştirirse:** Sol altta adına basıp "İzinlerim"i seçer. İsteğe bağlı izinlerini orada tek düğmeyle verir ya da geri alır. Her değişiklik yeni bir satır olarak yazılır, eski kararı silinmez. Onayladığı metinleri ve onay tarihlerini de aynı ekranda görür. Zorunlu onayı geri almak için hesabını silmesi gerekir.

**Bakılacak dosyalar:** [consent.tsx](../apps/web/app/consent.tsx), [permissions.tsx](../apps/web/app/hesap/izinler/permissions.tsx), [consent.py](../services/account/account_service/domain/consent.py), [ADR 0013](adr/0013-zorunlu-onaylar.md)

## 3. Mesaj gönderme

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Sorusunu yazıp Enter'a basar. | `chat` onaylarına ve çok hızlı mesaj gönderip göndermediğine bakar. Sınır dakikada 20 cevaptır. |
| 2 | Sorusu ekranda kalır, cevap beklenir. | `chat` önce `billing`'de Ayşe'nin kredisinden yer ayırır. Sonra soruyu şifreleyip kaydeder ve `model`'den cevap ister. İlk soruysa sohbet de bu anda açılır. |
| 3 | Cevap kelime kelime gelir. | `model` modelin cevabını geldikçe `chat`'e, `chat` de tarayıcıya iletir. |
| 4 | Cevap biter. Sohbet soldaki listede en üsttedir. | Cevap şifreli olarak kaydedilir. `usage` modelin adını, token sayısını ve maliyeti yazar. `billing` yalnızca harcanan krediyi düşer, ayrılanın kalanını geri verir. |

**Model hiç başlayamazsa:** Sorun geçiciyse aynı model yarım saniye içinde bir kez daha denenir. Yine olmazsa yedek model denenir. Model 30 saniye hiç cevap göndermezse de yedeğe geçilir. Ayşe beklemeye devam eder, cevabın altında yedek modelin adı yazar. Ayşe modeli kendisi seçtiyse yedeğe geçilmez, ekranda başka bir model seçip yeniden deneyebileceği yazar. Sağlayıcı mesajı reddettiyse de başka model denenmez. Cevap yazılmaya başladıktan sonra hata çıkarsa gelen kısım ekranda kalır ve hata mesajı görünür.

**Kredisi azaldıysa:** Cevap kalan krediye göre kısa tutulur ve sonunda bunun nedeni yazar. Kredi kısa bir cevaba da yetmiyorsa yazı kutusunun üstünde ne yapabileceğini söyleyen bir kart çıkar. Yazdığı soru kutuda durur. Cevap hata verirse kredisi düşmez.

**Kredi oranı değiştiyse:** Yönetici 1 doların kaç kredi olduğunu değiştirince Ayşe'nin kredisi de mesajların tuttuğu kredi de aynı oranda değişir. Yapabileceği iş aynı kalır. Açık duran sayfa yeni sayıyı, Ayşe sekmeye dönünce ya da bir cevap bitince gösterir.

**Hiç kredisi yoksa:** Yönetici hoş geldin kredisini kapattıysa yeni üye kredisiz başlar. Kredisi biten üye gibi o da kartta kullanılabilir kredisi olmadığını okur. Paket satışı açılınca kartta paketlere götüren bir düğme olacak (#361).

**Günlük harcama sınırı dolduysa:** Aynı yerde bir kart çıkar. Sınır dolduysa kart yarın denemesini, sistem o an yoğunsa biraz beklemesini söyler. Ayşe'nin ilk mesajı ücretsiz kullanım için fazla uzunsa kart mesajı kısaltmasını önerir. Önceki mesajları olan bir sohbette ise sohbetin uzadığını söyler ve yeni sohbette yazmasını önerir.

**Aynı anda çok cevap istediyse:** Ayşe'nin üç cevabı ya da görseli hâlâ hazırlanıyorsa dördüncü isteği geri döner. Kart, süren cevaplardan biri bitince yeniden denemesini söyler. Sayıyı yönetici belirler, başlangıçta 3'tür. Yönetici bir üyenin sitenin günlük sınırından kullanabileceği yüzdeyi de belirler. Başlangıçta bu sınır kapalıdır.

**Bakılacak dosyalar:** [use-chat.ts](../apps/web/lib/use-chat.ts), [send_message.py](../services/chat/chat_service/application/send_message.py), [create_completion.py](../services/model/model_service/application/create_completion.py)

### Üye olmadan yazma

Bu akış, yönetici misafirin yazmasını açtıysa çalışır. Kapalıyken ya da ayar okunamazsa ziyaretçi yalnızca giriş sayfasını görür. Sohbet ederken kapatılırsa sonraki mesajında üyelik penceresi açılır.

Yönetici üyeliği belirli e-posta alan adlarına açtıysa kural, üye ol düğmesinin yanında yazar. Adresi uymayan kişi kayıt formunu ve e-posta doğrulamasını bitirdikten sonra siteye döner, neden üye olamadığını okur ve başka bir adresle deneyebilir.

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Siteyi ilk kez açar, doğrudan sohbet ekranını görür. Yazı kutusunun altında aydınlatma metninin bağlantısı durur. | Henüz hiçbir kayıt açılmaz. |
| 2 | İlk sorusunu gönderir, cevap gelir. | Cloudflare Turnstile bot olmadığına bakar. `account` deneme oturumunu açar ve günlük hakkını düşer. `chat` sohbeti kaydeder. |
| 3 | Sayfayı yeniler, sohbeti yerinde durur. | Arayüzün sunucusu sohbeti misafir token'ıyla okur. Token tarayıcıda şifreli bir çerezde durur. |
| 4 | Aynı gün ikinci sorusunu yazar. Üyelik penceresi açılır. | `account` hakkının bittiğini söyler. Sorusu kaydedilmez, kutuda durur. |
| 5 | "Üye ol"a basar ve kayıt formunu doldurur. | `account` deneme oturumunu hesabına bağlar. `chat` sohbetini çalışma alanına geçirir. |
| 6 | İlk sohbetini soldaki listede görür. İkinci sorusunun cevabı kendiliğinden gelir. | Bekleyen soru aynı sohbette gönderilir. E-postasındaki bağlantıyı yeni sekmede açtıysa soruyu o sekme gönderir, ilk sekme de siteye döner. Soru tarayıcıda en fazla bir saat bekler. Kredisi yoksa soru kutuda kalır. |

**Üye olmazsa:** Ertesi gün aynı sohbete bir soru daha yazabilir. Sohbet açıldıktan 7 gün sonra silinir. İsterse "Sohbeti temizle" ile hemen kaldırır, ama o günkü hakkı yenilenmez.

**Girişe pencereden değil de sağ üstteki düğmeden giderse:** Bilgisayarı başkası da kullanıyor olabilir. Girişten sonra "Bu tarayıcıdaki sohbet senin mi?" diye sorulur. "Benim değil" derse sohbet hesabına geçmez.

**Bir şey ters giderse:** Cevap hata verirse yeni hak harcamadan yeniden isteyebilir. Sohbeti hesabına eklenemezse "Tekrar dene" düğmesini görür, sorusu durur.

**Bakılacak dosyalar:** [guest-chat.tsx](../apps/web/components/guest-chat.tsx), [trial-handover.tsx](../apps/web/components/trial-handover.tsx), [use_trial.py](../services/account/account_service/application/use_trial.py), [claim_conversations.py](../services/chat/chat_service/application/claim_conversations.py), [ADR 0014](adr/0014-misafir-denemesi.md)

### Model seçme

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Mesaj kutusunun sağ altında "Otomatik" yazar. Dokunmazsa modeli Codit AI seçer. | Yönlendirici sorunun türünü söyler. Yönetici o tür için bir model seçtiyse `model` onu, seçmediyse genel modeli kullanır. Sohbet bir türün modeline geçince orada kalır. Kredi o modelle tam cevaba yetmezse, mesajda görsel varsa ya da Ayşe cevabı yeniden üretirse genel model cevaplar. |
| 2 | "Otomatik"e basar ve listeden bir model seçer. | Liste `model`'den gelir, içinde yalnızca aktif modeller vardır. `chat` seçimi sohbete kaydeder. Sohbet yeniyse seçim ilk soruyla gider. |
| 3 | Cevabın altında onu yazan modelin adını görür. Model sonradan kapatılsa da ad yerinde kalır. | `chat` her cevabın modelini saklar. Kapatılmış modelin adı `model`'den ayrıca okunur. |
| 4 | Sohbeti sonra yeniden açar, seçtiği model yerinde durur. | `chat` sohbetle birlikte seçimi de gönderir. |

**Seçtiği model sonradan kapatılırsa:** Mesaj kutusunun üstünde modelin adıyla birlikte artık kullanılamadığını okur ve başka bir model seçer. Seçmeden soru gönderirse soru kutuya geri döner.

**Bakılacak dosyalar:** [model-picker.tsx](../apps/web/components/model-picker.tsx), [use-model-choice.ts](../apps/web/lib/use-model-choice.ts), [browse_models.py](../services/model/model_service/application/browse_models.py)

### İnternette arama

Ayşe "Bugün dolar kaç TL?" diye sorar. Aramayı kendisi istemez, gerekip gerekmediğine model karar verir. Misafir için de aynısı geçerlidir.

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Sorusunu gönderir. | `model` aramanın açık olup olmadığına bakar. `chat` rezervi iki aramayı da karşılayacak kadar ayırır. |
| 2 | "İnternette aranıyor" yazısını görür. | Model aramayı OpenAI'da yapar, bir cevapta en fazla iki kez arar. Aranan metin hiçbir yere yazılmaz. |
| 3 | Cevabı okur. Cümlenin sonunda sitenin adı, cevabın altında kaynakların listesi durur. Hepsine tıklayabilir. | Kaynaklar cevapla birlikte şifreli kaydedilir. Aramanın ücreti maliyete ve krediye girer. |
| 4 | İsterse "+" menüsünden web aramasını kapatır. Yazı kutusunda "Web araması kapalı" yazar, oraya basınca yeniden açılır. | `chat` ayarı sohbete kaydeder. |

**Kaynak gelmezse:** Cevabın altında "İnternette arandı, kaynak verilmedi." yazar.

**Kredisi aramaya yetmezse:** Cevap internette aranmadan yazılır ve altında bu söylenir.

**Seçtiği model arayamıyorsa:** Menüdeki ayar kapalı görünür ve nedeni yanında yazar. Misafirde bu ayar yoktur, onda arama hep açıktır.

**Bakılacak dosyalar:** [sources.tsx](../apps/web/components/sources.tsx), [use-search-choice.ts](../apps/web/lib/use-search-choice.ts), [litellm_responses.py](../services/model/model_service/adapters/litellm_responses.py), [ADR 0017](adr/0017-web-aramasi.md)

### Uzayan sohbetin toplanması

Ayşe aynı sohbette uzun süre yazar. Sohbet çok uzayınca eski mesajların yerine modele özetleri gider.

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Mesaj kutusunun sağ altında küçük bir halka görür. Halka sohbet uzadıkça dolar. | `chat` her cevaptan sonra sohbetin boyunu hesaplar, mesajların şifresini açmaz. |
| 2 | Yazmaya devam eder. Bir şey beklemez. | Sohbet dolmaya yaklaşınca `chat` eski bölümü arka planda özetletir. |
| 3 | Sohbet dolunca "Düşünceler toplandı" yazısını görür. Özet henüz çıkmadıysa önce "Düşünceler toplanıyor" yazar. | Modele artık özetler ve son mesajlar gider. Özet mesajlar gibi şifreli saklanır. |
| 4 | Yazıya basar ve özeti okur. | `chat` modele giden özeti gönderir. |

**Beklemek istemezse:** Halkaya basar ve "Topla"yı seçer. Özet hemen çıkar, sonraki mesajlar daha az kredi harcar. Özetin kendisi kredi harcamaz.

**Özet çıkmazsa:** Ayşe "Topla" dediyse bunu bir yazıyla öğrenir. Sohbet eskisi gibi devam eder.

Mesajları silinmez. Yukarı kaydırınca hepsini okur. Misafirde halka yoktur.

**Bakılacak dosyalar:** [context-ring.tsx](../apps/web/components/context-ring.tsx), [use-conversation-context.ts](../apps/web/lib/use-conversation-context.ts), [prepare_summaries.py](../services/chat/chat_service/application/prepare_summaries.py), [ADR 0020](adr/0020-uzun-sohbeti-ozetleme.md)

### Cevabı durdurma

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | "Durdur" düğmesine basar. | `chat` cevaba durdurma işareti koyar ve `model`'e haber verir. |
| 2 | Cevap kesilir, o ana kadar yazılan kısım kalır. | Yarım cevap kaydedilir. Gelen kısmın maliyeti `usage`'a yazılır. |

**Bakılacak dosya:** [cancel_answer.py](../services/chat/chat_service/application/cancel_answer.py)

### Cevabı beğenme

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Biten cevabın altındaki "Beğendim" ya da "Beğenmedim" düğmesine basar. Düğme işaretli görünür. | `chat` seçimi o cevaba kaydeder. |
| 2 | Fikrini değiştirirse diğer düğmeye basar. İşaretli düğmeye yeniden basarsa seçimi kalkar. | Yeni seçim eskisinin yerine geçer ya da kayıt silinir. |
| 3 | Sayfayı yeniler, seçimi yerinde durur. | `chat` mesajlarla birlikte seçimi de gönderir. |

Cevabı yeniden üretirse yeni cevap seçimsiz gelir. Eski cevaba dönünce oradaki seçimini görür.

**Bir şey ters giderse:** Seçimi kaydedilemezse önceki seçimi geri gelir ve "Seçimin kaydedilemedi. Biraz sonra yeniden dene." yazısını görür.

**Bakılacak dosyalar:** [use-rating.ts](../apps/web/lib/use-rating.ts), [answer-actions.tsx](../apps/web/components/answer-actions.tsx), [rate_answer.py](../services/chat/chat_service/application/rate_answer.py)

### Cevabı şikâyet etme

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Biten cevabın altındaki üç noktaya basar ve "Cevabı şikâyet et"i seçer. | |
| 2 | Altı nedenden birini seçer, isterse not yazar. "Başka bir neden" seçerse not yazması gerekir. | |
| 3 | "Gönder"e basar ve "Şikâyetin bize ulaştı" yazısını görür. | `chat` nedeni ve şifreli notu o cevaba kaydeder. Mesajın metnini kopyalamaz. |
| 4 | Menüde artık "Şikâyet edildi" yazar. Sayfayı yenilese de öyle kalır. | `chat` mesajlarla birlikte bu bilgiyi de gönderir. |

Pencere, ekibin neyi görüp neyi görmediğini söyler. Ekip nedeni, notu ve cevabı yazan modeli görür, sohbeti görmez. Misafirde bu menü yoktur.

**Bir şey ters giderse:** Şikâyet gönderilemezse pencere açık kalır ve yazdığı not silinmez.

**Bakılacak dosyalar:** [report-answer.tsx](../apps/web/components/report-answer.tsx), [report_answer.py](../services/chat/chat_service/application/report_answer.py)

### Bağlantının kopması

| Durum | Ayşe ne görür | Arkada ne olur |
| --- | --- | --- |
| Soru giderken internet kopar | Arayüz soruyu kendisi birkaç kez yeniden gönderir. | Her sorunun bir numarası vardır. Aynı soru iki kez gelse de tek cevap üretilir. |
| Cevap gelirken internet kopar ya da sekme kapanır | "Bağlantın koptu ama cevabın hazırlanıyor" yazısını görür. Sekmeyi kapatıp sonra açarsa cevabı orada bulur. | Cevabı tarayıcı değil sunucu üretir, bu yüzden arkada tamamlanır ve kaydedilir. |
| Sunucu cevabın ortasında çöker | Cevabın tamamlanamadığını görür. | Bir bekçi görev, sorudan yaklaşık 8 dakika sonra yarım kalan cevabı kapatır. |

**Bakılacak dosyalar:** [answer.ts](../apps/web/lib/answer.ts), [answer_producer.py](../services/chat/chat_service/application/answer_producer.py), [ADR 0011](adr/0011-akan-cevap.md)

### Görsel oluşturma

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Yazı kutusundaki "+" düğmesine basar ve "Görsel oluştur"u seçer. Kutuda "Görsel" çipi ve "Kare · Orta" ayar çipi çıkar, model seçicinin yerinde "~44,5 kredi" gibi yaklaşık tutar görünür. | Arayüz altı ayarın tutarını `media-jobs`'tan bir kez alır. `media-jobs` tutarı `model`'in boyut tablosundan ve `billing`'in kredi çevirisinden hesaplar. |
| 2 | İsterse ayar çipinden oranı (Kare, Yatay, Dikey) ve kaliteyi (Düşük, Orta) değiştirir. Görseli anlatır ve gönderir. | `chat` `media-jobs`'ta işi açar, `billing` krediden yer ayırır. `chat` soruyu ve bekleyen cevabı kaydeder, sonra işi başlatır. |
| 3 | Seçtiği oranda bir kartta "Görsel oluşturuluyor… 8 sn" yazısını görür. Bu sırada yazabilir ama gönderemez, durdur düğmesi yoktur. | `media-jobs` görseli LiteLLM'den ister, şifreleyip depoya yazar ve `media.completed` olayını yayınlar. `chat` olayla mesajı kapatır, `billing` krediyi düşer, `usage` kayda yazar. |
| 4 | Görsel gelir. Üstüne gelince "İndir" ve "Büyüt" çıkar. Büyüt görseli büyük bir pencerede açar. | Tarayıcı görseli kendi sitemizden, oturum çereziyle okur. Başka bir çalışma alanından aynı dosya 404 alır. |
| 5 | Beğenmezse "Yeniden oluştur"a basar. Aynı metin ve ayarla yeni bir görsel gelir, eskisine oklarla dönebilir. | Her sürüm ayrı bir iştir ve ayrıca ücretlendirilir. |

Görsel istemek için "+" menüsü şart değil. Ayşe "Bir kedi çiz" yazıp gönderirse de görsel gelir:

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | "Bir kedi çiz" yazar ve gönderir. Kısa bir süre sonra görsel kartı çıkar, onay sorulmaz. | `chat` her sorudan önce `model`'e mesajın görsel isteyip istemediğini sorar. Küçük bir model karar verir ve görselin tarifini yazar. Cevap 4 saniyede gelmezse soru metin sorusu sayılır. |
| 2 | Görsel gelir. Altında "Yaklaşık 44,5 kredi harcandı." yazar. | Görsel, sohbetteki son görselin oranı ve kalitesiyle çizilir. Sohbette görsel yoksa kare ve orta kalite kullanılır. Gerisi yukarıdaki akışla aynıdır. |
| 3 | "Tüyleri beyaz olsun" yazar, beyaz kedi gelir. | Küçük model önceki görselin tarifini okur ve değişikliği tarife ekler. Yeni görsel bu tarifle baştan çizilir. |

Ayşe mesajına boyut da yazabilir:

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | "800x200 piksel kırmızı bir elma çiz" yazar ve gönderir. | `chat` boyutu mesajdan okur ve kaydeder. Görsel ona en yakın oranda çizilir. Kenarlar çok kırpılacaksa görsel modelinden konuyu ortada tutmasını ister. |
| 2 | Görselin altında küçük bir önizleme ve "800 × 200 indir" düğmesini görür. Boyut görselin aslından büyükse "Görsel büyütülür, ayrıntısı artmaz." yazar. | Önizleme, görselin ortadan kırpılmış halidir. |
| 3 | Düğmeye basar, 800x200 piksellik dosya iner. Görselin üstündeki "Özgünü indir" asıl görseli verir. | `media-jobs` dosyayı o anda özgün görselden hazırlar ve saklamaz. |
| 4 | "Yeşil olsun" yazar, yeni görselde de aynı düğme çıkar. | Boyut, menüden yeni bir ayar seçilene kadar sohbette kalır. |
| 5 | "Bunu 500x250 yap" yazar. Aynı görsel hemen "500 × 250 indir" düğmesiyle gelir, altında "Görsel yeniden çizilmedi, kredi harcanmadı." yazar. | `chat` mesajın yalnızca boyut istediğini bir kuralla anlar. Yönlendiriciye sormaz, `media-jobs`'ta iş açmaz, yeni cevaba önceki görselin dosyasını bağlar. |

"+" menüsündeki mod kapatılana kadar açık kalır, başka bir sohbete geçince kapanır. Görsel modu açıkken model seçilmez, görsel kuralındaki model kullanılır.

**Bir şey ters giderse:**
- İstek içerik kurallarına takılırsa "Bu görseli oluşturamadım, istek içerik kurallarına takıldı. İsteği değiştirip yeniden deneyebilirsin. Kredin düşmedi." yazısını görür.
- Sağlayıcı hata verirse ya da süre dolarsa "Görsel oluşturulamadı. Kredin düşmedi." yazısını ve "Yeniden dene" düğmesini görür.
- Kredisi yetmezse metin sorusundaki gibi kredi uyarısını görür, isteği kutuda kalır.
- 9000x9000 gibi hazırlayamayacağım bir boyut yazarsa "Görseli bu boyutta hazırlayamıyorum." diye başlayan bir yazı görür. Görsel çizilmez ve kredi düşmez.
- Yazdığı boyuttaki dosya hazırlanamazsa "Dosya hazırlanamadı. Biraz sonra yeniden dene." yazısını görür ve düğmeye yeniden basabilir.
- Sayfayı yenilerse kart süreyi kaldığı yerden sayar ve görsel gelince görünür. Olay hiç gelmezse `chat-worker`'ın bekçisi 3 dakika sonra işin sonucunu `media-jobs`'tan okur.
- Misafir "Görsel oluştur"a basarsa "Görsel oluşturmak için üye ol" penceresi açılır. Yazıyla görsel isterse de aynı pencere açılır, mesajı kutuda kalır ve üye olunca gönderilir. Bu istek ücretsiz mesaj hakkını harcamaz.

**Bakılacak dosyalar:** [image-mode.tsx](../apps/web/components/image-mode.tsx), [image-answer.tsx](../apps/web/components/image-answer.tsx), [send_image.py](../services/chat/chat_service/application/send_image.py), [close_waiting_images.py](../services/chat/chat_service/application/close_waiting_images.py), [find_image_request.py](../services/model/model_service/application/find_image_request.py), [ADR 0015](adr/0015-gorsel-isleri-ve-dosyalar.md), [ADR 0018](adr/0018-yazidan-gorsel.md)

### Mesaja görsel ekleme

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | "+" menüsünden "Fotoğraf ekle"yi seçer. Görseli kutuya yapıştırabilir ya da pencereye sürükleyip bırakabilir. Bir mesaja en fazla beş görsel ekler. | Tarayıcı büyük görseli küçültür ve `media-jobs`'a yükler. `media-jobs` türüne ve boyutuna bakar, çekildiği yer gibi gizli bilgileri siler, şifreleyip depoya yazar. |
| 2 | Kutunun üstünde küçük resmi görür. Yükleme bitene kadar "Gönder" kapalıdır. İsterse görseli çarpıyla kaldırır. | Kaldırılan ya da hiç gönderilmeyen görsel 24 saat sonra silinir. |
| 3 | "Bu fotoğrafta ne var?" yazıp gönderir. Hiçbir şey yazmadan yalnızca görsel de gönderebilir. | `chat` görselin bu çalışma alanına ait olduğunu `media-jobs`'a sorar. Görselin token'ları tutar tahminine girer ve `billing` ona göre yer ayırır. |
| 4 | Görselini mesajının üstünde, cevabı altında görür. | `chat` görseli `media-jobs`'tan okuyup `model`'e verir. `media-jobs` görseli sohbete bağlar, sohbet silinince görsel de silinir. |
| 5 | Sonraki mesajda "ilk fotoğraftaki numara neydi" diye sorabilir. | Önceki mesajların görselleri de modele gider. |

**Bir şey ters giderse:**
- Görsel okuyamayan bir model seçiliyse "Örnek model görselleri okuyamıyor." yazısını ve "Otomatik'e geç" düğmesini görür. O modelle gönderemez.
- Yükleme başarısız olursa nedenini görselin altında görür. O görseli kaldırmadan gönderemez.
- Misafir "Fotoğraf ekle"ye basarsa "Fotoğraf eklemek için üye ol" penceresi açılır. Yazdığı metin üye olunca kutuda durur.

**Bakılacak dosyalar:** [use-attachments.ts](../apps/web/lib/use-attachments.ts), [attachment-tray.tsx](../apps/web/components/attachment-tray.tsx), [send_message.py](../services/chat/chat_service/application/send_message.py), [ADR 0021](adr/0021-gorsel-girisi.md)

### Eski bir konuşmayı bulma

Ayşe geçen ay Roma gezisini konuştuğunu hatırlar ama hangi sohbette olduğunu bilmez.

| Adım | Ayşe | Arkada |
|---|---|---|
| 1 | Kenar çubuğundaki kutuya "kolezyum" yazar. | Arayüz `chat`'ten başlıklarda ve mesajlarda ayrı ayrı arar. |
| 2 | "Başlıklarda" ve "Mesajlarda" bölümlerini görür. Mesajın eşleşen yeri koyu yazılır. | `chat` şifreli mesajları yeni sohbetten eskiye doğru çözüp bakar. Aranan metin hiçbir yere yazılmaz. |
| 3 | Sonuca basar. Sohbet o mesajda açılır, mesajın arka planı kısa süre renklenir. | Mesaj çok gerideyse arayüz oraya kadar eski mesajları yükler. |

**Çok mesajı varsa:** Arama en fazla 2 saniye sürer. Eski mesajlara bakılamadıysa sonuçların altında bu yazar.

**Bakılacak dosyalar:** [use-conversation-search.ts](../apps/web/lib/use-conversation-search.ts), [use-jump-to-message.ts](../apps/web/lib/use-jump-to-message.ts), [search_messages.py](../services/chat/chat_service/application/search_messages.py)

## 4. Sohbet silme

| Ne zaman | Ayşe ne görür | Arkada ne olur |
| --- | --- | --- |
| Silmeden önce | "Sohbet silinsin mi? Bunu geri alamazsın." sorusunu görür. | Henüz bir şey olmaz. |
| Onaylayınca | Sohbet listeden kalkar. | Sohbet silinmiş olarak işaretlenir. Akan bir cevap varsa durur. |
| 30 gün sonra | Bir şey görmez. | Sohbet, mesajları ve beğenileri kalıcı olarak silinir. |

Kullanım sayıları `usage`'da kalır, çünkü içinde mesaj yoktur.

**Bakılacak dosyalar:** [conversation-actions.tsx](../apps/web/components/conversation-actions.tsx), [manage_conversations.py](../services/chat/chat_service/application/manage_conversations.py), [cleanup.py](../services/chat/chat_service/adapters/cleanup.py)

## 5. Hesap silme

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Sol altta adına basıp "Hesabımı sil"i seçer. Onay vermediyse aynı seçenek onay ekranındadır. | Henüz bir şey olmaz. |
| 2 | Ne silineceğini okur. Ekran bunu geri alamayacağını ve aynı e-postayla ancak 25 gün sonra üye olabileceğini söyler. "Vazgeç" onu sohbete götürür. | Henüz bir şey olmaz. |
| 3 | "Hesabımı kalıcı olarak sil" düğmesine basar. | `account` parolasını son 5 dakikada girip girmediğine bakar. Girdiyse hesap hemen silinir ve 5. adıma geçilir. |
| 4 | Girmediyse Keycloak'ın sayfasında parolasını yeniden yazar ve silme ekranına döner. Ekran hesabın henüz silinmediğini söyler, düğmeye bir kez daha basar. | Açık kalmış bir bilgisayarda başkası hesabı silemesin diye parola istenir. |
| 5 | Açılış sayfasında "Hesabın silindi ve oturumun kapandı." yazısını görür. | Aşağıdaki tablo başlar. |

**Bir şey ters giderse:** Parolası doğrulanmazsa ya da silme başarısız olursa ekran nedenini söyler. Hesap durur, Ayşe yeniden deneyebilir. Ayşe panelin tek yöneticisiyse hesabını silemez, ekran önce başka birini yönetici yapmasını söyler.

### Sildikten sonra

| Ne zaman | Ayşe ne yaşar | Arkada ne olur |
| --- | --- | --- |
| Hemen | Oturumları kapanır. Açık kalan bir sayfa en geç 5 dakika içinde geçersiz olur. | `account` hesabı silinmiş sayar, Keycloak'taki girişi kapatır ve diğer servislere haber verir. |
| Birkaç saniye sonra | Sohbetleri kaybolur. | `chat` sohbetleri gizler ve akan cevabı durdurur. `usage` kayıtlardan kimliğini çıkarır, sayılar kalır. |
| 10 dakika sonra | Bir şey görmez. | Sohbetleri kalıcı silinmeye hazır olur. Saatte bir çalışan temizlik görevi siler. |
| 25 gün sonra | Aynı e-postayla yeniden üye olabilir. | Keycloak'taki kaydı silinir. `account`'taki adının yerine "Silinmiş kullanıcı" yazılır. |
| 3 yıl sonra | Bir şey görmez. | Kalan satırlar ve onay geçmişi silinir. |

**Keycloak o an çalışmıyorsa:** Hesap yine silinir. Girişi `account-worker` dakikada bir yeniden deneyerek kapatır.

### Geri gelmek isterse

| Ne zaman | Ne olur |
| --- | --- |
| İlk 25 gün | Eski hesabına giremez, aynı e-postayla yenisini de açamaz. Giriş ve üye olma sayfaları ona ne kadar beklemesi gerektiğini söyler. |
| 25 günden sonra | Aynı e-postayla üye olur, ama boş bir hesapla başlar. Eski sohbetleri geri gelmez. |

Silinen hesap geri alınamaz. Perplexity ve Spotify gibi bir geri dönüş süresi koymayı düşündüm, şimdilik koymadım (14 Aralık 2026).

**Bakılacak dosyalar:** [delete-account.tsx](../apps/web/app/hesap/sil/delete-account.tsx), [delete-account/route.ts](../apps/web/app/auth/delete-account/route.ts), [delete_account.py (account)](../services/account/account_service/application/delete_account.py), [deleted_accounts.py (chat)](../services/chat/chat_service/adapters/deleted_accounts.py), [DATA_RETENTION.md](DATA_RETENTION.md)

## 6. Yönetim paneline giriş

Bu akışta Ayşe bir admin. Panel siteden ayrı bir adreste açılır.

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Panelin adresini açar, karşısına doğrudan parola sayfası çıkar. | Oturumu olmadığı için panel onu Keycloak'ın sayfasına yollar. Sayfanın başlığı "Yönetim paneline giriş", "Üye ol" bölümü burada görünmez. |
| 2 | Parolasını yazar. Sitede oturumu açık olsa da parola sorulur. | Panel, parolanın bu giriş sırasında yazıldığına bakar. |
| 3 | Telefonundaki doğrulama uygulamasının gösterdiği 6 haneli kodu yazar. İlk girişinde önce telefonunu tanıtır: uygulamayı yükler, sayfadaki kareyi okutur ve çıkan kodu yazar. | Keycloak kodun girildiğini token'a yazar. Servisler her yönetici isteğinde buna bakar, kod girilmemişse isteği reddeder. |
| 4 | Katalogdaki modelleri durumları, fiyatları ve kurallarıyla görür. Modeli adına ya da koduna göre arar, listeyi duruma göre süzer. Bir modelin sayfasında "Dene" düğmesine basınca model kısa bir mesaja cevap verir, denemenin token sayısı ve tutarı da yazar. Aynı sayfada modeli onay vererek açar ya da kapatır. Bir kuralda kullanılan modeli kapatamaz, sayfa hangi kurallarda olduğunu yazar. Modelin adını, yeteneklerini ve token sınırlarını düzenler. Yeni model eklerken adını yazar, tanınan modelin bilgileri ve fiyatı forma kendiliğinden gelir. Fiyatı resmi sayfayla karşılaştırdığını işaretleyip kaydeder, model test durumunda başlar. Sağlayıcılar sayfasında her firmanın bu ayki harcamasını ve hata oranını görür, isterse bir firmanın bütün modellerini birlikte kapatır ve sonra birlikte açar. Aynı firmaya en çok üç API anahtarı ekler, her birinin bu ay ne harcadığını görür, birini kapatır ya da siler. Bir modeli açan son anahtarı kapatmak isterse sayfa önce hangi modellerin kapanacağını yazar. Bir modeli yalnızca seçtiği anahtarlarda kullandırabilir. Modelin fiyat geçmişini görür ve yeni fiyat ekler. Sağlayıcı fiyatını değiştirirse sistem bunu kendisi kaydeder ve Dashboard'un üstünde sarı bir kutuda gösterir. Ayşe "Gördüm" diyene kadar kutu kalır. Dashboard'da "Denemeler ve kontroller" satırına basınca paranın hangi işe ve hangi ölçüme gittiğini görür, oradan isteklerin tek tek kaydını açar. Sistem yeni fiyattan emin olamazsa kaydetmeden önce Ayşe'ye sorar. Sağlayıcı uzun girişte zam yapıyorsa sınırı ve zamlı fiyatları da yazar. Yeni fiyat hemen ya da seçtiği tarihte başlar, eski cevapların maliyeti değişmez. Kurallar sayfasında "Otomatik" seçilince hangi modelin cevaplayacağını ve yedeğini değiştirir. İsterse kod, çeviri, matematik gibi sekiz soru türünün her birine ayrı model verir, "Kapat" ile genel modele döner. İşlem geçmişinde kimin ne zaman neyi değiştirdiğini okur. Kullanıcılar sayfasında üyeyi arar, kredisini ve kredi hareketlerini görür. Üyeye nedenini yazarak kredi verir ya da verilen kredinin kalanını geri alır. Üyenin mesajlarını göremez. Gerekirse üyeyi engeller. Şikâyetler sayfasında üyelerin hangi modelin cevabını neden şikâyet ettiğini okur ve baktığını işaretler. Cevabın kendisini orada da göremez. Kota ve limitler sayfasında bugünkü harcamanın sınırlara ne kadar yaklaştığını görür ve sınırları değiştirir. | Panel, token'ında admin rolü olup olmadığına bakar. Siteye hiç girmemişse `account` profilini açar. |
| 5 | "Çıkış yap" düğmesine basar, parola sayfasına döner. | Keycloak'taki oturumu kapanır. Sitedeki oturumu da en geç 5 dakika içinde kapanır. Siteden çıkınca panel de aynı şekilde kapanır. |

Panel 1 saat boş kalınca ya da girişten 12 saat sonra kendiliğinden kapanır.

**Telefonunu kaybederse:** Sunucuya erişen biri bir komutla telefonunu ve parolasını siler, açık oturumları da kapanır. Ayşe "Parolanı mı unuttun?" bağlantısıyla yeni parola koyar, sonra panele girip yeni telefonunu tanıtır.

**Aynı tarayıcıda siteye başka bir hesapla girdiyse:** Sayfa hangi hesabın açık olduğunu yazar ve önce siteden çıkmasını ister.

**Admin olmayan biri girerse:** Ona kod sorulmaz. Giriş tamamlanır, ama yalnızca "Bu hesabın yönetim paneline yetkisi yok." yazısını ve çıkış düğmesini görür. Servisler de onun token'ıyla gelen admin isteklerini reddeder.

**Başka bir hesapla girmek isterse:** Keycloak'ın sayfasında "Başka bir hesapla giriş yap" düğmesine basar. Sitede açık olan önceki hesabın oturumu en geç 5 dakika içinde kapanır.

**Bakılacak dosyalar:** [access.ts](../apps/admin/lib/access.ts), [entrance.tsx](../apps/admin/app/entrance.tsx), [keycloak.ts](../packages/bff/src/keycloak.ts), [ADR 0012](adr/0012-web-giris-ve-oturum.md)

### İsteğin içerik denetimine takılması

Bu akışta Ayşe sıradan bir üye, isteği denetime takılıyor.

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Mesajını yazıp gönderir. | `chat` önce zorunlu onaya ve hız sınırına bakar, sonra `model`'in denetim ucuna sorar. Kredi henüz ayrılmaz, sohbete satır yazılmaz. |
| 2 | Kırmızı bir satırda isteğini otomatik bir denetimin durdurduğunu, kredisinin düşmediğini okur. Yazdığı metin kutusunda durur. | Engellenen istek modele hiç gitmez. `model` kaydı tutar: kanal, konu, kademe, puan ve zaman. Ayşe'nin kimliği ve mesajın metni kaydedilmez. |
| 3 | İsterse metnini değiştirip yeniden gönderir. | Yeni istek baştan denetlenir. |

**Hangi konuya takıldığı söylenmez.** Konuyu söylemek metni yumuşatıp eşiği deneyerek atlatmayı kolaylaştırırdı.

**Kendine zarar verme konusunda:** Hata satırının altında, ayrı ve sakin bir satırda ALO 183 Sosyal Destek Hattı'nın numarası görünür. Cümle koşulludur ("Bu konu seninle ya da bir yakınınla ilgiliyse"), çünkü yanlışlıkla engellenen birine bir durum atfetmemek gerekir. Eklediği görsel bu konuda engellenirse numara görselin hata satırının altında da çıkar.

**Misafirde:** Aynı akış işler, tek farkı ücretsiz hakkının düşmediğini okumasıdır. Denetim hak düşmeden önce çalışır.

**Görsel eklediyse ve denetim cevap vermiyorsa:** Görselin dosyası `media-jobs`'ta durduğu için onu `checkFiles` denetler. Mesajı gönderilmez ve görseli denetleyemediğimizi okur. Görseli kaldırıp mesajını gönderebilir ya da biraz sonra yeniden deneyebilir. Metin isteği bu durumda geçer.

**Bilinen eksikler:** Ayşe itiraz edemez, itiraz adresi henüz yok. Mesajın metni saklanmadığı için yanlış engellendiğini söylerse isteği sonradan incelenemez; itiraz kanalı açılınca metnin kopyasını kendisi iletecek.

### Bir üyeyi engelleme

Bu akışta Ayşe yönetici, Mehmet sistemi kötüye kullanan bir üye.

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | Mehmet'in sayfasında "Engelle" düğmesine basar. | Henüz bir şey olmaz. Kendi sayfasında bu düğme yoktur. |
| 2 | Üç nedenden birini seçip onaylar. | `account` engeli ve kimin koyduğunu kaydeder. Sonra Mehmet'in Keycloak'taki girişini ve oturumlarını kapatır. |
| 3 | Mehmet'in adının yanında, üye listesinde de "Engelli" yazısını görür. İşlem geçmişinin "Kullanıcılar" sekmesinde kaydı bulur. | Mehmet'in sohbetleri ve kredisi yerinde durur. |
| 4 | İsterse "Engeli kaldır" düğmesine basar. | Mehmet yeniden giriş yapabilir. |

**Mehmet yöneticiyse:** Engellenmez. Ayşe önce yönetici yetkisinin kaldırılması gerektiğini okur.

**Mehmet ne yaşar:** Açık sayfası en geç 5 dakika içinde çalışmaz olur. Giriş yapmak isteyince hesabının kapalı olduğunu okur. Engellenme nedeni ona gösterilmez.

**Keycloak o an çalışmıyorsa:** Engel kaydedilir ve Ayşe henüz uygulanmadığını okur. `account-worker` dakikada bir yeniden dener.

**Bilinen eksikler:** Mehmet başka bir e-postayla yeniden üye olabilir. Bunun için o adresin de kendisinin olması gerekir, çünkü yeni üye e-postasını doğruluyor. Giriş yapamadığı için hesabını kendisi silemez.

**Bakılacak dosyalar:** [block-user.tsx](../apps/admin/components/block-user.tsx), [block_user.py](../services/account/account_service/application/block_user.py), [blocks.py](../services/account/account_service/adapters/blocks.py)

### Sistem promptunu değiştirme

Sistem promptu, sohbetteki her cevabın başına eklenen ve modele nasıl davranacağını söyleyen metindir. Kullanıcı bu metni ve sürümünü hiçbir yerde görmez.

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | "Sistem promptları" sayfasında sürümleri görür. Her satırda sürümün durumu (yayında, önceden yayındaydı, taslak), notu ve uzunluğu yazar. | `model` sürümleri ve yayın geçmişini okur. Yayındaki sürüm en son yayına alınandır. |
| 2 | Sürümün satırındaki "Düzenle" düğmesine basar. Sayfa, kaydedince yeni bir sürüm oluşacağını ve eskisinin değişmeyeceğini söyler. "Yeni sürüm" düğmesi de aynı sayfayı yayındaki metinle açar. Metni değiştirir, neden değiştirdiğini not olarak yazar. Uzunluk yazarken sayılır, 500 token'ı geçen metin kaydedilmez. | `model` yeni sürümü sıradaki numarayla kaydeder ve denetim kaydına yazar. Sürüm yayına girmez, kullanıcılar onu görmez. |
| 3 | Sürümün sayfasında yayındaki sürümle farkı görür. "Dene" kartında bir model seçer, soru yazar ve cevabı tutarıyla görür. | Deneme gerçek modele gider ve ücretlidir. Tutarı `usage`'da yönetici harcaması olarak durur. |
| 4 | Soru setini yeni sürümle çalıştırır ve sonucunu "Soru setinin sonucu" kartına yazar. | Sonuç yazılmamış taslak yayına alınamaz. |
| 5 | "Yayına al" düğmesine basar. Onay penceresinde fark, not ve uzunluk yazar. Onaylar. | Yeni cevaplar hemen bu sürümle yazılır. O sırada süren cevaplar eski sürümle biter. Sürümün sonucu artık değişmez. |
| 6 | Yeni sürüm beklediği gibi çalışmazsa eski sürümün sayfasında "Yeniden yayına al" düğmesine basar. | Eski sürüm yeniden yayına girer. Kayıtlar silinmez, geçmişte hangi sürümün ne zaman yayında olduğu görünür. |

İşlem geçmişinde her adım kimin yaptığıyla birlikte yazar.

**Bakılacak dosyalar:** [prompt-screen.tsx](../apps/admin/components/prompt-screen.tsx), [new-prompt.tsx](../apps/admin/components/new-prompt.tsx), [managed_prompts.py](../services/model/model_service/adapters/managed_prompts.py), [eval_run.py](../scripts/eval_run.py)

### Modelleri soru setiyle karşılaştırma

Soru seti, modellere hep aynı biçimde sorduğum sorulardır. Hangi modelin ya da promptun daha iyi olduğuna bununla karar veriyorum.

| Adım | Ayşe ne yapar, ne görür | Arkada ne olur |
| --- | --- | --- |
| 1 | "Model test merkezi" sayfasında "Yeni sınav" düğmesine basar. Seti, promptun sürümünü, modelleri ve düşünme ayarlarını seçer. Her model için tahmini tutarı görür ve üst sınır yazar. | `model` tutarı aynı ayarlı son sınavdan hesaplar, öyle bir sınav yoksa kabaca tahmin eder. Bir sınavın ve bir ayın harcama sınırı vardır. |
| 2 | "Başlat" düğmesine basar. Listede her sınavın kaç soruyu bitirdiğini görür, isterse durdurur. | Soruları `model`'in worker'ı sorar. Sınır dolunca sınav durur. |
| 3 | Biten sınavın sayfasında cevapları, puanları, süreyi ve tutarı görür. Karşılaştırmak için bugünkü seçeneğin sınavını seçer. | Yalnızca aynı setin bitmiş sınavları seçilebilir. |
| 4 | "Cevapları okumaya başla" düğmesine basar. İki cevabı yan yana okur, hangisinin daha iyi olduğunu düğmeyle ya da 1, 2, 3 tuşlarıyla seçer. | Cevabın hangi modelden geldiği gizlidir ve taraflar sorudan soruya değişir. Her karar hemen kaydedilir, okuma sonra sürdürülebilir. |
| 5 | Okumayı bitirir ve sonucu görür. | Kural kazananı söyler. Aday yeterince önde değilse bugünkü seçenek kalır. Eksik bir şey varsa karar yerine nedeni yazar. |

**Bakılacak dosyalar:** [new-eval.tsx](../apps/admin/components/new-eval.tsx), [eval-reading.tsx](../apps/admin/components/eval-reading.tsx), [eval-verdict.tsx](../apps/admin/components/eval-verdict.tsx), [eval_decision.py](../services/model/model_service/domain/eval_decision.py)
