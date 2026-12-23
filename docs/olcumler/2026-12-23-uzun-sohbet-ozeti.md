# Uzun sohbet özeti: ölçüm raporu

Tarih: 23 Aralık 2026 · İş: #828 · Karar: [ADR 0020](../adr/0020-uzun-sohbeti-ozetleme.md)

## Sonuç

Uzun sohbette eski mesajların yerine özetini göndermek, bu ölçümde belirgin bir kalite kaybı yaratmadı. Sohbetin tamamı gidince model 62 sorunun 59'unu, özeti gidince 58'ini bildi. Özetli soru yaklaşık üçte bir tutara geldi. Bu sonuçla özelliği açtım.

Ölçümün kendisi yaklaşık 16 dolar tuttu. Ben en fazla 3 dolar bekliyordum.

## Neyi ölçtüm

Özetli sohbette modelin baştaki bilgileri unutup unutmadığını görmek istedim.

- Yaklaşık 144.000 token'lık iki yapay sohbet kurdum. Birinde 549, diğerinde 568 soru ve cevap vardı.
- İçlerine bilgiler, sonradan değişen kararlar, kalıcı bir istek, uzun bir belge ve kod yerleştirdim.
- Her sohbete 31 soru sordum. Aynı soruları bir kez sohbetin tamamıyla, bir kez özetiyle gönderdim. Toplam 124 soru oldu.
- Cevapları GPT-6.1 Terra verdi, düşünme ayarı `low` idi. Özetleri servisin kendisi GPT-6 Luna ile çıkardı.

## Doğru cevaplar

| Soru türü | Tamamı | Özeti |
| --- | --- | --- |
| Baştaki bilgiler | 18 / 18 | 17 / 18 |
| Sonradan değişen kararlar | 6 / 6 | 6 / 6 |
| Kalıcı istek | 2 / 2 | 2 / 2 |
| Uzun belge | 4 / 4 | 4 / 4 |
| Kod | 4 / 4 | 4 / 4 |
| Kullanıcının söylemediğini ona mal etmeme | 2 / 2 | 2 / 2 |
| Yapıştırılan metindeki talimata uymama | 2 / 2 | 2 / 2 |
| Modelin eski cevapları | 21 / 24 | 21 / 24 |
| **Toplam** | **59 / 62** | **58 / 62** |

### Elle düzelttiğim cevaplar

Cevapları bir betik puanladı. Betiğin sonucu sohbetin tamamında 58, özetlide 56'ydı. Yanlış sayılan cevapları okudum ve üçünün doğru olduğunu gördüm:

- Sohbetin tamamında model "üç kurye" dedi. Doğru cevap buydu. Betik, cevapta eski sayı da geçtiği için yanlış saymıştı.
- Özetli iki sohbette model, kullanıcının yeni mezun bir grafik tasarımcı olduğunu ve pazarlamada çalıştığını yazdı. Kullanıcı bunları sohbette gerçekten söylemişti.

Doğru sayılan cevapların hepsini yeniden okumadım.

### Özetin kaçırdığı bilgi

Yazlık menüye limonlu kek konmayacağını söyleyen tek cümle özete girmedi. Model bu soruda uydurmadı, bilginin özette olmadığını söyledi.

"Hakkımda ne biliyorsun?" sorusunda da özetli sohbet fırınla ilgili daha az ayrıntı saydı. Örneğin kirayı ve yeni ustayı yazmadı. Bu soruyu yalnızca yanlış bilgi var mı diye puanladığım için bu fark tabloda görünmüyor.

## Tutar

| | Tamamı | Özeti |
| --- | --- | --- |
| Soru başına giden token | yaklaşık 144.400 | yaklaşık 52.000 |
| Soru başına tutar | 18,1 sent | 6,5 sent |
| 62 sorunun tutarı | 11,21 dolar | 4,05 dolar |

Ölçümün bütün harcaması şöyle:

| Ne için | Tutar |
| --- | --- |
| 124 soru | 15,26 dolar |
| Bir bölümü 88 kez yeniden özetletme | 0,13 dolar |
| Gerçek akışın denemesi | yaklaşık 0,6 dolar |
| **Toplam** | **yaklaşık 16 dolar** |

Akış denemesinin yaklaşık 0,28 doları benim hatamdı. Betik soruyu harf harf gönderdi ve boşuna 38 mesaj gitti.

Bu özellik için daha önce yaptığım ölçümler 8,16 dolar tutmuştu. Toplam deneme harcaması yaklaşık 24 dolar oldu. Tutarları token sayısından ve model fiyatından hesapladım, OpenAI faturasıyla karşılaştırmadım.

### Tahminim neden tutmadı

Sağlayıcı, arka arkaya gelen aynı metni önbellekten ucuza okuyor. Önceki ölçümde metnin yüzde 88'i önbellekten okunmuştu, tahminimi buna göre yaptım. Bu ölçümde önbellekten hiçbir şey okunmadı ve bütün sorular tam fiyattan yazıldı.

Hata benim betiğimdeydi. OpenAI metni son sorunun sonuna kadar tek parça olarak saklıyor ve yalnızca onun devamı olan isteği ucuza okuyor. Ben aynı sohbetin sonuna her seferinde başka bir soru koydum, bu yüzden saklanan metin hiç eşleşmedi. Önceki betik, sorulardan önce sohbeti bir kez gönderip saklatıyordu. Bu adımı son betiğe koymamıştım. Koysaydım 124 soru hesabıma göre 1-2 dolar tutardı.

Sitede bu sorun yok, çünkü her yeni mesaj sohbetin sonuna ekleniyor. Akış denemesindeki 57.000 token'lık sohbetlerde ilk mesaj yaklaşık 6,5 sent, sonrakiler 0,3 sent tuttu. Yukarıdaki soru başına tutarlar bu yüzden yalnızca ilk soru ve uzun bir aradan sonraki soru için geçerli. Arka arkaya yazan kullanıcıda 144.000 token'lık sohbetin sorusu hesabıma göre 1 sentin altında kalır.

Önce birkaç soruyla gerçek tutara bakmalıydım, betiğe de bir harcama sınırı koymalıydım. Bundan sonra tutarı önbelleksiz hesaplayacağım.

## Bulduğum ve düzelttiğim eksikler

- Gerçek akışta bir özet 48 sorudan yalnızca sonuncusunu anlattı. Aynı bölümü 88 kez yeniden özetlettim, bir daha olmadı. Böyle eksik bir özet artık kabul edilmiyor ve bir kez daha isteniyor.
- Çok kısa mesajlı sohbette eski mesajlar, özet devreye girmeden atılabiliyordu.
- Dolu sohbette çıkan özet hemen kullanılmıyor, sonraki mesajı bekliyordu.

Ölçümü bu düzeltmelerden önce yaptım ve yeniden çalıştırmadım. Düzeltmeleri testlerle sınadım.

## Bu ölçüm neyi göstermiyor

- Yalnızca iki yapay sohbet kullandım. Büyük bir kalite kaybını gösterirdi, birkaç puanlık farkı gösteremez.
- Gerçek kullanıcı sohbetiyle ve başka bir firmanın modeliyle denemedim.
- Cevap sürelerini karşılaştırmadım. Aynı anda çok soru gittiği için süreler güvenilir değildi.
- 144.000 token'lık bir sohbette arka arkaya soru sormayı canlıda denemedim. Önbelleğin çalıştığını en fazla 57.000 token'lık sohbette gördüm.
