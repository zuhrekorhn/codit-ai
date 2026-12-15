# 0006 — Fiyat ve tahsilat para birimi: dolar fiyat, TL tahsilat

Durum: Taslak, karar bekliyor · Tarih: 2026-12-10 · Karar en geç Faz 6'dan önce verilecek

Bu belge henüz bir karar değil. Seçenekleri, şu anki varsayımı ve kararı vermeden önce muhasebeciye, avukata ve e-ticaret sorumlusuna soracağım soruları topluyor. Cevaplar gelince "Karar" bölümünü yazacağım ve durumu "Kabul edildi" yapacağım.

Son tarihin nedeni şu: Faz 6'da admin panelde gelir ile maliyeti karşılaştıracağım ve plan fiyatlarının ilk taslağını hazırlayacağım. İkisi de fiyatın hangi para biriminde tutulduğunu bilmeyi gerektiriyor.

## Bağlam
Bize maliyet dolar cinsinden oluşuyor. Model sağlayıcıları (Anthropic, OpenAI, Google, DeepSeek, fal.ai) fiyatlarını dolarla veriyor ve faturayı dolarla kesiyor. Kullanıcılarımız ise Türkiye'de ve ödemeyi Türk lirasıyla, yerli bir sanal POS üzerinden yapacak.

Satış fiyatını TL olarak sabitlersek kur yükseldiğinde şirket aynı abonelikten daha az dolar kazanır. Fiyatı elle sık sık güncellemek de hem iş yükü hem de kullanıcı için belirsizlik demek. Bu yüzden 9 Aralık'ta şu varsayımla ilerlemeye karar verdim: fiyatı dolar olarak gösteriyorum, ödeme anında o günün kuruyla TL'ye çevirip TL tahsil ediyorum.

