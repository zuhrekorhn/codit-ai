# Yol haritası

Her fazın sonunda gösterilebilir bir çıktı olur. Faz numaraları işin konusunu gösterir. 16 Aralık'tan itibaren işleri numara sırasıyla değil, aşağıdaki [çalışma sırasıyla](#çalışma-sırası) yapıyorum. İşlerin ayrıntısı GitHub panosundadır: https://github.com/users/zuhrekorhn/projects/2 (her faz bir milestone; Faz 3–10 için bir üst issue, içinde kontrol listesi).

1. **Sözleşmeler ve kararlar.** Olay şemalarının düzeltilmesi, OpenAPI taslakları, RabbitMQ topolojisi, dış kararların soru listeleri. Çıktı: onaylı `contracts/` klasörü.
2. **Platform iskeleti.** CI ve pre-commit, docker-compose (PostgreSQL, Redis, RabbitMQ, Keycloak, Traefik, LiteLLM, izleme), `libs/platform` (log, izleme, veritabanı, outbox, tüketici, HTTP istemcisi), servis iskeletleri. Çıktı: tek komutla ayağa kalkan, birbirini görebilen boş servisler.
3. **Uçtan uca ilk mesaj.** Giriş ve onay ekranı, chat ve model servisleri, tek model, streaming, durdurma, kullanım olayı, hesap silme işleyicileri, beğeni butonları. Çıktı: giriş yapan kullanıcının sohbet edebildiği ekran, mesajın izi Grafana'da.
4. **Çoklu model ve katalog.** Admin'den model ekleme ve pasifleştirme, 4 metin modeli, model seçici, yedek modele geçiş, Türkçe eval seti v0. Çıktı: **ilk demo**.
5. **Kredi ve ücretsiz deneme.** Kredi defteri, rezerv/kesinleştir akışı, ücretsiz ilk mesaj ve kötüye kullanım korumaları, kayıt sonrası sohbetin hesaba bağlanması, staging ve yedekleme. Yöneticiler için iki adımlı giriş de bu fazda (#306): paroladan sonra telefondaki uygulamanın kodu istenecek. Dışarıdan gerçek kullanıcı almadan önce bitmiş olacak.
6. **Admin analiz paneli.** Model, kullanıcı ve güne göre kullanım, maliyet, hata oranı, alarmlar. Panelde "Yöneticiler" sayfası (#305) da bu fazın işi, ama onu alan adından sonraya erteledim. Bu sayfada yönetici e-postasıyla yeni yönetici ekleyecek ve yetki kaldırabilecek. Son yönetici kendini kaldıramayacak, her değişiklik işlem geçmişine yazılacak. Fiyat tablosu taslağı (para birimi ADR 0006'daki karara göre).
7. **Router v1 ve değerlendirme seti.** "Otomatik" seçeneği, iş türü × zorluk tablosu, genişletilmiş Türkçe eval seti.
8. **Görsel üretimi.** Asenkron iş akışı, medya depolama, görsel girişi. Önce OpenAI ile başlıyorum, fal.ai sonra eklenecek.
9. **Ödeme ve fatura.** Sanal POS test ortamı, sonra canlı. e-Arşiv entegrasyonu, mutabakat.
10. **Yayın hazırlığı.** Nihai KVKK metinleri, içerik denetimi, güvenlik taraması, yük testi, canlıya çıkış.

Yayın sonrası: video üretimi, PDF/doküman yükleme, router v2 (beğeni verisiyle), kendi GPU'larımızda vLLM, kurumsal plan, ajan özellikleri.

## Çalışma sırası

16 Aralık'ta sırayı yönetimin isteklerine göre değiştirdim. Yönetim önce ChatGPT'nin gerçek API ile kaliteli çalışmasını, sonra ChatGPT ile görsel üretimini ve her şeyin panelden yönetilmesini istiyor. Önceliğim kalite, sonra maliyet.

Krediyi ikiye böldüm. Defter, rezerv ve günlük fren görselden önce geliyor, çünkü görsel her işten önce kredi izni istiyor. Paketler ve abonelik ise ödemeyle birlikte geliyor, çünkü satış başlamadan işe yaramıyorlar. Bu bölme görseli öne alıyor, sonradan sökeceğim geçici bir sınır yazmam da gerekmiyor.

Faz numaralarını değiştirmedim, çünkü issue'lar, milestone'lar ve diğer belgeler bu numaraları kullanıyor. Sırayı adım olarak ayrıca yazdım. Bir adım birden fazla fazdan iş alabiliyor.

1. **ChatGPT'yi kaliteli çalıştırmak** (Faz 4). Çıktı: varsayılan modeli gerçek olan, kalitesi denenmiş sohbet. **Bu adımı 18 Aralık'ta bitirdim.**
   - Paneldeki alan adlarını teknik bilgisi olmayan birinin de anlayacağı hale getirmek. Bunu bitirdim.
   - Luna'nın panelde boş kalan önbellek fiyatlarını girmek ve bağlam penceresini Sol gibi 400.000 yapmak. Bunu bitirdim.
   - İlk gerçek modelin kalan denemeleri (#249) ve panel ekranlarının son denemesi (#247). Hesapladığım maliyeti token sayısı ve resmi fiyatla elle karşılaştıracağım. İkisini de bitirdim.
   - Varsayılan model ve misafir kuralını sahte modelden gerçek modele geçirmek. Önce Luna'ya geçirdim, sınavdan sonra (#313) ikisini de Terra yaptım.
   - Uzun girişte zamlanan fiyat kademesi. Bazı modellerde giriş belli bir uzunluğu geçince fiyat artıyor. Bunu bitirdim (#311).
   - 200 soruluk Türkçe set (#313) ve soruları modele soran basit bir betik. 160 soruyu dört hazır setten, 20 açık uçlu soruyu MT-Bench'ten aldım, 20 soruyu kullanıcılarımın soracağı işlerden yazdım. Cevabı belli olan 160 soruyu betik puanlayacak. Kalan 40 soruda iki cevabı hangi modelden ya da ayardan geldiğini görmeden yan yana okuyup "A, B ya da eşit" diyeceğim. Düşünme ayarını (`none` ya da `low`) ve varsayılan modeli bu sonuca göre seçeceğim.
   - Yük dengelemenin temeli. Sağlayıcı "çok istek geldi" derse ya da kısa süreli bir hata verirse `model`, cevap başlamadan aynı modeli bir kez daha deniyor. Bunu LiteLLM'de aynı adla duran, biri hep hata veren iki sahte hesapla denedim ve 100 isteğin hepsi cevaplandı. İsteği reddeden sağlayıcıda (`400`, `422`) yedeğe geçmemek de bu işteydi. Bunu bitirdim (#312).
   - OpenAI hesabının dakikalık istek ve token sınırını öğrenmek. Panele erişimim yok, ama sınır her cevabın başlığında yazıyor. Üç modelde de dakikada 10.000 istek gönderebiliyorum. Token sınırı Luna'da dakikada 10 milyon, Terra ve Sol'da 4 milyon. Bunu bitirdim.
   - Düşünme ayarını modele özel yapmak. Ayar artık katalogda duruyor, panelden seçiliyor ve kullanım kaydına yazılıyor. Sol'u da üyelere açtım, yalnızca elle seçiliyor. Bunu bitirdim (#314).
   - ADR 0010'u düzeltmek. Karar, harcama tavanını sağlayıcının panelindeki limite bırakıyordu, ama o panele erişimim yok. Bunu #312 ile birlikte bitirdim. Sınır `billing`'de olacak.
2. **Harcamayı panelde görmek** (Faz 6'nın ilk kısmı). Çıktı: bugün ne harcandığını ve hangi isteğin hata verdiğini gösteren iki sayfa. **Bu adımı 19 Aralık'ta bitirdim.**
   - `usage` sözleşmesinin küçük hali (#15), Dashboard ve API istek kayıtları. Veriler zaten toplanıyor, eksik olan okuma ucu ve ekran.
   - Bugün kayda girmeyen harcamaları eklemek (#400–#407). "Dene" istekleri, başarısız denemeler, yarıda kalan düşünme ve kopan bağlantı. Kesin bilemediğim tutarı tahmin edip nedeniyle birlikte göstereceğim.
   - LiteLLM üzerinden görsel denemesi. Bunu bitirdim (#350). Kare bir görsel düşük kalitede 0,025, orta kalitede 0,044 dolar tuttu. 4. adımın fiyatı ve kredi izni #52'ye yazdığım bu ölçümlere dayanacak.
   - Sahte modelle yerel yük denemesi. Bunu bitirdim (#315). `chat`'in tek kopyası aynı anda en fazla 200 cevap üretiyor, sınır artık ayardan geliyor. 1.000 eşzamanlı cevap için iki `chat`, dört `model` ve üç LiteLLM kopyası yetti. Ölçümler [infra/load-test/README.md](../infra/load-test/README.md) dosyasında. 1.000 kişilik hedefi bu sayılarla planlayacağım ve denemeyi sunucuda tekrarlayacağım.
   - `usage` sözleşmesini yazarken, bir cevabın birden fazla ücretli çağrı yapabileceğini baştan hesaba katmak. Web araması, özet ve görev türü tahmini ek ücret getirecek, bugünkü tablo mesaj başına tek çağrı tutuyor.
3. **Kredinin çekirdeği** (Faz 5). Çıktı: kredisi ya da günlük fren dolunca duran sohbet.
   - `billing` sözleşmesi (#14), kredi defteri, rezerv ve kesinleştirme.
   - Yeni üyeye bir kez verilen hoş geldin kredisi. Bu olmadan kredi açıldığı gün hiçbir üye mesaj gönderemez.
   - Günlük harcama freni. Platformun günlük tutarı dolunca üye de misafir de yeni istek başlatamayacak. Misafir bugün `billing`'e hiç uğramıyor, frene o da bağlanacak ve sayaç tek olacak. Parası ödenmiş ama yarıda kalmış cevaplar da sayılacak. Ücretsiz kullanımın ayrı ve daha küçük bir sınırı olacak, yoksa birkaç sahte hesap herkesin hakkını bitirebilir.
   - Kredinin doğru kaldığını gösteren kontroller: her gece defter kontrolü, süresi dolan rezervin kapanması, kuyrukta bekleyen olay sayısı ve hesap silinince `billing`'in ne yapacağı.
   - Kodu yazmadan önce kapatacağım eski notlar (#49): `billing.events` kuyruğunda biriken olaylar, rezervi hemen iptal eden uç ve üyenin mesajında rezerv numarasının yeniden zorunlu olması.
   - Panelde Kullanıcılar ile Kota ve limitler. Elle kredi verme de burada olacak.
4. **OpenAI ile görsel üretimi** (Faz 8, #52). Çıktı: sohbette oluşturulan ve sohbette görünen görsel.
   - `media-jobs` sözleşmesi (#16), servisin kendisi, dosya depolama, hesap silinince dosyaların silinmesi ve sohbette "Görsel oluştur" modu.
   - Görsel isteği hata alınca kendiliğinden tekrarlanmayacak. Yoksa aynı görsele iki kez para ödenebilir.
   - İlk gün iki karar: uzun süren görsel işinin sohbette nasıl duracağı (ADR 0011 bu kararı buraya bırakmıştı) ve dosyaların tek sahibi. Üretilen görselle kullanıcının yükleyeceği görsel aynı depoyu, aynı dosya kimliğini ve aynı silme kuralını kullanacak.
   - Şema bugün planı olmayana görsel izni vermiyor. Paketler 7. adımda geleceği için o zamana kadar kredisi olan her üye görsel oluşturabilecek.
   - `media.failed` olayına fiyat bilgisi (#52) ve kuyrukta biriken silme olaylarının işlenmesi.
   - Kullanıcı görselin yaklaşık kaç kredi tutacağını oluşturmadan önce görecek.
5. **Sistem promptları ve web araması** (Faz 7'nin ilk kısmı). Çıktı: güncel soruya kaynak göstererek cevap veren sohbet.
   - Önce panelde Sistem promptları sayfası. Her değişiklik yeni bir sürüm olacak ve eskisine dönülebilecek.
   - Sonra web araması. Önce OpenAI'ın kendi aramasını deneyeceğim, çünkü ayrı bir anahtar istemiyor. Arama açılınca promptun "internete erişimin yok" satırı da değişecek ve küçük soru setini yeniden çalıştıracağım. Kaynaklar ve arama ücreti için alanları sağlayıcıdan bağımsız yazacağım. Başka bir arama servisine geçmem kolay olacak.
6. **Panelin kalanı, sonra daha akıllı sohbet** (Faz 6 ve 7). Çıktı: yayından önce açılabilecek bütün menüleri dolu panel ve modeli kendisi seçen sohbet. En büyük adım bu, bu yüzden önce panel maddelerini, sonra sohbet maddelerini bitireceğim.
   - Kodlama, çeviri ve özetlemede yeni sorular ve Terra ile Sol'un ikinci karşılaştırması (#243), soru setinin çalıştırıcısı (#250) ve ekranı olan Model test merkezi.
   - Sağlayıcılar sayfası. Anahtarın açtığı modeller listelenecek, fiyatlar LiteLLM'in herkese açık listesinden dolu gelecek, ben resmi sayfayla karşılaştırıp onaylayacağım. Kayıtlı fiyatlar bu listeyle düzenli karşılaştırılacak ve kendiliğinden güncellenecek. Sistemin emin olamadığı değişiklik bana sorulacak (ADR 0019).
   - Maliyet, Analitik ve raporlar ve Önbellek yönetimi sayfaları. Önbellek düzeni de (#241) burada.
   - Uzun sohbeti özetleme, görev türü tahmini (#242), otomatik model seçimi (#51), sohbet başlıklarında arama (#240), mesajların içinde arama (#800), sohbete görsel ekleme ve görseli kullanıcının yazdığı boyutta verme (#902, Faz 8'in kalanı). Otomatik seçimi açmadan önce tahmini canlıda yalnızca kaydedeceğim, seçimi etkilemeyecek.
   - İki yılı dolan ham kullanım kayıtlarının silinmesi.
   - Yarıda kalan cevabın düşünme tutarını gerçek cevapların ortalamasından tahmin etmek (#412, bitti), ilk Claude modeline hazırlık (#754, kodu bitti) ve yedek modele geçişin kalanı (#239, bitti). Bunları anahtar beklemeden sahte sağlayıcıyla yazdım, gerçek modelle denemesi anahtar gelince yapılacak.
7. **Paketler, teslim ve yayın** (Faz 5'in kalanı, Faz 9 ve 10, #53 ve #54). Çıktı: şirket içinde kullanılabilen, sunucuya kurulmuş ürün. Kalan işleri 27 Aralık'ta sunucudan önce, sunucuda ve rafta diye üçe böldüm. Ayrıntısı [7. adım: sunucudan önce](#7-adım-sunucudan-önce) bölümünde başlıyor.

Bir adımın işlerinin tam listesi ve durumu aşağıda, [şu an buradayız](#şu-an-buradayız) bölümünden başlıyor.

### Şu an buradayız

**Hedef: şirket içi kullanıma tam teslim.** Halka açık yayın bundan sonra gelecek. Avukat ve POS cevapları teslimi bekletmiyor, onları bekleyen işleri rafa aldım.

7. adımdayım, sunucudan önceki işlerin sekizincisindeyim: her servise ayrı RabbitMQ kullanıcısı (#1117). Teslime kalan işler aşağıdaki "7. adım: sunucudan önce" ve "8. adım: sunucuda" bölümlerinde, yapılış sırasıyla duruyor.

### 7. adım: sunucudan önce

Sunucu gelmeden yerelde bitirebileceğim işler. **10 işten 6'sı bitti, 2'si sürüyor, 2'si bekliyor.** Yedinci iş bitti, sistem artık sunucuya kurulabilir. Sekizinci işi sunucuyu kurmadan önce bitireceğim. Son iki iş satışla ilgili, teslimi bekletmiyorlar.

| Sıra | İş | Durum |
|---|---|---|
| 1 | #329 E-posta doğrulama ve hoş geldin kredisinin sırası | ✅ Bitti (#991, #992, #993). Gerçek e-posta sağlayıcısı 8. adımda |
| 2 | #368 İçerik denetimi ve panel ayarları | 🔄 Yazacağım kod bitti. Görsel eşikleri şimdilik ölçülmeden kalıyor. Engel kayıtlarının saklama süresi avukatı bekliyor (#19), itiraz adresi rafta |
| 3 | #997 Üyelik ve misafir sınırlarını panelden ayarlamak | ✅ Bitti. #966 da bu işin içindeydi |
| 4 | #306 Yöneticiler için iki adımlı giriş | ✅ Bitti. Yöneticiler ilk girişlerinde telefonlarını tanıtacak |
| 5 | #305 Yöneticiler sayfası ve #341 Sistem sağlığı sayfası | ✅ Bitti. #1078, #1079 ve #1080 de bu işin içindeydi |
| 6 | #369 Servisler için daha az yetkili ikinci veritabanı kullanıcısı | ✅ Bitti (#1104, #1105). Issue'nun kasa kısmı 8. adımda |
| 7 | #998 Sunucu hazırlığı: canlı ayarlar, yedekleme ve devir belgesi | ✅ Bitti (#1109–#1116). Kurulum `docs/KURULUM.md`'de, devir `docs/DEVIR.md`'de |
| 8 | #1117 Her servise ayrı RabbitMQ kullanıcısı | 🔄 Üç PR'ın ilki bitti (#1125). Kullanıcılar ve izinler (#1126), sonra servislerin geçişi (#1127) kaldı. Sunucuyu kurmadan önce bitecek |
| 9 | #359 ödeme tabloları, #324 planlar ve #361 ödeme ekranları | ⬜ Bekliyor. Sahte ödeme sayfasıyla deneyeceğim. İlk satıştan önce bir üyenin günlük payını %25'e indireceğim (#966) |
| 10 | #362 plan değişikliği, #364 gelir ekranı ve #365 bildirim e-postaları | ⬜ Bekliyor. #362'nin iade kısmı ile #364'ün mutabakat ve #365'in kampanya kısmı rafta |

#1117'yi yaparken `chat` ile `model`'in aynı Redis parolasını kullandığını fark ettim. Onları ayırmak için #1130'u açtım. Acelesi yok, sırasını sonra belirleyeceğim.

### 8. adım: sunucuda

Sunucu ve alan adı gelince yapacaklarım. Erişim yalnızca şirkete açık kalacak. **Tam teslim bu bölümün sonunda tamamlanıyor.** 7 işin hepsi bekliyor.

| Sıra | İş | Durum |
|---|---|---|
| 1 | #329 Gerçek e-posta sağlayıcısı | ⬜ Bekliyor. Kurulumla birlikte bağlanacak (karar 31 Aralık), çünkü e-posta gitmeden kimse üye olamıyor ve ilk yönetici panele giremiyor. Kullanıcı adı, parola ve şifreli bağlantı gerekiyor |
| 2 | #326 Deneme sunucusu ve HTTPS | ⬜ Bekliyor. Önce canlıdaki dosya deposunu seçmem gerekiyor (ADR 0016) |
| 3 | #369 Ana anahtarı kasaya taşıma | ⬜ Bekliyor. Yedeklemeden önce geliyor, geri yüklemeyi son anahtar düzeniyle denemem gerekiyor |
| 4 | #327 Yedekleme ve geri yükleme denemesi | ⬜ Bekliyor |
| 5 | #328 Sunucuda izleme ve kayıt süreleri | ⬜ Bekliyor |
| 6 | #342 Bildirimler ve alarmlar | ⬜ Bekliyor |
| 7 | #370 Güvenlik taraması ve son yük testi | ⬜ Bekliyor |

### Rafta: halka açılmadan önce konuşulacaklar

Bu işler şirket içi teslimi bekletmiyor. Halka açılmaya karar verilince sırayla konuşacağız.

**Hukuk ve veri.** Nihai hukuki metinler (#367), silinen sohbetlerin eğitim verisi olarak saklanması (#332) ve sohbet içeriğini görme yetkisi (#343). #332'de şimdiki sohbetler deneme sayılıyor, silme kuralları değişmiyor. Konuşulacak öneri şu: yalnızca izin veren kullanıcının mesajının, kişisel bilgileri temizlenmiş bir kopyası saklansın ve bu panelden açılıp kapansın. #343'te genel sohbet okuma yetkisini şimdilik yazmıyorum.

**Ödeme.** Test POS'u (#360), e-Arşiv faturası (#363), canlı POS (#366), #362'nin iade kısmı, #364'ün günlük mutabakat kısmı ve #365'in kampanya e-postaları.

**İçerik denetimi.** Engellenen isteğin kaydında kişi ve çalışma alanı yok (#368), çünkü konu ile puanı bir kişiye bağlamak özel nitelikli kişisel veri saklamak olurdu. Bu yüzden "şu çalışma alanı sürekli engelleniyor" sorusunu cevaplayamıyoruz ve yanlış engellendiğini söyleyen birinin isteğini sonradan inceleyemiyoruz. Tekrarlayan ihlalin üye engellemeyi (#974) beslemesi gerekirse kaydı olayla `usage` servisine göndermek gerekecek. 28 Aralık'ta böyle bırakmaya karar verdim. Yüklenen görselin eşikleri de ölçülmedi. Cinsellik ve kendine zarar verme konularında metin ölçümünden kopyaladım, çünkü o konular görselde de aynı kategorilere bakıyor. Şiddette kopyalayamadım: sağlayıcı `illicit` kategorilerini yalnızca metne uyguluyor, görselde şiddeti `violence` kategorileri veriyor. Bunu 28 Aralık'ta fark ettim, o güne kadar şiddet konusu görsel kanalında panelde açık görünüyor ama hiçbir görseli engellemiyordu. Eşlemeyi kanal başına ayırdım ve görsel eşiğini temkinli seçtim (0,70), yani masum bir fotoğrafı engellemektense şiddet içeren bir görseli kaçırmayı seçtim. Görseli gerçekten ölçmek ayrı bir iş, 28 Aralık'ta şimdilik ölçmemeye karar verdim.

Yüklenen görselde çocukların istismarına ve nefret söylemine sağlayıcı hiç bakmıyor, o iki konu o kanalda hiçbir zaman denetlenmiyor. Bu geçici bir kesinti değil. Kendi yazacağım bir sınıflandırıcı bu işi çözmez, çünkü bu tarama hash eşlemesiyle yapılıyor. Yola çıkmadan önce ya üçüncü taraf bir tarama bağlayacağım ya da görsel yüklemeyi sınırlayacağım. Buna karar vermeden dışarıdan kullanıcı almayacağım. Reddedilen görseli hiç saklamıyorum, bu kararın gerekçesi de burada: içeriğini bilmediğim, denetime takılmış bir dosyayı bilerek saklamak hem bu riski hem de özel nitelikli veri saklama riskini üstlenmek olurdu. İtiraz kanalı, sözleşmedeki yasak içerik başlığı ve aydınlatma metnindeki denetim aktarımı #367'de duruyor. Engellenen isteklerin panel ekranı olmadan yanlış engellemeyi göremiyorum, şirket içi dönem bunu ölçmek için en iyi fırsat. Eşlemede üç yer geniş duruyor: `violence` içindeki çıplak `illicit` yasa dışı olan her tavsiyeyi, `hate` içindeki çıplak `harassment` sert yazılmış her şikâyet mektubunu, `self_harm` içindeki `self_harm_intent` de niyet cümlelerini kapsıyor.

**Açılış.** Gerçek Turnstile anahtarı ve yeni misafir sınırları (#331), içerik denetimindeki itiraz adresi (#368), denetimin reddettiği görsellere ayrı bir saatlik sınır (#368, bugün sayılmıyorlar ve çok deneyen biri OpenAI sınırını doldurabilir), e-postayla gelen veri talebi (#990), kullanıcının verisini ekrandan indirmesi (#330), OpenAI sınırını gerçek modelle ölçme (#452, ücretli, onay isteyeceğim), birden çok sunucu (#451) ve canlıya çıkış (#371).

### Adımların işleri

Her adımın işleri GitHub'da ayrı ayrı açık. İşler fazların üst issue'larına (#48–#54) bağlı, ayrıntıları ve bitti ölçütleri kendi içlerinde yazıyor. Koyu yazılıp ⬜ ile işaretlenen işler açık, diğerleri kapandı. 7. adımın açık işlerinin sırası yukarıdaki üç bölümde duruyor.

| Adım | Durum | İşler |
|---|---|---|
| 1. adım — ChatGPT'yi kaliteli çalıştırmak | ✅ 6/6 bitti | #247, #249, #311, #312, #313, #314 |
| 2. adım — Harcamayı panelde görmek | 🔄 21/22 bitti | **#15** ⬜, #315, #333, #350, #400, #401, #402, #403, #404, #405, #406, #407, #415, #416, #418, #420, #426, #429, #430, #431, #432, #433 |
| 3. adım — Kredinin çekirdeği | 🔄 9/10 bitti | **#14** ⬜, #316, #317, #318, #319, #320, #321, #322, #323, #325 |
| 4. adım — OpenAI ile görsel üretimi | 🔄 7/8 bitti | **#16** ⬜, #351, #352, #353, #354, #355, #356, #357 |
| 5. adım — Sistem promptları ve web araması | ✅ 3/3 bitti | #344, #345, #346 |
| 6. adım — Panelin kalanı ve daha akıllı sohbet | 🔄 30/33 bitti | #239, #240, #241, #242, #243, #250, **#334** ⬜, #335, #336, #337, #338, #339, #340, #347, #348, **#349** ⬜, #358, #412, #800, #804, #902, **#903** ⬜, #904, #933, #934, #937, #938, #939, #943, #944, #945, #946, #948 |
| 7. adım — Paketler, teslim ve yayın | 🔄 90/113 bitti | #305, #306, **#324** ⬜, **#329** ⬜, **#332** ⬜, #341, **#343** ⬜, **#359** ⬜, **#360** ⬜, **#361** ⬜, **#362** ⬜, **#363** ⬜, **#364** ⬜, **#365** ⬜, **#366** ⬜, **#367** ⬜, **#368** ⬜, **#369** ⬜, **#370** ⬜, **#371** ⬜, **#452** ⬜, #953, #954, #955, #958, #959, #960, #963, #964, #965, #966, #969, #972, #974, #975, #978, #979, #980, #981, #986, #988, **#990** ⬜, #991, #992, #993, #997, #998, #999, #1001, #1002, #1005, #1006, #1007, #1011, #1013, #1015, #1017, #1019, #1020, #1021, #1025, #1026, #1028, #1033, #1034, #1035, #1036, #1037, #1038, #1039, #1040, #1041, #1042, #1043, #1044, #1056, #1059, #1061, #1062, #1063, #1064, #1065, #1071, #1072, #1073, #1074, #1075, #1076, #1077, #1078, #1079, #1080, #1092, #1093, #1094, #1095, #1096, #1100, #1104, #1105, #1109, #1110, #1111, #1112, #1113, #1114, #1115, #1116, **#1117** ⬜, #1125, **#1126** ⬜, **#1127** ⬜, **#1130** ⬜ |
| Sunucu hazır olunca | ⬜ Bekliyor | **#326** ⬜, **#327** ⬜, **#328** ⬜, **#342** ⬜, **#451** ⬜ |
| Alan adı belli olunca | ⬜ Bekliyor | **#331** ⬜ |
| Diğer anahtarlar gelince | ⬜ Bekliyor | **#244** ⬜, **#245** ⬜, **#246** ⬜, #754 |
| Yayından sonra | ⬜ Bekliyor | **#330** ⬜ |

Sözleşme issue'ları (#14, #15, #16) bilerek açık duruyor. Her birinin son maddesi o servisin kalan uçlarını bekliyor. Sistem sağlığı sayfasını (#341) sunucu listesinden çıkarıp sunucudan önceki işlere aldım, yerelde yazabiliyorum. İlk Claude modelinin hazırlığını (#754) da anahtarı beklemeden sahte sağlayıcıyla yazdım.

### Dışarıdan bir şey bekleyen işler

- **Claude, Gemini ve DeepSeek anahtarları gelince:** modelleri panelden ekleyeceğim (#244), soru setini onlarda da çalıştıracağım (#245), başka sağlayıcının modeline geçişi gerçek modelle deneyeceğim ve ilk demoyu yapacağım (#246). Geçişin kodunu (#239) ve ilk Claude modelinin hazırlığını (#754) anahtarı beklemeden sahte sağlayıcıyla yazdım. 26 Aralık'taki karara göre bu anahtarlar gelmeyecek, bu yüzden hiçbir işi onları bekleyerek durdurmuyorum.
- **Muhasebeci cevap verince:** fiyatın para birimi ve kur kararı (ADR 0006). Ödeme tablolarını bu karar değişince bozulmayacak biçimde yazacağım.

### Panelin menüleri

Yönetim panelde 18 menü istiyor. İçi boş menü açmayacağım, her menü arkasındaki iş bitince görünecek.

| Menü | Ne zaman | Not |
|---|---|---|
| Dashboard | 2. adım | Harcama, istek sayısı, hata oranı ve modele göre döküm |
| Analitik ve raporlar | 6. adım | Kullanım verisi birikince kullanıcıya göre ve daha ayrıntılı raporlar. Modele göre harcamayı Dashboard'a öne aldım |
| Modeller | **Bitti** | Uzun giriş fiyatını, anlaşılır alan adlarını ve düşünme ayarını ekledim |
| Sağlayıcılar | 6. adım | O zamana kadar model, adı yazılarak panelden eklenebiliyor. Yeni anahtar erken gelirse bu sayfayı öne alırım |
| Yönlendirme kuralları | **Bitti** | Görev türüne göre kurallar 6. adımda eklenecek |
| Model test merkezi | 6. adım | Aynı soruyu birkaç modele sorup cevap, süre ve maliyeti yan yana gösterecek |
| Sistem promptları | 5. adım | Metin panelden değişecek, soru setinden geçen sürüm yayına alınacak |
| Önbellek yönetimi | 6. adım | Önbelleğin ne kadar kullanıldığı ve ne kazandırdığı |
| Kullanıcılar | 3. adım | Elle kredi verme de burada olacak |
| Organizasyonlar | Yayın sonrası | Kurumsal müşteriler, kurumsal planla birlikte |
| Abonelik paketleri | 7. adım | Satış ödemeyle başlayacağı için ondan hemen önce |
| Maliyet ve gelirler | 6. ve 7. adım | Maliyet 6. adımda, gelir ödemeyle birlikte |
| Kota ve limitler | 3. adım | Günlük harcama freni ve kullanıcı sınırları |
| Sistem sağlığı | **Bitti** | Servislerin, worker'ların, altyapının ve kuyrukların anlık durumu. Alarmlar sunucuda gelecek (#342) |
| API istek kayıtları | 2. adım | Mesaj içeriği görünmez, yalnızca sayılar, süre ve hata |
| Bildirimler ve alarmlar | Sunucu hazır olunca | Maliyet, hata oranı ve duran servis alarmları |
| Güvenlik ve yetkiler | 7. adım | Yöneticiler sayfası (#305) |
| Şikâyetler | **Bitti** | Yönetimin listesinde yoktu, içerik denetimi için ben ekledim (#368) |
| İşlem geçmişi | **Bitti** | Her yeni servisin işlemleri kendi adımında eklenecek |

### Teknik özellikler

Yönetimin gönderdiği dokuz özelliğin bugünkü durumu ve yeri:

| Özellik | Ne işe yarar | Durumu ve yeri |
|---|---|---|
| Token estimation | Cevaptan önce maliyeti tahmin eder | **Çalışıyor.** Gerçek modelle de karşılaştırdım (#249) |
| Request deduplication | Aynı isteğin iki kez ücretlenmesini önler | Sohbette **çalışıyor**. Görsel için 4. adımda |
| Prompt cache | Tekrar gönderilen metni ucuza okutur | Kısmen çalışıyor. Fiyatlarını girdim, düzeni 6. adımda (#241) |
| Budget guard | Harcamayı durdurur | Misafirde günlük mesaj sınırı var. Dolar freni 3. adımda |
| Adaptive timeout | Modele ve görev türüne göre bekleme süresi seçer | Şu an her modelde 60 saniye. Düşünen modeller sınavda bu süreye sığdı, bu yüzden modele özel süre eklemedim. Görselde sağlayıcı 180 saniye beklenir, OpenAI'ın yazdığı üst sınır (#354) |
| Smart compression | Uzun sohbeti özetleyip kısaltır | **Çalışıyor.** Sohbet dolunca eski mesajların yerine özetleri gidiyor (#347, ADR 0020) |
| Parallel execution | Birbirini beklemeyen işleri aynı anda yapar | Farklı kullanıcıların cevapları zaten aynı anda üretiliyor. Aynı soruyu birkaç modele birden sormak 6. adımda, Model test merkezinde |
| Load balancing | Aynı modelin yükünü farklı sağlayıcı hesaplarına dağıtır | Temelini iki sahte hesapla kurdum, yük denemesi 2. adımda. İkinci gerçek hesap gelince bir anahtar ve bir kayıt eklemem yetecek. OpenAI'ın sınırı anahtara değil hesaba ait, bu yüzden aynı hesabın üç anahtarı kapasiteyi artırmıyor |
| Semantic cache | Benzer soruya hazır cevap verir | Yayından sonra, tekrar eden soru gerçekten çoksa. Yalnızca kullanıcının kendi eski sorularına bakacak ve güncelliğini yitiren cevabı kullanmayacak. Erken eklersem yanlış cevap verme riski kazancından büyük olur |

### Token, dolar ve kredi

- **Token**, modelin okuduğu ve yazdığı metnin ölçüsü. Sayısını her cevapta sağlayıcı bildiriyor.
- **Dolar**, o token'lar için sağlayıcıya ödediğim tutar. Token sayısını modelin fiyatıyla çarparak buluyorum.
- **Kredi**, kullanıcının gördüğü birim. Dolar tutarını tek bir oranla krediye çeviriyorum. Oran panelden değişiyor (#958).

Sağlayıcının fiyatı değişince panelden o modele yeni fiyat ekleyeceğim. Kredi oranı ve planlar aynı kalacak, yalnızca o modelin mesajı daha az ya da daha çok kredi tutacak. Eski kayıtlar değişmeyecek, çünkü her kullanım kaydı kendi günündeki fiyatı taşıyor. Sağlayıcının faturasını göremediğim için kendi toplamımı LiteLLM'in hesapladığı maliyetle karşılaştıracağım.

### Bu sıra için verdiğim kararlar

- **Harcama frenini `billing` tutacak.** Kredi, plan izni ve günlük fren tek yerde duracak. Sağlayıcının paneline erişimim olmadığı için asıl harcama sınırı bu olacak. Görsel üretimi de ilk günden gerçek rezervle çalışacak.
- **Cevap, ayrılan krediden pahalıya gelirse** kullanıcının kalan kredisi kadarını düşeceğim, farkı platform gideri olarak yazacağım. Kullanıcı eksi bakiyeye düşmeyecek.
- **Cevap uzunluğunun sınırını kredi gelince koyacağım.** Rezerv, modelin yazabileceği en uzun cevaba göre açılıyor. Bugünkü 128.000 token sınırıyla tek bir Sol mesajı 1.280 kredi ayırırdı. Sınırı 16.000 token'a, Sol, Luna ve Terra'nın bağlam penceresini de 280.000'e çektim (#314, #317). Pencere aynı kalsaydı girişe daha çok yer açılır ve uzun sohbet zamlı fiyata girerdi. Bu uzunluk sayfalarca metin demek, günlük kullanımda cevabı kısaltmaz.
- **Görselin maliyetini token'dan hesaplayacağım.** OpenAI görseli token başına ücretlendiriyor ve tutar görselin kalitesine, boyutuna göre değişiyor. Abacus da krediyi hizmetin güncel fiyatıyla orantılı düşüyor. Kullanıcı bizde token görmeyecek, yalnızca krediyi görecek. Şu anki şemalar ve servis sözleşmeleri görsel başına sabit fiyat bekliyor, 4. adımın başında onları değiştireceğim. `media-jobs` şeması da fal.ai'nin çalışma biçimine göre yazılmıştı, onu da OpenAI'a uyduracağım.
- **Görsel istekleri de LiteLLM'den geçecek.** OpenAI anahtarı tek yerde kalıyor. Bunu ADR 0010'a yazdım.
- **Sistem promptu panelden değişecek.** Her değişiklik yeni bir sürüm olacak. Sürümü soru setiyle deneyip yayına alacağım, gerekirse eskisine döneceğim. Bunu 22 Aralık'ta bitirdim (#344). Metin artık `model`'in veritabanında duruyor.
- **Organizasyonlar yayından sonraya kalıyor.** Veriler ilk günden çalışma alanına bağlı ve üyelik tablosu hazır, bu yüzden sonradan eklemek tasarımı bozmuyor. Asıl iş davet, ortak kredi, üye çıkarma ve kimin hangi sohbeti göreceği. Bugünkü kurala göre bir alanın her üyesi o alandaki bütün sohbetleri görür, kurumsal müşteride bunu ayrıca kararlaştırmam gerekiyor. Bütün servislere dokunan büyük bir iş olduğu için önce görseli ve web aramasını bitiriyorum. Şimdiden ek bir şey yapmam gerekmiyor, çünkü her alanda tek kişi var ve eksik bilgiler ilk davetten önce kayıpsız doldurulabiliyor.
- **Yük dengelemeyi LiteLLM yapacak, ikinci denemeyi `model` başlatacak.** LiteLLM hata veren hesabı kısa süre dinlendiriyor, bu yüzden ikinci deneme büyük olasılıkla diğer hesaba gidiyor. Bunu #312'de sahte hesaplarla gördüm. İkinci gerçek hesap gelince dağıtılacak modeller `config.yaml`'a kendi adlarıyla yazılacak, çünkü `openai/*` kaydında bozuk hesap dinlendirilmiyor. LiteLLM'i çoğaltmayı, kendi dağıtım kodumu ve istek kuyruğunu yük denemesi gerektiğini göstermeden eklemeyeceğim.
- **API anahtarları sunucuda kalıyor.** Yönetimin menü listesinde anahtar girme ekranı yok, mimari kural da anahtarın yalnızca LiteLLM'de durmasını istiyor. Panelden model eklenecek, anahtar girilmeyecek.

Başlangıç değerlerini rakiplerin planlarına bakarak seçtim. Yönetim ürünü görüp yorum yaptıkça değiştireceğim:

| Konu | Başlangıç değeri |
|---|---|
| Kredi oranı | 1 dolarlık kullanım 1.000 kredi. Panelden değişiyor (#958). Bu tablodaki kredi sayıları bu orana göre |
| Temel plan | Ayda 10 dolar, 6.000 kredi ve görsel üretimi. Görsel panelden kapatılabilecek (#324) |
| Pro plan | Ayda 20 dolar, 13.000 kredi ve görsel üretimi |
| Ek paket | 10 dolar, 6.000 kredi. Kredisi 12 ay geçerli olacak, süre panelden değişecek (#324) |
| Hoş geldin kredisi | Yeni üyeye bir kez 500 kredi. Bize en fazla 0,50 dolar tutuyor. Panelden kapatılabiliyor ve miktarı değişiyor (#953) |
| Günlük harcama freni | Geliştirme döneminde 5 dolar. Yayında beklenen günlük maliyetin üç katı |
| Ücretsiz kullanımın günlük sınırı | 2 dolar. Misafir mesajları ve hoş geldin kredisi buna sayılacak |
| Soru setinde karar kuralı | Pahalı seçeneği, betiğin puanladığı 160 soruda en az 11 ya da okuduğum 40 soruda en az 12 soru farkla kazanırsa seçeceğim. Diğer bölümde aynı farkla geride kalmaması da gerekiyor. Daha küçük fark şans olabilir |
| Sınavda Terra ve Sol'un düşünme ayarı | İkisi de `low`. Her ayarı denemek maliyeti ve okuyacağım cevap sayısını katlardı |
| Sınavın harcama sınırı | 10 dolar. Betik bu sınıra gelince kendiliğinden duracak |
| Varsayılan model ve misafirin modeli | `gpt-6.1-terra`, `low` düşünme ayarıyla. Yedeği Luna. Luna'yı açık farkla geçti. Sol okumada 11 soru öndeydi ama 12 soruluk sınırı geçemedi, üstelik daha pahalı |

Fiyat tablosu taslağını yüzde 20 KDV ve ödeme komisyonuyla yeniden hesapladım. Fiyatların KDV dahil olduğunu, komisyonun da yüzde 2,5 ile 5 arasında kalacağını varsaydım. Üye kredisinin tamamını harcarsa bize kalan tutar şöyle:

| Paket | Fiyat | KDV'den sonra | En fazla model maliyeti | Bize kalan |
|---|---|---|---|---|
| Temel | 10 dolar | 8,33 dolar | 6 dolar | 1,83 ile 2,08 dolar |
| Pro | 20 dolar | 16,67 dolar | 13 dolar | 2,67 ile 3,17 dolar |
| Ek paket | 10 dolar | 8,33 dolar | 6 dolar | 1,83 ile 2,08 dolar |

Sunucu gideri bu hesapta yok. KDV oranını ve komisyonu ödeme adımından önce muhasebeciyle netleştireceğim. Panel, girilen fiyattan bize kalan tutarı kendisi hesaplıyor ve zarar varsa uyarıyor. Plan fiyatları, kredi miktarları ve günlük fren panelden değişiyor. Kredi oranı da panelden değişiyor. Defter sabit birimde kaldığı için oran yalnızca ekrandaki sayıyı değiştiriyor, kullanıcıların elindeki kredinin değeri aynı kalıyor.

## Sprint takvimi

Sprintler birer haftadır, tarihler tahminidir. 15 Aralık'ta takvimi gerçek hızıma göre, 16 Aralık'ta da yeni sıraya göre yeniden yazdım. İlk planda 10 Ocak'ta olmayı beklediğim yere 14 Aralık'ta geldim. Yine de sonraki adımlara pay bıraktım, çünkü görsel, kredi, sunucu ve ödeme işlerini ilk kez yapacağım. Web araması, sohbet özeti ve yeni panel menüleri eklendiği için bitiş Şubat sonundan Nisan'ın ilk yarısına kaydı. Altıncı adıma bir hafta, ödeme ve yayına iki hafta pay koydum. 3. adım bitince takvimi gerçek hızıma göre yeniden hesaplayacağım.

| Sprint | Tarih | İş |
|---|---|---|
| 1 | 7–13 Ara | Faz 1, Faz 2 ve Faz 3'ün ilk dilimi. **Bitti.** |
| 2 | 14–20 Ara | Faz 3'ün kalanı, admin paneli, model seçici ve üye olmadan ücretsiz mesaj **bitti**. Haftanın kalanında 1. adım: alan adları, Luna'nın ayarları, uzun giriş fiyatı, yük dengelemenin temeli ve 200 soruluk sınav |
| 3 | 21–27 Ara | 1. adımın kalanı. 2. adım: Dashboard, API istek kayıtları, görsel denemesi ve yerel yük denemesi |
| 4–5 | 28 Ara – 10 Oca | 3. adım: kredinin çekirdeği ve günlük harcama freni |
| 6–7 | 11–24 Oca | 4. adım: OpenAI ile görsel üretimi |
| 8–9 | 25 Oca – 7 Şub | 5. adım: sistem promptları ve web araması |
| 10–12 | 8–28 Şub | 6. adım: panelin kalanı, sonra daha akıllı sohbet |
| 13–14 | 1–14 Mar | 7. adım: dışarıdan kullanıcı almanın şartları ve paketler |
| 15–16 | 15–28 Mar | 7. adım: ödeme ve fatura |
| 17–18 | 29 Mar – 11 Nis | 7. adım: yayın hazırlığı |

Sunucu işleri hazır olunca araya gireceği için tabloda yok. Araya girdiği hafta sonraki adımlar o kadar kayar.

Takvimin dışarıdan gelecek bilgilere bağlı kısımları var. Bu bilgiler gecikirse o işler de gecikir, hızlı çalışmam bunu değiştirmez.

- **API anahtarları:** OpenAI anahtarı geldi, ilk beş adım ona dayanıyor. Claude, Gemini ve DeepSeek anahtarları gelince dört modeli ve **ilk demoyu** (4.13–4.15) bir hafta içinde yapmayı planlıyorum. Otomatik model seçimi sağlayıcıları karşılaştıracağı için bu anahtarlar gelmeden tam bitmez.
- **Sunucu ve alan adı:** Staging, e-posta, alarmlar ve gerçek Turnstile anahtarı bunları bekliyor.
- **Sanal POS ve e-Arşiv bilgileri:** Ödeme bunları bekliyor. KDV oranı ve ödeme komisyonu da bu adımdan önce netleşecek. Sona kalmasının bir nedeni de bu.
- **Hukuki metinler ve saklama süreleri:** Danışmanın cevapları gelene kadar süreler ve onay listesi geçici. Dışarıdan kullanıcı almadan önce nihai halleri hazır olacak. Cevapların gelmesi uzun sürebileceği için soruları erken iletmem gerekiyor (#19). Kredi ve görsel bu cevapları beklemiyor, çünkü dışarıdan kullanıcı yok.

### Faz 4'ün dilimleri

Ayrıntılı liste #48'de, alt issue'lar #232–#250 ve #311–#315.

- **Dilim A (bitti):** Admin modeli yönetir. Denetim kaydı, katalog, fiyat ve kural uçları, admin paneli.
- **Dilim B (bitti):** Kullanıcı modeli seçer, yönetim görür. Model seçici hazır, yönetime ara gösterimi yaptım (#248). Gelen istekleri yukarıdaki sıraya işledim.
- **Dilim C:** 200 soruluk set ve basit betiği 1. adımda. 60 soruluk sete ihtiyaç kalmadı, çünkü çoğunu bu sınavla yaptım. #243'te az kalan türlerden yeni sorular yazıp Terra ile Sol'u yeniden karşılaştıracağım. Çalıştırıcı, sohbet başlıklarında arama ve görev türü tahmini 6. adımda. Yedeğe geçişin hata kuralları 1. adımda, kalanı 6. adımda.
- **Dilim D (sırada):** Gerçek modeller ve demo. Önce tek gerçek model 1. adımda. Önbellek düzeni 6. adımda, dört model ve soru setinin sonuçları anahtarlar gelince.

OpenAI anahtarı geldiği için Dilim D'nin ilk işini Dilim C'nin önüne aldım. Dört modeli birden eklemeden önce tek modeli deniyorum, çünkü sahte modeller gerçek bir sağlayıcının nasıl davrandığını göstermiyor.

`billing`, `usage` ve `media-jobs` API'lerini (1.13–1.15) kendi adımlarının başında yazacağım. `usage`'ın rapor uçlarını iki kısma böldüm: Dashboard ve istek kayıtları 2. adımda, kalan raporlar 6. adımda. Kod yazarken öğrendiklerim onları değiştirebilir (9 Aralık kararı).

## Dış kararlar

Yönetim, e-ticaret sorumlusu, muhasebeci, avukat ve KVKK danışmanından gelecek kararlar ve en geç hangi fazdan önce gelmeleri gerektiği issue #19'da (1.18) takip edilir.
