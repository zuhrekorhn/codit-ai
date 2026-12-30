# admin

Yönetim paneli. Modelleri, fiyatları ve yönlendirme kurallarını buradan yönetiyorum. Next.js, TypeScript ve Tailwind ile yazılıyor. Düğme gibi ortak parçalar `packages/ui` paketinden, oturum ve Keycloak ile konuşan ortak sunucu kodu `packages/bff` paketinden geliyor.

Şu an admin giriş yapınca Dashboard'da harcamanın özetini görüyor. Katalogdaki modelleri görüyor, yeni model ekleyebiliyor, bir modeli deneyebiliyor, açıp kapatabiliyor ve bilgilerini düzenleyebiliyor. Fiyatları ve yönlendirme kurallarını değiştirebiliyor, yapılan değişiklikleri işlem geçmişinde okuyabiliyor.

## Çalıştırmak

Node.js 26 gerekir. Ayarlar kökteki `.env` dosyasından okunur: `ADMIN_URL`, `ADMIN_SESSION_SECRET`, `GATEWAY_URL`, `KEYCLOAK_ISSUER` ve `KEYCLOAK_PANEL_CLIENT_SECRET`. Örnekleri `.env.example`'da. Giriş için Keycloak, gateway ve `account` da açık olmalı.

Repo kökünde:

```
npm ci               # paketleri kurar
npm run dev:admin    # http://localhost:3002 adresinde açar
```

Site aynı anda `npm run dev` ile 3000'de açık kalabilir. Kontrol komutları iki uygulamayı da denetler, listesi [apps/web/README.md](../web/README.md) dosyasında.

## Kim neyi görüyor

Giriş sitedekiyle aynı adımlardan geçer, onları [apps/web/README.md](../web/README.md) anlatıyor. Girişten sonra panel token'daki bilgilere bakar:

| Durum | Ne görür |
|---|---|
| Giriş yapmamış | Doğrudan Keycloak'ın parola sayfası |
| Girişi tamamlanamamış | Hata yazısı ve "Giriş yap" düğmesi. Parola sayfasına kendiliğinden dönmez, çünkü hata sürerse tarayıcı iki sayfa arasında dönüp dururdu |
| Admin değil | Yetkisi olmadığını söyleyen yazı ve çıkış düğmesi |
| Admin, ama profili açılamamış | "Tekrar dene" ve çıkış düğmeleri |
| Admin | Panelin içi |

Yeni yazılan her sayfa, veri okumadan önce `loadAdmin()` çağırmalı ve sonuç `ready` değilse `Entrance` ekranını göstermeli. Servislere ulaşan istemciyi yalnızca `loadAdmin()` veriyor ve onu yalnızca admin için veriyor. Kontrolü unutan bir sayfa bu yüzden veri de okuyamaz. Bu kontrolü ortak çerçeveye (`layout.tsx`) koymadım, çünkü Next.js sayfalar arasında gezerken çerçeveyi yeniden çalıştırmıyor. Asıl kontrolü yine servisler yapar, admin olmayan bir token'a `403` dönerler.

Siteye hiç girmemiş bir admin'in token'ında `uid` ve `wids` bulunmaz. Giriş sırasında `account`'ta profili açılır ve token yenilenir. Admin olmayan kullanıcı için profil açılmaz.

## Ekranların düzeni

Menü geniş ekranda solda, telefonda üstte durur. Her sayfanın başlığını ve düğmelerini `Panel` çizer. Düğmeler `actions` ile verilir ve hep başlığın sağında çıkar, yeni bir sayfa onları başka yere koymamalı. Düzeni LiteLLM, Langfuse ve Shopify'ın panellerine bakarak kurdum.

Model listesi bir tablo. Arama modelin adına ve koduna bakar, büyük ve küçük harf ayırmaz. Dar ekranda sağlayıcı ve kurallar tabloda görünmez, onlar modelin sayfasında yazar.

Modelin sayfasında bilgiler konularına göre kartlarda durur. Dene, düzenle ve aç düğmeleri başlığın sağındadır, kapatma "⋯" menüsündedir. Son işlemin sonucu başlığın altında yazar.

Alanların ekrandaki adları ve açıklamaları `lib/field-text.ts` içinde. Formlar, modelin sayfası ve işlem geçmişi adları oradan okur, bir adı değiştirmek için yalnızca o dosya değişir.

Formlar konularına göre bölümlere ayrılır, alanlar geniş ekranda iki sütun olur. Düğmeler ve kaydedememenin nedeni ekranın altındaki çubukta durur, uzun formda da hep görünür.

## Dashboard

Panelin ilk sayfası. Seçilen günlerde ne kadar harcandığını, önceki döneme göre değişimi ve harcamanın kime gittiğini gösterir. Sayıları `usage` servisi hesaplar, panel yalnızca yazar. Düzeni OpenRouter, LiteLLM ve Langfuse'un harcama sayfalarına bakarak kurdum.