Şemaları bu varsayıma göre şöyle yazdım (ADR 0005'teki güncelleme notu, `services/billing/SCHEMA.md`):

| Ne | Birim | Sütun örneği |
| --- | --- | --- |
| Bize maliyet | USD mikro-cent | `cost` |
| Satış fiyatı (plan, paket) | USD cent | `price_usd_cents` |
| Tahsilat ve fatura | TL kuruş | ödeme tablolarıyla eklenecek |

Örnek: Temel planın fiyatı 2.000 USD cent (20 dolar) olsun. Ödeme günü kur 1 dolar = 42,50 TL ise kullanıcıdan 85.000 kuruş (850,00 TL) çekilir. Bir sonraki ay kur 43,10 TL olursa yenilemede 86.200 kuruş (862,00 TL) çekilir.

Varsayımın yasal yönünü henüz teyit etmedim. Yerleşik iki taraf arasında dövizle fiyat belirlemeye kısıtlar olduğunu biliyorum, ama kapsamlarını bilmiyorum. Tüketiciye gösterilen fiyat için de ayrı kurallar olabilir. Bunları kendim yorumlamıyorum, aşağıdaki soru listesiyle soracağım (#19).

## Seçenekler

| Seçenek | Kullanıcı ne görür | Ne tahsil edilir | Kazanç | Bedel |
| --- | --- | --- | --- | --- |
| A. TL fiyat, TL tahsilat | 850 TL | 850 TL | Yasal olarak en sade yol. Kullanıcı ne ödeyeceğini önceden bilir. | Kur yükselince kâr erir. Fiyatları elle güncellemek gerekir. Şemada fiyat sütunları TL kuruşa döner. |
| B. Dolar fiyat, ödeme anında TL tahsilat (şu anki varsayım) | 20 $ (yanında o günkü TL karşılığı) | O günün kuruyla TL | Fiyat maliyetle aynı para biriminde durur, kur riski bizde kalmaz. | Yasal teyit gerekiyor. Kullanıcının ödediği TL tutar her ay değişir. Kur kaynağı ve kurun kaydı gerekir. POS'un değişken tutarı desteklemesi gerekir. |
| C. Dolar fiyat, dolar tahsilat | 20 $ | 20 $ (döviz POS) | Kur hiç işin içine girmez. | Yerli tüketiciden döviz tahsil edilip edilemeyeceğini bilmiyorum. Yerli POS'lar genelde TL çeker. |

B'nin bir ara biçimi de var: fiyat dolar olarak tutulur ama kullanıcıya yalnızca TL gösterilir ve TL tutar belirli aralıklarla (ör. ayda bir) kurdan yeniden hesaplanır. Kullanıcı açısından bu A'ya benzer, bizim açımızdan B'ye. Yasal cevap B'yi engellerse ilk bakacağım seçenek budur.

## Şu anki öneri
Yasal cevap ve POS izin verirse B'yi seçmeyi öneriyorum. Şemaları buna göre yazdım. Cevap B'ye izin vermezse B'nin ara biçimine, o da olmazsa A'ya geçerim. A'ya geçmek `billing` şemasında fiyat sütunlarının birimini değiştirmek demek. Ödeme kodunu Faz 9'da yazacağım için bu değişiklik o zamana kadar ucuz kalır.

## Karar verilince netleşecek teknik konular
Aşağıdakiler yasal cevaptan sonra vereceğim teknik kararlardır. Yanlarındaki öneriler kesin değil.

1. **Kurun sahibi.** Kuru alan, saklayan ve ödemede kullanan tek servis olarak `billing`'i öneriyorum (STATUS, "Sonra karar vereceğim konular").
2. **Kur kaynağı.** TCMB'nin döviz satış kuru mu, POS sağlayıcısının ya da bankanın kuru mu kullanılacak? Muhasebecinin söylediği kaynağı kullanmayı, cevap gelene kadar TCMB kurunu almayı öneriyorum.
3. **Kurun saklanması.** Kaynak her yeni kur yayımladığında yeni bir satır yazılır. TCMB hafta sonu ve tatilde kur yayımlamıyor, 15:30'da yayımladığı kur da ertesi gün geçerli oluyor. Bu yüzden satır kurun yayım zamanını ve geçerli olduğu günü ayrı ayrı tutar. Kur, para gibi float tutulmaz. Kurun bir milyonla çarpılmış halini tam sayı olarak saklamayı öneriyorum. Sütun adı yönü ve birimi söyler: `try_per_usd_micro`. Örneğin 42,50 TL `42500000` olarak saklanır. TL kuruş, `price_usd_cents × try_per_usd_micro / 1.000.000` ile bulunur.
4. **Kurun düzeltilmesi.** Kaynaktan yanlış kur gelirse eski satır değiştirilmez, düzeltilmiş kur yeni bir satır olarak yazılır. Admin kuru elle girerse ya da düzeltirse bu işlem ADR 0008'e göre `tbl_audit_logs`'a yazılır. Günlük kur alma işi admin verisini değiştirmediği için kayda yazmaz. Bunu kararda yeniden gözden geçireceğim.
5. **Her ödemede kur kopyası.** Ödeme satırı dolar fiyatı, kullanılan kuru, kurun kaynağını ve tarihini, çekilen TL tutarı birlikte saklar. Kur tablosuna bakmadan "bu kullanıcıdan neden bu kadar çekildi?" sorusu buradan cevaplanır. Bu, model fiyatının kullanım kaydına kopyalanmasıyla aynı mantık.
6. **Yuvarlama.** Dolar centten TL kuruşa çevirirken kuruş küsuratı yuvarlanır. Yarım kuruşu yukarı yuvarlamayı ve kuralı tek bir yerde yazmayı öneriyorum. Yuvarlamanın sırası KDV kararına bağlı. KDV dahil tutar mı yuvarlanacak, yoksa matrah ve KDV ayrı ayrı mı yuvarlanacak? e-Arşiv faturasında matrah ile KDV'nin toplamı ödenen tutarı tam vermeli.
7. **Kurun geçerlilik süresi.** Kullanıcı ödeme ekranında bir TL tutar görür. Tutarın ekran açıkken sabit kalmasını, ekran 15 dakikadan uzun açık kalırsa yenilenmesini öneriyorum.
8. **Yenileme, plan değişikliği ve tekrar denenen ödeme.** Aylık yenileme o günün kurunu kullanır. Dönem ortasındaki plan değişikliğinin fark ödemesi ve başarısız olup tekrar denenen ödeme de ödemenin alındığı günün kurunu kullanır ve yeni bir kur kopyası taşır. Bu yüzden kullanıcıya önceden bildirilen tutar ile çekilen tutar biraz farklı olabilir. Kullanıcıya bunun nasıl söyleneceği soru listesinde.
9. **İade, kısmi iade ve ters ibraz.** İade tutarı ödeme satırındaki TL kuruş üzerinden hesaplanır, iade günündeki kur kullanılmaz. Ters ibrazda (chargeback) kullanıcının bankası parayı bizim işlemimiz olmadan geri alır. Her iki durumda o ödemeden gelen kredinin kalanı bir `adjustment` hareketiyle düşülür. Kredinin bir kısmı harcanmışsa ne olacağı açık bir soru. Defter bir tahsisin kalanını sıfırın altına düşürmüyor (`services/billing/SCHEMA.md`, kredi hareketleri).
10. **KDV.** Gösterilen fiyatın KDV dahil mi hariç mi olacağı ve KDV'nin hangi tutar üzerinden hesaplanacağı muhasebe cevabına bağlı.
11. **Kur alınamazsa.** Kur kaynağına ulaşılamazsa son yayımlanan kurun kullanılmasını öneriyorum. Son kur kaynağın yayım takvimine göre bir yayımdan daha eskiyse ödeme alınmaz ve admin uyarılır. Örneğin pazartesi öğlen hâlâ cuma kuru kullanılıyorsa bu normal, salı öğlen pazartesi kuru gelmemişse sorun var.

## Soru listesi
Bu sorular #19'daki "Dolar gösterip TL tahsil etmek, kur kaynağı", "KDV, e-Arşiv" ve "POS sağlayıcısı" satırlarının ayrıntısıdır.

Avukat için:

1. Türkiye'de yerleşik bir şirket olarak, Türkiye'deki tüketicilere sattığımız bir dijital aboneliğin fiyatını dolar olarak belirleyip ödeme anındaki kurla TL tahsil edebilir miyiz? Türk Parası Kıymetini Koruma Hakkında 32 Sayılı Karar ve ilgili tebliğ buna izin veriyor mu?
2. Kullanıcıya fiyatı dolar olarak göstermek yeterli mi, yoksa fiyatın TL olarak ve vergiler dahil gösterilmesi zorunlu mu? Zorunluysa dolar fiyatın yanında TL göstermek yeterli olur mu?
3. Aylık yenilemede kur değiştiği için çekilen TL tutar her ay farklı olacak. Bu, mesafeli satış ve abonelik kuralları açısından sorun olur mu? Kullanıcıya her yenilemeden önce bildirim göndermek gerekir mi, gerekirse ne kadar önce? Tutar değiştiği için kullanıcıdan yeniden açık onay almak gerekir mi?
4. Cayma hakkı ya da iade durumunda kullanıcıya hangi tutar iade edilir: ödediği TL tutar mı, iade günündeki kurla hesaplanan tutar mı? Kullanıcı kredinin bir kısmını harcamışsa iade nasıl hesaplanır?
5. Türkiye'deki bir tüketiciden doğrudan dolar tahsil etmek (C seçeneği) mümkün mü?
6. Kurumsal müşteriye (şirket) satışta kurallar değişir mi? Kurumsal sürüm daha sonra gelecek.

Muhasebeci için:

1. Faturayı (e-Arşiv) TL olarak mı keseceğiz? Faturada dolar fiyat ve kullanılan kur da yazmalı mı?
2. Hangi kuru kullanmalıyız: TCMB döviz satış kuru mu, döviz alış kuru mu, POS sağlayıcısının kuru mu? Hangi günün ve saatin kuru geçerli olur?
3. KDV oranı ne olacak ve KDV hangi tutar üzerinden hesaplanacak? Gösterdiğimiz fiyat KDV dahil mi olmalı? Kuruş yuvarlaması matrah ve KDV için nasıl yapılmalı?
4. Fatura tarihi ile tahsilat tarihi farklı olursa hangi kuru kullanırız, kur farkı doğar mı? Bu durum yenilemede ya da ertesi gün tekrar denenen ödemede ortaya çıkabilir.
5. İade ve ters ibrazda e-Arşiv faturası iptal mi edilir, yoksa ayrı bir iade belgesi mi düzenlenir?
6. Sağlayıcılara (Anthropic, OpenAI vb.) dolarla ödediğimiz tutarlar için bizim tarafta nasıl bir kayıt ve belge gerekiyor? Bu bizim tahsilat düzenimizi etkiler mi?

E-ticaret sorumlusu için (POS):

1. Tekrarlayan ödemede (abonelik) çekilen tutar her ay değişebilir mi, yoksa POS sabit tutarlı bir plan mı istiyor?
2. Sabit tutar şartsa, saklanan kartla (kart token'ı) her ay farklı tutarda ayrı bir çekim yapabilir miyiz?
3. POS dolar fiyatı kendisi TL'ye çeviriyor mu, çeviriyorsa hangi kuru kullanıyor? Yoksa TL tutarı biz mi göndermeliyiz?
4. Kısmi iade ve ters ibraz bildirimleri API üzerinden alınabiliyor mu?

## Sonuçlar
Karar verince bu bölümü yazacağım. Şimdiden görünen sonuçlar:

- B seçilirse `billing` bir kur tablosu, kur alma işi ve ödeme satırlarında kur kopyası tutar.
- A seçilirse `billing` şemasındaki `price_usd_cents` sütunları TL kuruşa döner, kur tablosu gerekmez.
- Seçenek ne olursa olsun bize maliyet (`cost`) USD mikro-cent olarak kalır. Bu karar yalnızca satış fiyatını ve tahsilatı etkiler.