- En üstte sarı bir kutu çıkabilir (#337). Kutuda sağlayıcının değiştirdiği fiyatlar eski ve yeni tutarıyla yazar, "Gördüm" denince kalkar. Sistemin emin olamadığı fiyatta "Doğru, kaydet" ve "Yanlış, eski fiyat kalsın" düğmeleri çıkar, karar verilene kadar kutu kalır. Fiyat kontrolü bir gündür yapılamadıysa ya da bir modelin fiyatı listede yoksa bunlar da burada yazar. Kodu `components/price-changes.tsx` ve `components/price-change-item.tsx` dosyalarında.
- Sahte modeller hiçbir sayıya girmez, çünkü onlara para ödemiyorum. Sayıları Sağlayıcılar sayfasındaki "Sahte modelleri gör" bağlantısındadır. Modeller okunamazsa sahteler ayrılamaz, sayfa bunu üstte söyler.
- Tarih aralığı adreste durur. Hazır aralıklar `aralik`, elle yazılan tarihler `baslangic` ve `bitis` değerleriyle gelir. Günler Türkiye saatine göredir.
- "Bu ay", geçen ayın aynı sayıda günüyle karşılaştırılır. Diğer aralıklar hemen önceki aynı uzunluktaki dönemle karşılaştırılır. Önceki dönemde kayıt yoksa yüzde yazmaz.
- Tutarı öğrenilemeyen kayıt varsa harcama "En az" diye başlar.
- Harcama toplanabilen üç parçaya ayrılır: üyeler, misafir ile hata ve tekrarlar, denemeler ve kontroller. Sonuncusu panelden yapılan denemeler, soru setleri ve mesajın görsel isteyip istemediğine bakan küçük isteklerdir. İstek başına tutarda yönetici denemeleri yoktur.
- Günlük harcama çubuk grafikte görünür. Bugünün çubuğu soluktur, çünkü gün sürüyor. Grafiği kütüphanesiz çizdim, tek seri için bir pakete gerek yok. "Tablo olarak göster" aynı günleri tabloya çevirir. Klavyede Tab grafiğe bir kez uğrar, günler arasında ok tuşlarıyla gezilir. Tek günlük aralıkta grafik çıkmaz.
- Modellerin en pahalısı üsttedir. Yedeğe geçilen istekte her modelin harcaması kendi satırındadır, istek cevabı veren modelde sayılır. Model adları okunamazsa yerlerinde kimlikleri yazar.
- Kayda girmeyen harcamalar sayfanın altında yazar.
- Servis okunamazsa 0 değil, hata görünür. Yalnızca önceki dönem okunamazsa sayfa yine açılır.

## Analitik ve raporlar

Seçilen günlerde isteklerin ne kadar sürdüğünü, neden hata verdiğini ve kimin ne kadar kullandığını gösterir (#335). Yönetici denemeleri, soru setleri ve sahte modeller sayılmaz.

- İstek ve hata sayıları Dashboard'un ucundan, süreler ve hata nedenleri `usage`'ın `performance` ucundan, kullanıcılar `workspaces` ucundan gelir. Biri okunamazsa sayfanın kalanı açılır.
- "Tipik süre" ortancadır. Süre, cevabın tamamının bitmesine kadar geçen süredir. "Yavaş süre" 20 cevaptan 1'inin aştığı süredir ve ölçüm 20'den azsa yazmaz, çünkü o zaman tek bir cevabın süresi olurdu.
- Üyelerin adını `account` bilir. Hesabını silen üyenin adı orada bir süre daha durur. Panel onu tek satırda göstermez, sayılarını "Silinmiş hesaplar" satırına ekler.
- Satırları `lib/analytics.ts` hazırlar. Gün, model ve kullanıcı tabloları aynı satırlarla CSV olarak iner (`app/analitik/indir/route.ts`). Dosya Türkçe Excel'e göre yazılır ve formül çalıştıramaz. Veriler tam okunamazsa dosya verilmez, sayfa bunu söyler. Kullanıcı raporunda üyelerin adı olduğu için kimin indirdiği önce işlem geçmişine yazılır (`lib/report-downloads.ts`). Kayıt yazılamazsa o rapor inmez. Başka bir sitedeki bağlantı rapor indiremez.

## Maliyet

Seçilen günlerde sağlayıcılara ne ödendiğinin dökümü (#334). Toplam Dashboard'dakiyle aynıdır, çünkü ikisi de aynı uçtan gelir.

- Harcama ne için ödendiğine göre metin, görsel ve web araması olarak ayrılır. Modelin türü ve firması katalogdan okunur, `usage` bunları bilmez. Bu yüzden katalog okunamazsa yalnızca toplam, grafik ve model satırları görünür.
- Web araması satırı yalnızca kullanıcı cevaplarındaki aramalardır. Yönetici denemesinin araması ayrı kaydedilmiyor, metnin içinde kalıyor.
- Firma tablosundan bir firmaya basınca sayfa yalnızca onu gösterir. Diğer firmaların modelleri `exclude_model_id` ile çıkarılır, servis en çok 100 modeli çıkarabiliyor. Modeli belli olmayan kayıtlar hiçbir firmaya sayılmaz.
- Yedeğe geçilen istekte ilk modelin tutarı kendi satırındadır. 26 Aralık 2026'dan önceki isteklerde cevabı verenin satırındaydı, firma tablosu bunu yazar. İlk modele tıklayınca açılan listede o istek de çıkar.
- Ay sonunda faturayla karşılaştırmak için ham kayıtları UTC ay sınırıyla toplamak gerekir. Özet Türkiye gününe göre tutulduğu için bu sayfadaki tutar ay sınırında üç saat kayar.

## Önbellek yönetimi

Modele gönderilen metnin ne kadarının sağlayıcının önbelleğinden ucuza okunduğunu ve bunun ne kazandırdığını gösterir (#339). Sayılar Dashboard'un ucundan gelir, kazancı `usage` her kayıtta o anki fiyatla hesaplar.

- Pay, yalnızca önbellek sayısı bilinen kullanıcı cevaplarının girişine bölünür. Görseller, yarıda kesilen cevaplar, yönetici denemeleri, soru setleri ve sahte modeller girmez.
- Kazançtan önbelleğe yazmanın ek ücreti düşülür. Yazılan metin sonra okunmazsa sonuç eksi olur ve sayfa bunu "ek maliyet" diye yazar.
- Sayfada ayar yok. Önbellek kendiliğinden çalışıyor, isteğin düzenini kod belirliyor. Önbellek fiyatı modelin sayfasından değişir.
- Önbellek düzenini #241 ile değiştirdim. Öncesiyle karşılaştırmak için sayfa önceki dönemin payını da yazar. #241 yalnızca modele sığmayacak kadar uzun sohbetleri ve GPT-6.2'nin web aramalı isteklerini etkiler, bu yüzden toplam payda küçük bir fark yapar.

## Model eklemek

Yeni model test durumunda eklenir, admin açana kadar kullanıcılar onu kullanamaz. Eklendikten sonra modelin sayfası açılır. Sağlayıcıdaki model adı yanlış yazıldıysa "Dene" bunu söyler, ad model açılmadan önce düzenleme formundan düzeltilebilir. Katalogdan model silinmez, yalnızca kapatılır.

Formun başında tür seçilir: Metin ya da Görsel. Görsel, LiteLLM'den geçen OpenAI modelidir ve token başına ücretlenir. Onda token sınırı, düşünme ayarı ve yetenek sorulmaz, fiyatta yalnızca okuma ve yazma ücreti vardır. fal.ai'nin görsel başına ücretlenen görseli ve video henüz eklenemiyor.

### Fiyat kontrolü

Tanınan modelin fiyatı LiteLLM'in listesinden dolar. Panel aynı modelin fiyatını OpenRouter'dan da okur. İkisi aynıysa bunu yazar ve başka bir şey sormaz. Farklıysa farklı ücretleri yan yana gösterir ve resmi sayfaya bakıldığını işaretlemeyi ister. Model OpenRouter'da yoksa, OpenRouter'a ulaşılamazsa ya da fiyat elle değiştirilirse de aynı kutu çıkar.

### Boyut tablosu

Görsel modelinin her oran (kare, yatay, dikey) ve kalite (düşük, orta) için bir satırı vardır. Satırda sağlayıcıya giden boyut ve görselin token'ı yazar. Görselin tutarı bu token'dan hesaplanır, kullanıcıya gösterilen tutar ve ayrılan kredi de buradan çıkar. Modelin sayfası her satırın bir görselde ne tutacağını gösterir. "Tabloyu düzenle" bütün tabloyu birlikte kaydeder.

Gerçek modelle ölçülmeyen satıra tahmin yazılır ve "ölçüldü" işareti boş kalır. Açık modelde her satır ölçülmüş olmalı, yoksa model açılmaz ve tablo kaydedilmez. Ölçmek için "Dene" o satırla çalıştırılır, sonuç sağlayıcının saydığı token'ı tablodakiyle karşılaştırır. Tablosu boş `gpt-image-2.6-flare` modelinde #350'nin ölçtüğü üç satır dolu gelir.

İstek kendiliğinden tekrarlanmaz. Cevap yolda kaybolursa ekran önce model listesine bakmayı söyler, çünkü model eklenmiş olabilir. Aynı istek ikinci kez gönderilse bile ikinci model açılmaz, servis kodun kullanıldığını söyler.

## Sağlayıcının anahtarları

Sağlayıcının sayfasında kayıtlı anahtarlar adı, bu ayki harcaması ve açık olup olmadığıyla listelenir (#909). Bir sağlayıcının en çok üç anahtarı olur. Yeni anahtar tablonun üstündeki düğmeyle eklenir. Ad değiştirme, anahtar değiştirme, kapatma ve silme satırın sonundaki "⋯" menüsündedir. Düzeni OpenAI ve LiteLLM'in anahtar sayfalarındaki gibi kurdum.

Kapatılacak ya da silinecek anahtar bir modeli açan son anahtarsa servis işlemi yapmaz, pencerede o modelleri yazıp bir daha sorarım. Model bir kuralda kullanılıyorsa işlem hiç yapılmaz, hangi kural olduğu yazar.

Anahtarın kendisi hiçbir yerde gösterilmez. Harcamayı `usage` toplar. Hangi anahtardan gittiği o gün kaydedilmeyen harcama ve silinen anahtarların harcaması "Diğer" satırındadır, böylece satırların toplamı sağlayıcının harcamasını verir. Zaten kayıtlı bir anahtar ikinci kez eklenemez. Sağlayıcının reddettiği anahtarın yanında "Çalışmıyor" yazar. İstekler 30 dakika diğer anahtarla gider, sonra durumu yeniden "Açık" olur ve anahtar bir daha denenir. Yine reddedilirse yazı geri gelir. Liste `components/provider-keys.tsx`, istekler `lib/saved-keys.ts` dosyasında.

### Hangi model hangi anahtarda

Modellerin altındaki tablo hangi modelin hangi anahtarda kullanıldığını gösterir (#904). Anahtarın açtığı her model işaretli gelir, istemediğimin işaretini kaldırırım. Anahtarın açmadığı modelin yerinde çizgi vardır, orası işaretlenemez.

- Değişiklik tıklayınca hemen kaydedilir. Kaydedilmeden kutu değişmez.
- Model tek bir anahtarda kaldıysa yanında "Yedeği yok" yazar. Kapalı anahtar yedek sayılmaz.
- Son işareti kaldırırken pencere modelin kullanıcılara kapanacağını yazar ve sorar.
- Liste sağlayıcıdan geldiği için yavaştır. Sayfa onu beklemeden açılır, tablo sonra dolar (`components/key-models.tsx`, `lib/key-models.ts`).

## Modeli denemek

Modelin sayfasındaki "Dene" düğmesi modele kısa, sabit bir mesaj gönderir ve cevabı süresi, token sayıları ve tutarıyla gösterir. Tutar bilinmiyorsa `0` yerine bilinmediği yazar. Sayıları LiteLLM tahmin ettiyse tutarın tahmini olduğu da yazar. Gerçek modelde her deneme ücretlidir, düğmenin üstüne gelince bu yazar. Bu yüzden istek kendiliğinden tekrarlanmaz, deneme sürerken ikinci istek de gitmez. Servis modeli 20 saniye bekler. Tarayıcı 40 saniye bekler, çünkü servisten önce vazgeçseydi asıl sonuç kaybolurdu. Cevap yolda kaybolursa ekran, denemenin modele gitmiş olabileceğini söyler. Görsel modelinde "Dene" bir menü açar, tablonun her satırı yaklaşık ücretiyle orada durur. Seçilen satırla kısa, sabit bir tarifle tek görsel istenir ve sonuçta görsel, token'lar ve tutar görünür. Görsel saklanmaz, tarayıcı onu yalnızca o sayfada Blob adresiyle gösterir. Bu yüzden panelin güvenlik kuralı (CSP) görsele yalnızca kendi adresimizi ve `blob:`'u açar, `data:` açılmaz. Servis görseli en fazla 25 saniye bekler. Sağlayıcı token sayısını göndermezse sayılar tablodan gelir ve tutarın tahmini olduğu yazar. fal.ai'deki model henüz denenemiyor, onda düğme çıkmaz.

## Modeli açmak ve kapatmak

Açmadan önce her seferinde bir onay penceresi çıkar. Pencerede fiyat ve o sayfadaki son denemenin sonucu yazar. Denenmemiş bir model de açılabilir, pencere yalnızca denenmediğini söyler.

Bir yönlendirme kuralında kullanılan model kapatılamaz. Sayfa hangi kurallarda olduğunu baştan yazar ve kapatma menüsünü göstermez. Sayfa açıldıktan sonra model bir kurala girerse servis `409 model_in_use` döner, kurallar o zaman pencerede yazar.

## Modeli düzenlemek

Form yalnızca değişen alanları gönderir. Sistemdeki sabit adı, sağlayıcı, geçit ve tür hiç değişmez. Sağlayıcıdaki model adı yalnızca model test durumundayken değişir. Fiyatın kendi formu var.

### Düşünme ayarı

Bu ayar, modelin cevaptan önce ne kadar düşüneceğini söyler. Seçenekleri Belirtilmedi, Düşünmesin, Kısa ve Orta. Servise sırayla `null`, `none`, `low` ve `medium` olarak gider. Belirtilmedi seçilirse istekte ayar bulunmaz ve firmanın varsayılanı kullanılır.

Her model her değeri desteklemez. Desteklenmeyen bir ayar kaydedilirse o modelden kimse cevap alamaz. Bu yüzden ayar değiştiyse form önce modele yeni ayarla kısa bir deneme gönderir. Model cevap verirse bütün değişiklikler kaydedilir. Hata verirse ya da boş cevap dönerse hiçbiri kaydedilmez ve nedeni yazar. Ayar değişmediyse deneme yapılmaz, çünkü gerçek modelde her deneme ücretlidir. Deneme başarılı olup kaydetme başarısız olursa yeniden basınca yalnızca kaydetme tekrarlanır. Bu denemenin tutarı da gizli kalmaz. Kaydedince açılan model sayfasında, kaydedilemezse hatanın yanında yazar.

Deneme modelin kayıtlı adıyla yapılır. Test durumundaki bir modelde hem ad hem ayar değiştiyse form önce adın kaydedilmesini ister.

Yeni model formunda ayarı seçmek zorunlu. Kendiliğinden Belirtilmedi gelseydi gözden kaçabilir ve model firmanın varsayılanıyla düşünürdü. Ayar burada denenmeden kaydedilir, çünkü "Dene" kayıtlı bir model ister. Yeni model test durumunda olduğu için yanlış ayar kullanıcıları etkilemez. Form, modeli açmadan önce "Dene" ile kontrol etmeyi söyler.

Bu denetim yalnızca panelde var. Servis, ayarın denenip denenmediğine bakmaz.

### Hatalar ve yetenekler

Yazılanları önce form, sonra servis denetler. Formdaki alanların adı sözleşmedekiyle aynı, bu yüzden servisin hatası kendi alanının altında çıkar. Hata olunca yazılanlar silinmez. Oturum bittiyse giriş bağlantısı da yeni sekmede açılır.

Panelin bilmediği bir yetenek formda seçilemez ama kaydederken kaybolmaz. Bilinen yeteneklerin listesi `lib/model-form.ts` içinde.

## Fiyatı değiştirmek

Modelin sayfasında bütün fiyatları görünür, en yenisi üsttedir. Fiyat kartındaki "Yeni fiyat" düğmesi formu açar. Alanlar şu anki fiyatla dolu gelir. Eski fiyat değişmez, yenisi ayrı bir satır olarak eklenir. Böylece eski cevapların maliyeti kaymaz.

Fiyat hemen ya da ileri bir tarihte başlar. Hemen seçilirse başlangıcı servis belirler ve bir dakika sonra başlatır. Tarih Türkiye saatiyle yazılır. İleri tarih seçilip alan boş bırakılırsa form gönderilmez, yoksa fiyat fark edilmeden hemen başlardı.

Yalnızca henüz başlamamış fiyat silinebilir. Geçmiş okunamazsa modelin sayfası yine açılır, geçmişin yerinde okunamadığı yazar.

Form şimdilik yalnızca metin modellerinde var, çünkü görsel ve videonun fiyatı görsel ya da saniye başına yazılıyor.

## Fiyat yazmak

Admin fiyatı dolar olarak yazar, servis USD mikro-cent ister. Çevirmeyi tam sayıyla yapıyorum, çünkü ondalık sayı (float) tutarı kaydırabilir. Ondalık yalnızca virgülle ayrılır. Nokta kabul edilmez, çünkü `1.500` yazan kişinin bin beş yüzü mü bir buçuğu mu kastettiği belli olmaz. Önbellek fiyatı boşsa `null` gider, `0` ise ücretsiz demektir. Alanların altındaki özet, fiyatın nasıl kaydedileceğini gösterir.

Alanları model ekleme formu ve yeni fiyat formu birlikte kullanıyor.

## Kurallar

Kullanıcı "Otomatik"te kalınca soruyu hangi modelin cevaplayacağına yönlendirme kuralları karar verir. Her kuralın bir modeli ve isteğe bağlı bir yedeği var. Sayfada her kural kendi kartında durur ve ayrı kaydedilir. Seçim değişmeden "Kaydet" istek göndermez.

Listelerde yalnızca aktif modeller çıkar, servis de başkasını kabul etmez. Yedek modeli ana model yaparsam yedek boşalır, çünkü ikisi aynı olamaz.

Servis kurallara `default` ve `trial` gibi adlar veriyor. Ekranda görünen adları `lib/rule-text.ts` tutuyor. Sekiz görev türünün de kartı var. Türün kuralı açılmamışsa kartta "Otomatik seçimin modeli" yazar. Bir model seçip kaydedince kural açılır, "Kapat" ile genel modele dönülür. Türlerin listesi `model` servisinde değişirse buradaki liste de değişmeli.

## API istek kayıtları

Modellere giden her isteğin zamanı, sahibi, modeli, sonucu, süresi ve tutarı bu sayfada görünür. En yenisi üsttedir. Mesajın içeriği burada yoktur, `usage` servisi içeriği hiç almaz.

- Satıra basınca ayrıntısı altında açılır. Token sayıları, düşünme ayarı, yedeğe geçiş, tam tutar ve tahminin nedeni orada yazar.
- Dashboard'daki hata ve eksik tutar sayıları bu listeyi aynı tarihlerle ve süzülmüş olarak açar. Hata sayısı yönetici denemelerini saymaz, bu yüzden bağlantısı yalnızca kullanıcıları gösterir. İki bağlantı da sahte modelleri dışarıda bırakır, model süzgecinde "Gerçek modeller" seçili gelir.
- Tarih, sonuç ve model süzgeçleri hep görünür. İsteği yapan ve tutar notu "Diğer süzgeçler" altındadır. Hepsi adreste durur. Süzgeç değişince liste baştan başlar. Tanınmayan bir süzgeç yok sayılır.
- Durdurulan cevap hata sayılmaz, satırında "Durduruldu" yazar. Hatanın nedeni Türkçe görünür. Panelin tanımadığı yeni bir hata kodu olduğu gibi yazar.
- Tutar dört hanelidir. Öğrenilemeyen tutarda "Bilinmiyor", bir kısmı öğrenilemeyende "En az", ücret alınmayanda "Ücretsiz" yazar. Tahmin edilen tutarın altında bunu söyleyen bir not durur.
- Bir sayfada 50 kayıt var. Eski kayıtlara geçince süzgeçler korunur.
- Kayıtlar okunamazsa boş liste değil hata görünür.

## İçerik denetimi

Kullanıcının isteği modele gitmeden önce hangi konulara bakıldığı bu sayfada görünür. Yazılan metin ile yüklenen görselin ayarları ayrıdır.

- Her konunun satırında seçili hassasiyet, o kademenin eşiği ve ölçümde kaç örneği yakaladığı yazar. Ölçülmemiş eşikte sayı yerine eşiğin kaynağı durur.
- Konuyu açmak, kapatmak ve hassasiyetini değiştirmek onay ister. Eşik buradan değişmez, onu ölçüm belirler.
- Bütün kademelerin eşiği aynıysa hassasiyet seçimi çıkmaz, çünkü seçim hiçbir şeyi değiştirmezdi. Panel bunu eşikleri karşılaştırarak bulur.
- Çocukların istismarı kapatılamaz. Düğmesi kilitli durur ve nedeni yanında yazar.
- Denetim servisinin o kanalda bakmadığı konunun düğmesi yoktur, "Bu kanalda kontrol edilemiyor" yazar. Satırı gizleseydim yönetici konunun korunduğunu sanabilirdi.

"Engellenen istekler" sekmesinde denetimin durdurduğu istekler en yenisi üstte durur. Kanala, konuya ve tarihe göre süzülür, süzgeçler adrestedir.

- Satırda puan ile o anki eşik yan yana yazar. Eşiğe çok yakın engeller çoğalıyorsa o konuyu yeniden ölçerim.
- Kişi ve isteğin içeriği görünmez, çünkü ikisi de saklanmıyor.
- Boş listede "kayıt yok" yazar. Kapalı konu ve denetim servisinin kesintisi satır bırakmadığı için bu, hiçbir şey olmadığını kanıtlamaz.

## Şikâyetler

Üyelerin şikâyet ettiği cevaplar bu sayfada görünür. Cevabın ve sohbetin içeriği burada yoktur, `chat` servisi onları panele göndermez.

- Sayfa bakılmayan şikâyetlerle açılır, en yenisi üsttedir. Diğer sekmelerde bakılanlar ve hepsi durur.
- Üstteki tablo hangi modelin hangi nedenle kaç şikâyet aldığını yazar. Bakılan şikâyetler de sayılır. Hiç seçilmemiş nedenin sütunu görünmez.
- "Bakıldı işaretle" düğmesi onay sormaz. İşaret geri alınmaz ve İşlem geçmişine yazılır. İşaretlenen satır sayfa yenilenene kadar yerinde kalır, böylece okurken liste kaymaz.
- Üyenin ya da modelin adı okunamazsa şikâyetler yine görünür.

## İşlem geçmişi

Kayıtlar dört serviste durur ve her sekme birini okur. Her satırda işlemin zamanı, kişisi ve değişen alanların eski ve yeni değeri yazar. Eski değerin üstü çizilidir. Beşten fazla alan değiştiyse liste kapalı gelir, yeni eklenen modelde böyle olur.

Bir sayfada 50 işlem var. Eski işlemlere "Daha eski işlemler" ile geçilir, yeri adresteki `imlec` değeri taşır. Bu değer bozulursa ilk sayfa açılır.

İşlemi sen yaptıysan "Sen", başka bir yönetici yaptıysa onun adı yazar. Adı okunamazsa ya da hesabını sildiyse adının yerinde kimliğinin başı yazar. Panelin tanımadığı bir işlem ya da alan gizlenmez, servisteki adıyla görünür. Denetim ayarının kaydında yalnızca değişen alan yazar.

Liste yöneticiye göre süzülebilir. Seçim adresteki `yonetici` değerinde durur ve öbür sekmelerde de geçerlidir. Kutuda şu anki yöneticiler ve o sayfadaki işlemleri yapanlar vardır. Yetkisi kaldırılmış bir yönetici da kaydının göründüğü sayfadan seçilebilir.

## Yöneticiler

Yönetici yetkisi olan kişileri gösterir. Liste her açılışta Keycloak'tan okunur (ADR 0012).

- Telefon sütunu, yöneticinin giriş kodu için telefonunu tanıtıp tanıtmadığını söyler. Tanıtmamış bir yöneticinin hesabında, parolasını bilen ilk kişi kendi telefonunu tanıtabilir.
- Keycloak'ın kendi ekranından yönetici yapılmış ve siteye hiç girmemiş kişi de listededir. Bizde profili olmadığı için adından bir sayfaya gidilmez.
- "Yönetici ekle" düğmesi bir üyeyi e-postasıyla yönetici yapar. Rol verilmeden önce kişinin parolası ve telefonu silinir. Kişi yeni parolasını giriş sayfasındaki "Parolanı mı unuttun?" bağlantısıyla koyar.
- Satırdaki menüden yetki kaldırılır ve telefon sıfırlanır, ikisi de önce onay ister. Menü kendi satırında ve siteye hiç girmemiş kişide çıkmaz. Siteye girmemiş kişinin yetkisi Keycloak'ın ekranından kaldırılır.
- Cevap gelmezse pencere aynı isteği yeniden göndermeyi önerir. İstek iki kez gitse de sonuç değişmez.
- Liste okunamazsa sayfa eksik bir liste göstermez, yeniden denemeyi önerir.

## Siteden farkı

Panel siteden ayrı bir uygulama ve kendi adresinde açılır. Gerekçesi ADR 0012'de.

- Keycloak'ta kendi istemcisi var, adı `codit-admin`. Admin rolü arayüzlerden yalnızca bu istemcinin token'ında bulunur.
- Çerezinin adı `codit_admin_session`. Yerelde iki uygulama da `localhost`'ta çalışıyor ve tarayıcı çerezleri porta göre ayırmıyor. Adlar aynı olsaydı biri diğerinin oturumunu ezerdi.
- Giriş sayfasının kendi teması var. Başlığı "Yönetim paneline giriş" ve sayfada "Üye ol" bölümü yok, çünkü panele üye olunmuyor. Tema yalnızca bağlantıyı gizler, paneli admin rolü korur. Ayrıntısı [infra/README.md](../../infra/README.md#panelin-giriş-teması) dosyasında.
- Her girişte parola sorar, sitede oturumu açık olan admin de parolasını girer. Panel, parolanın o giriş başladıktan sonra girildiğine de bakar.
- `/api/v1/` kapısı yalnızca `/v1/admin/` altındaki uçlara gider, başka her adrese `404` döner. Panelin sohbetlere ya da hesap silmeye ihtiyacı yok.
- Panelden çıkınca sitedeki oturum da en geç 5 dakika içinde kapanır. Tersi de aynı.
- Oturum çerezi en fazla 12 saat yaşar, sitede bu süre 7 gün.

## Dosyalar

| Dosya | Görevi |
|---|---|
| `app/page.tsx` | İlk adres. Admin'i Dashboard'a, giriş yapmamış kişiyi parola sayfasına yollar |
| `app/dashboard/page.tsx` | Dashboard |
| `app/analitik/page.tsx` | Analitik ve raporlar sayfası |
| `app/maliyet/page.tsx` | Maliyet sayfası |
| `app/onbellek/page.tsx` | Önbellek yönetimi sayfası |
| `app/istekler/page.tsx` | API istek kayıtları |
| `app/modeller/page.tsx` | Model listesi |
| `app/modeller/yeni/page.tsx` | Yeni model ekleme sayfası |
| `app/modeller/[id]/page.tsx` | Tek bir modelin sayfası |
| `app/modeller/[id]/duzenle/page.tsx` | Modelin bilgilerini düzenleme sayfası |
| `app/modeller/[id]/yeni-fiyat/page.tsx` | Modele yeni fiyat ekleme sayfası |
| `app/kurallar/page.tsx` | Yönlendirme kuralları sayfası |
| `app/denetim/page.tsx` | İçerik denetimi sayfası |
| `app/denetim/engellenenler/page.tsx` | Denetimin engellediği istekler |
| `app/sikayetler/page.tsx` | Şikâyetler sayfası |
| `app/islemler/page.tsx` | İşlem geçmişi sayfası |
| `app/yoneticiler/page.tsx` | Yöneticiler sayfası, listesi `components/admin-list.tsx` içinde |
| `components/panel.tsx` | Panelin içindeki sayfaların çerçevesi: menü, çıkış, başlık ve sayfanın düğmeleri |
| `components/range-picker.tsx` | Raporun tarih aralığını seçen satır |
| `components/spending-summary.tsx` | Dashboard'un sayıları ve harcamanın üç parçası |
| `components/cost-summary.tsx` | Maliyetin toplamı ve ne için ödendiği |
| `components/cost-tables.tsx` | Firmaya ve modele göre maliyet |
| `components/analytics-summary.tsx` | Analitik sayfasının üstündeki sayılar |
| `components/analytics-chart.tsx` | Günlere göre istek, hata oranı ve süre |
| `components/analytics-tables.tsx` | Modele, hata nedenine ve kullanıcıya göre tablolar |
| `app/analitik/indir/route.ts` | Analitik tablolarını CSV olarak indirme |
| `components/cache-summary.tsx` | Önbellekten okunan pay ve net kazanç |
| `components/cache-chart.tsx` | Günlere göre önbellekten okunan pay |
| `components/cache-models.tsx` | Modele göre önbellek ve kazanç |
| `components/day-columns.tsx` | Günlerin çubuk grafiği, raporlar ortak kullanır |
| `components/daily-chart.tsx` | Günlük harcamanın grafiği ve tablosu |
| `components/model-spending.tsx` | Harcamanın modellere göre dökümü |
| `components/missing-spending.tsx` | Sayılara girmeyen harcamalar |
| `components/request-filter.tsx` | İstek kayıtlarının süzgeçleri |
| `components/request-list.tsx` | İstek kayıtlarının tablosu ve satırın ayrıntısı |
| `components/model-list.tsx` | Model tablosu, arama ve durum süzgeci |
| `components/status-badge.tsx` | Modelin ve fiyatın durumunu gösteren renkli etiket |
| `components/card.tsx` | Aynı konudaki bilgilerin ya da alanların durduğu başlıklı kutu |
| `components/tags.tsx` | Kuralların ve yeteneklerin kısa etiketleri |
| `components/model-screen.tsx` | Model sayfasının düzeni: başlıktaki düğmeler ve son işlemin sonucu |
| `components/model-details.tsx` | Modelin bilgilerini gösteren kartlar |
| `components/model-status.tsx` | Açma düğmesi ve kapatma menüsü |
| `components/add-model.tsx` | Ekleme formu |
| `components/filled-price.tsx` | Listeden dolan fiyat ve ikinci kaynakla karşılaştırması |
| `components/model-form.tsx` | Ekleme ve düzenleme formlarının ortak parçaları |
| `components/edit-model.tsx` | Düzenleme formu |
| `components/text-field.tsx` | Başlığı, açıklaması ve hatası olan yazı ve seçim alanları |
| `components/price-fields.tsx` | Fiyat alanları ve altındaki özet |
| `components/add-price.tsx` | Yeni fiyat formu ve fiyatın başlayacağı zaman |
| `components/price-history.tsx` | Modelin bütün fiyatları, planlanan fiyatı silme |
| `components/rule-card.tsx` | Tek bir kural: modeli, yedeği ve kaydetme |
| `components/audit-list.tsx` | Yapılan işlemlerin listesi |
| `components/moderation-blocks.tsx` | Engellenen isteklerin tablosu |
| `components/moderation-topics.tsx` | Bir kanalın denetim konuları |
| `components/moderation-controls.tsx` | Konunun aç/kapa düğmesi ve hassasiyet seçimi |
| `components/switch.tsx` | Aç/kapa düğmesi |
| `components/report-counts.tsx` | Modellere ve nedenlere göre şikâyet sayıları |
| `components/report-list.tsx` | Şikâyetlerin listesi |
| `components/review-report.tsx` | "Bakıldı işaretle" düğmesi |
| `components/confirm-dialog.tsx` | Bir işlemden önce çıkan onay penceresi |
| `components/failure.tsx` | Yapılamayan işlemin nedeni ve gerekirse giriş bağlantısı |
| `components/try-model.tsx` | "Dene" düğmesi ve sonucu |
| `components/load-failed.tsx` | Sayfanın verisi servisten okunamayınca çıkan ekran |
| `lib/date-range.ts` | Tarih aralığını adresten okur, önceki dönemi bulur |
| `lib/chart-scale.ts` | Grafiğin dikey ekseni ve altına yazılacak günler |
| `lib/cost-notes.ts` | Tutar notlarının Türkçe karşılıkları |
| `lib/request-details.ts` | Satır açılınca görünen bilgiler |
| `lib/request-filters.ts` | İstek kayıtlarının adresteki süzgeçleri |
| `lib/request-text.ts` | Bir isteğin sonucunu, süresini ve tutarını yazıya çevirir |
| `lib/usage-requests.ts` | İstek kayıtlarını servisten okur |
| `lib/usage-summary.ts` | Harcama özetini servisten okur |
| `lib/usage-text.ts` | Özetteki tutarları ve oranları yazıya çevirir |
| `lib/try-model.ts` | Deneme isteğini gönderir, sonucu cümleye çevirir |
| `lib/spending-text.ts` | Denemenin tutarını cümleye çevirir |
| `lib/saved-try.ts` | Kaydederken yapılan denemenin sonucunu model sayfasına taşır |
| `lib/model-form.ts` | İki formda yazılanları denetler, düzenlemede değişen alanları bulur |
| `lib/save-model.ts` | Modeli, fiyatı ya da değişiklikleri kaydeder, servisin hatasını alanına yazar |
| `lib/price-form.ts` | Yazılan doları servisin istediği tam sayıya çevirir, başlangıç zamanını okur |
| `lib/prices.ts` | Modelin fiyat geçmişini okur |
| `lib/delete-price.ts` | Henüz başlamamış fiyatı siler |
| `lib/rules.ts` | Kuralları servisten okur |
| `lib/save-rule.ts` | Kuralın modellerini değiştirir |
| `lib/rule-text.ts` | Kuralların ekrandaki adı ve açıklaması |
| `lib/moderation-blocks.ts` | Engellenen istekleri servisten okur |
| `lib/moderation-topics.ts` | Denetim konularını servisten okur |
| `lib/save-moderation-topic.ts` | Denetim konusunun ayarını değiştirir |
| `lib/moderation-text.ts` | Kanalların, konuların ve kademelerin ekrandaki adı |
| `lib/reports.ts` | Şikâyetleri ve sayılarını servisten okur, nedenlerin adlarını tutar |
| `lib/review-report.ts` | Şikâyeti bakıldı diye işaretler |
| `lib/audit-logs.ts` | Denetim kaydını servisten sayfa sayfa okur |
| `lib/audit-text.ts` | Kayıttaki işlemi, alanları ve değerleri okunacak yazıya çevirir |
| `lib/time-text.ts` | Zamanı Türkiye saatiyle yazar |
| `lib/change-status.ts` | Modeli açar ya da kapatır |
| `lib/failure.ts` | Tarayıcıdan giden isteklerin bekleme süresi ve hata yazısı |
| `lib/load-failure.ts` | Servisten okunamayan verinin nedeni |
| `lib/models.ts` | Modelleri servisten okur |
| `lib/price-text.ts` | Fiyatı dolar olarak yazar, yuvarlamaz |
| `lib/model-text.ts` | Durum, tür ve sağlayıcı adlarının ekrandaki karşılığı |
| `app/entrance.tsx` | İçeri giremeyen ziyaretçinin gördüğü ekran |
| `app/auth/` | Giriş, Keycloak'tan dönüş ve çıkış adresleri. İşi `packages/bff` yapar |
| `app/api/v1/` | Panelin ekranlarının admin uçlarına ulaştığı kapı. İşi `packages/bff` yapar |
| `lib/access.ts` | Token'a bakıp kullanıcının ne görebileceğini söyler |
| `lib/admin.ts` | Sayfaların çağırdığı yetki kontrolü, `loadAdmin()` |
| `lib/bff.ts` | Panelin giriş ayarları: ortam değişkenlerinin, çerezlerin ve Keycloak istemcisinin adı, oturum süresi |
| `proxy.ts` | Her sayfadan önce çalışır, token'ı yeniler ve güvenlik başlığını ekler |
| `test/fake-servers.ts` | Testlerin panelin ayarlarıyla açtığı sahte Keycloak ve gateway. Kendileri `packages/bff`'te |

## İmaj

CI panelin Docker imajını her PR'da derler, açar ve bir sayfasını dener. Yerelde elle derlemek için:

```
docker build -f apps/admin/Dockerfile -t codit-admin .
```

Ayrıntılar sitenin README'sinde, iki imaj aynı düzende yazılı.
