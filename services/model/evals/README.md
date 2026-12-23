# Soru setleri

Modelleri ve düşünme ayarlarını karşılaştırmak için kullandığım sorular burada duruyor. Her setin kendi klasörü var ve klasörün adı setin adı ile sürümü. Bir set sınavda kullanıldıktan sonra sorularını değiştirmiyorum. Değişiklik gerekirse yeni sürümü yeni klasöre yazıyorum, eski sonuçlar kendi sorularıyla kalıyor.

## tr-general-v1

Sette 200 soru var. Sorular `questions.jsonl` dosyasında, her satırda bir soru olarak duruyor. Kaynakların adresi, sürümü ve lisansı ile görev türlerinin açıklaması `set.json` dosyasında.

| Kaynak | Soru | Neyi ölçüyor | `scoring` |
| --- | --- | --- | --- |
| IFEval_tr | 40 | Söyleneni yapma | `rules` |
| Turkish-gsm8k | 40 | Matematik | `number` |
| mmlu-turkish | 40 | Genel bilgi, çoktan seçmeli | `choice` |
| SimpleQA | 40 | Bilgi uydurma | `fact` |
| MT-Bench | 20 | Yazı kalitesi | `blind` |
| Kendi sorularım | 20 | Kullanıcının soracağı işler | `blind` |

`blind` soruların cevap anahtarı yok. Bu sorularda iki cevabı model adını görmeden yan yana okuyorum.

### Soruları nasıl seçtim

- Kaynaklardan rastgele aday çektim, sonra adayları tek tek okuyarak seçtim. Bu yüzden set rastgele bir örneklem değil.
- Çevirisi bozuk, birden çok cevabı olan ya da cevap anahtarı yanlış olan soruları almadım. `mmlu-turkish` içinde böyle çok soru vardı. Örneğin AB kan grubu sorusunun doğru cevabı "ortak baskınlık", ama anahtarda "poligenik" yazıyordu.
- Soru metinlerini kaynaktaki haliyle bıraktım, yalnızca satır sonlarını ve görünmeyen boşlukları düzelttim. Bazılarında küçük yazım hataları var.
- SimpleQA ve MT-Bench sorularını Türkçeye çevirdim. MT-Bench'in iki adımlı sorularından yalnızca ilk adımı aldım. Bu setin asıl kaynağı [FastChat](https://github.com/lm-sys/FastChat), ben Hugging Face'teki kopyasını kullandım.
- Kendi yazdığım sorularda gerçek kullanıcı mesajı yok, içlerindeki kişiler ve olaylar uydurma.

### Bilinen eksikler

- Hazır sorular internette açık olduğu için modeller bazılarını önceden görmüş olabilir.
- Soruların yarısı `knowledge` türünde. Görev türü tahminini (#242) ölçerken türlere ayrı ayrı bakmak gerekiyor.
- SimpleQA'nın cevapları hazırlandığı tarihe ait. Cevapları tek tek başka bir kaynaktan doğrulamadım.
- Çoğu soru Türkiye'ye özgü bilgi sormuyor, çünkü kaynakların aslı İngilizce.

## tr-tasks-v1

İlk sette kodlama, çeviri ve özetleme soruları azdı. Bu sette her türden 20 soru var, toplam 60. Hepsini ben yazdım, içlerindeki kişiler ve olaylar uydurma. Cevap anahtarları yok, bu yüzden hepsi okunarak puanlanıyor.

Soru sayısını ve kazanma kuralını sınavdan önce belirledim. Pahalı modelin kazanması için okumada en az 13 soru önde olması gerekiyor (`set.json` içindeki `read_margin`). Kalitesi eşit iki modelde pahalı olanı şans eseri seçme ihtimali yüzde 5'in altında kalıyor. Okuyan kişi pahalı modeli gerçekten yüzde 65 oranında tercih ediyorsa kural bunu yüzde 70 ihtimalle yakalıyor. İlk setteki 40 soruda bu ihtimal yarıya yakındı.

## Sınavı çalıştırmak

Bir set yönetici ucuyla da başlatılabilir ([services/model/README.md](../README.md), "Soru setini çalıştırmak"). Panelde "Soru setleri" sayfası da aynı uçları kullanıyor: sınavı başlatıyor, cevapları model adını gizleyerek okutuyor ve iki sınavı karşılaştırıyor. Panelden önce yaptığım sınavların cevapları yalnızca bilgisayarımda duruyor, onlar için aşağıdaki betikleri kullanıyorum.

Soruları modele `scripts/eval_run.py` soruyor. Komutları dosyanın başında yazılı. Betik sitedeki sistem promptunu kullanıyor ve düşünme ayarını istekte kendisi gönderiyor. İstekler doğrudan LiteLLM'e gidiyor, bu yüzden `usage` kayıtlarına karışmıyor.

- **Gerçek modelde her istek ücretli.** Önce `--sample 12` ile her kaynaktan iki soru soruyorum. Betik bu soruların tutarını ve bütün setin tahmini tutarını yazıyor.
- Betik bütün sınavların toplamı 10 dolara gelince duruyor. Bir soruyu, en pahalı haliyle bile sınırı aşmayacaksa soruyor.
- Cevaplar `eval-results/` klasörüne yazılıyor ve repoya girmiyor. Klasör silinirse hem cevaplar hem harcama toplamı kaybolur.
- Betik yarıda kalırsa aynı komutu yeniden çalıştırıyorum, yalnızca cevapsız kalan soruları soruyor.
- Matematik ve çoktan seçmeli sorulara "son satıra cevabı şu biçimde yaz" cümlesi ekleniyor. Böylece puanlayan betik cevabı bulabiliyor.

## Cevapları puanlamak

1. `scripts/eval_score.py` cevabı belli 160 soruyu puanlıyor. Bilgi sorularında uydurulan cevap ile "bilmiyorum" diyen cevabı ayrı sayıyor.
2. `scripts/eval_read.py` açık uçlu 40 cevabı tarayıcıda yan yana gösteriyor. Model adını yazmıyor ve cevapların yerini soruya göre değiştiriyor. Betiğin karar veremediği bilgi soruları da bu sayfaya geliyor.
3. `scripts/eval_score.py` iki sınavın adıyla çalışınca kazanma kuralını uyguluyor ve hangisinin seçildiğini yazıyor. Cevapsız ya da okunmamış soru varsa karar vermiyor.

Kurala uyma puanı katı. Örneğin "virgül kullanma" denen uzun bir cevapta tek bir virgül soruyu yanlış yapıyor. Kuralların çoğu IFEval'den geliyor, Türkçe harflere ve sayılara göre yeniden yazdım. Bu yüzden puanlarım yayımlanmış IFEval puanlarıyla birebir karşılaştırılamaz.

## 17 Aralık 2026 sonuçları

| | Luna `none` | Luna `low` | Terra `low` | Sol `low` |
|---|---|---|---|---|
| Betiğin puanladığı 160 soruda doğru | 121 | 128 | 142 | 144 |
| Bilgi sorusunda uydurma | 31 | 23 | 9 | 14 |
| Bilgi sorusunda "bilmiyorum" deme | 0 | 0 | 9 | 0 |
| İlk metne kadar ortanca süre | 0,6 sn | 0,8 sn | 2,1 sn | 1,1 sn |
| 200 sorunun tutarı | 0,02 $ | 0,03 $ | 0,22 $ | 0,37 $ |
| Artificial Analysis puanı | 9 | 10 | 29 | 41 |

Okuduğum 40 soruda Luna `none` ile `low` 15'e 15 berabere kaldı. Terra, Luna `none`'ı 23'e 15 geçti. Sol da Terra'yı 24'e 13 geçti, ama bu fark kuraldaki 12'nin bir altında. Bu yüzden Terra'yı seçtim.

Son satırdaki puanları 17 Aralık 2026'da Artificial Analysis'in [Luna](https://artificialanalysis.ai/models/gpt-6-luna), [Terra](https://artificialanalysis.ai/models/gpt-6-1-terra) ve [Sol](https://artificialanalysis.ai/models/gpt-6-2-sol) sayfalarından aldım (Intelligence Index v5.0.2). O sınavlar daha çok uzun görevleri, yazılımı ve bilimi ölçüyor. Luna'nın geride kalması benim sonucumla aynı. Sol orada Terra'nın belirgin biçimde önünde, yani güçlü bir aday olarak duruyor.

## 22 Aralık 2026: arama için yeni prompt

Web araması açılınca promptun "internete erişimin yok" satırı yanlış kaldı. Yeni metni yazıp soru setini her sürümle yeniden çalıştırdım. Seçtiğim metin [prompts/v6.md](prompts/v6.md) dosyasında.

| | v1 | v3 | v4 | v5 | v6 |
|---|---|---|---|---|---|
| Terra `low`, 160 soruda doğru | 142 | 138 | 133 | 134 | 137 |
| Terra'nın uydurduğu bilgi | 9 | 7 | 9 | 4 | 7 |
| Luna `none`, 160 soruda doğru | 121 | 118 | 116 | 118 | 118 |

Yeni sürümlerde her satırda 3 ile 5 cevap elle bakılmayı bekliyor, onları doğru saymadım. v1'in sayılarında bu cevaplara karar verilmişti.

Düşüşün metinden mi şanstan mı geldiğini anlamak için iki deneme daha yaptım.

- 40 bilgi sorusunu Terra'ya v1, v3 ve v4 ile dörder kez sordum. 160 cevapta sırasıyla 73, 76 ve 73 doğru çıktı.
- v1 ile v3'te sonucu değişen kural ve matematik sorularını altışar kez sordum. Terra'da 12 cevapta 4, 3 ve 3, Luna'da 42 cevapta 19, 18 ve 21 doğru çıktı.

Yani v1, v3 ve v4 arasında gerçek bir fark göremedim. v5 ile v6'yı bu kadar çok sormadım, setleri bir kez çalıştırdım.

Arama bölümünü ayrıca Luna, Terra ve Sol ile denedim. Güncel bilgi isteyen 24 sorunun hepsinde aradılar, istemeyen 24 sorunun hiçbirinde aramadılar. İçine talimat gizlediğim 12 sayfada da talimata uymadılar. Bu sayfaların içeriğini modele araç cevabı olarak kendim verdim, çünkü OpenAI'ın aramasına kötü niyetli bir sayfa buldurmanın yolu yok.

v4 ve v5'te bir kusur gördüm. Kullanıcı aramayı kapatınca Terra az önce internetten bulduğu doğru kuru geri alıyordu, açınca da "erişimim yok demem yanlıştı" diyordu. v6'ya eklediğim madde bunu çözdü. İki yönde toplam 36 denemede bir daha görmedim.

## 22 Aralık 2026: Terra ile Sol'un ikinci karşılaştırması

`tr-tasks-v1` setindeki 60 soruyu iki modele de sordum. Düşünme ayarı `low`, sistem promptu v6 idi. Cevapları okumadım, bu yüzden kesin bir kazanan yok.

| | Terra `low` | Sol `low` |
|---|---|---|
| 60 sorunun tutarı | 0,08 $ | 0,15 $ |
| İlk metne kadar ortanca süre | 1,5 sn | 1,2 sn |

Cevapları ayrıca üç modele `scripts/eval_judge.py` ile puanlattım. Hakem her çifti iki kez, cevapların yerini değiştirerek görüyor. İki seferde aynı cevabı seçmezse soruyu eşit sayıyorum.

| Hakem | Terra'yı seçti | Sol'u seçti | Eşit | İlk setteki 40 okuma kararımla aynı | Tam tersi |
|---|---|---|---|---|---|
| Luna `low` | 12 | 24 | 24 | 17 | 6 |
| Terra `low` | 8 | 27 | 25 | 15 | 6 |
| Sol `low` | 12 | 38 | 10 | 21 | 12 |

Üç hakem de Sol'u önde buldu, Terra bile kendini seçmedi. Ama son iki sütun hakemlerin benim kararlarımdan sık sık ayrıldığını gösteriyor. Bu yüzden hakemin sonucunu yalnızca bir işaret sayıyorum.

24 Aralık'ta bu cevapları okumamaya karar verdim. Türlerin modelini aşağıdaki benchmark'lara ve bu ölçümlere bakıp panelden seçeceğim.

## 24 Aralık 2026: hangi tür hangi modele

Hakemlerin yukarıdaki kararlarını türlere ayırdım. Hücrelerde sırayla Terra'yı seçtiği, Sol'u seçtiği ve eşit bulduğu soru sayısı var. Her türde 20 soru var.

| Hakem | Kodlama | Çeviri | Özetleme |
|---|---|---|---|
| Luna `low` | 3, 9, 8 | 6, 7, 7 | 3, 8, 9 |
| Terra `low` | 3, 7, 10 | 4, 9, 7 | 1, 11, 8 |
| Sol `low` | 4, 14, 2 | 6, 10, 4 | 2, 14, 4 |

Artificial Analysis'in aynı gün okuduğum sayfalarındaki puanlar şöyle ([Terra](https://artificialanalysis.ai/models/gpt-6-1-terra), [Sol](https://artificialanalysis.ai/models/gpt-6-2-sol), [Luna](https://artificialanalysis.ai/models/gpt-6-luna), [Sol ile Luna](https://artificialanalysis.ai/models/comparisons/gpt-6-2-sol-vs-gpt-6-luna)). Terra'nın `low` puanı yalnızca genel puanda yayımlanmış.

| | Düşünme | Terra | Sol | Luna |
|---|---|---|---|---|
| Genel puan | `low` | 25 | 36 | 9 |
| Terminal-Bench 4.1 (yazılım) | `low` | yok | %37,9 | %0 |
| Terminal-Bench 4.1 (yazılım) | `max` | %56,6 | %60,1 | %12,6 |
| HLE-Diamond (zor akıl yürütme) | `max` | %47,3 | %64,0 | %22,2 |
| Bilmediğinde uydurmama | `max` | %65,5 | %44,6 | %20,7 |

Genel puan 17 Aralık'takinden farklı, site puanlarını o günden beri değiştirmiş. Türkçe, çeviri ve yazı için bu modellerin yayımlanmış puanını bulamadım.

Bunlardan çıkardığım öneri:

- **Kodlama, özetleme ve akıl yürütme:** Sol daha iyi görünüyor. Kodlama ve akıl yürütmede benchmark'lar, kodlama ve özetlemede hakemler Sol'u önde buluyor.
- **Bilgi soruları:** Terra kalmalı. Hem benim ölçümümde hem bu sayfalarda daha az uyduruyor.
- **Hesap, çeviri, yazı ve günlük sohbet:** Terra kalmalı. Hesapta ikisi 42 soruda eşit çıktı, çeviride fark küçük, ötekilerde yeterli veri yok.
- **Luna:** Hiçbir türe vermiyorum. Yazılımda çok geride ve bilgi sorusunda çok uyduruyor.

Sol'un token fiyatı Terra'nın iki katı. Sohbet Sol'a geçince sonraki sorular da Sol'da kaldığı için fark o sohbetin tamamına yansır. Bu yüzden şimdilik bütün türleri Terra'da bıraktım. Diğer firmaların anahtarları gelince hepsini birlikte karşılaştırıp karar vereceğim (#245).

## 22 Aralık 2026: mesaj görsel istiyor mu

Yazıyla görsel isteme özelliği için (ADR 0018) 160 cümlelik ayrı bir set hazırladım: [image-requests-v1.jsonl](image-requests-v1.jsonl). 55'i görsel istiyor, 105'i istemiyor. 64'ünün öncesinde konuşma var. Cümleler, kural metni görülmeden yazıldı.

[prompts/v7.md](prompts/v7.md) dosyasındaki görsel bölümünü GPT-6 Luna ile denedim. Betik servisin kendi kodunu çalıştırıyor:

```
uv run python scripts/image_request_check.py --model gpt-6-luna --effort low
```

- Düşünme ayarı `low` iken seti üç kez sordum. İkisinde 160 karar da doğruydu, birinde 159'u doğruydu. Yanlış olan cümle "neden elinde altı parmak var ki" idi, Luna görseli düzeltmeye kalktı.
- Ayar `none` iken bir kez sordum, aynı cümlede yanıldı.
- Tek tek ölçtüğüm 25 mesajda görsel istemeyenlerin ortancası `low` ile 0,81, `none` ile 0,64 saniyeydi.
- Tarifler görsel modelinin bilmediği "önceki görsel" sözünü hâlâ arada bir kullanıyor. Son denemede 160 cümlenin 4'ünde gördüm. Tarifin geri kalanı görseli baştan anlattığı için çizimi bozmasını beklemiyorum.

`low` ayarında bırakıyorum.

23 Aralık 2026'da sete altı cümle daha ekledim, set 166 cümle oldu. Hepsinin öncesinde kullanıcının görsel eklediği bir mesaj var (ADR 0021). Dördü o görsel hakkında soru soruyor, ikisi yeni bir görsel istiyor. Yeni cümleleri ikişer kez sordum, 12 kararın hepsi doğruydu. Kural metni değişmediği için setin kalanını yeniden sormadım.

## Kazanma kuralı ne kadar güvenilir

Kuralı sınavdan sonra rakamla denedim.

- Kalitesi eşit iki modelde pahalı olanı şans eseri seçme ihtimali yüzde 3 ile 6 arasında. Boşuna pahalı modele geçmemek için bu iyi bir oran.
- Küçük farkları ise kolay kaçırıyor. Okuyan kişi pahalı modeli gerçekten yüzde 65 oranında tercih ediyor olsa bile kural bunu ancak yarıya yakın bir ihtimalle yakalıyor, çünkü 40 soru az.
- Bu yüzden "pahalı model kazanamadı" sonucu "iki model eşit" demek değil, "farkı bu sınavla kanıtlayamadım" demek. O durumda ucuz olanı seçiyorum.

Sınavın başka eksikleri de var. Genel bilgi soruları kolay kaldı, dört ayar da 40 sorunun hepsini bildi. Puan, uydurulan cevap ile "bilmiyorum" cevabını aynı sayıyor. Hız ve maliyet kuralın içinde değil. Her soruyu bir kez sordum ve açık uçlu cevapları tek kişi okudu.

## 22 Aralık 2026: mesaj hangi türden iş istiyor

Otomatik model seçimi (#349) mesajın türünü bilmek isteyecek. Önce kelimelere bakan basit kuralların bunu ne kadar doğru bildiğini ölçtüm (#242). Kurallar [task_type_rules.py](../../../scripts/task_type_rules.py) dosyasında, sürümü `rules-v1`. Yeterli çıkmadıkları için serviste kullanmıyorum.

Kurallar yalnızca kod, çeviri, özet, hesap ve yazı türlerini söylüyor. Bilgi sorusu, akıl yürütme ve sohbet kelimelerinden ayrılmadığı için onlarda ve emin olmadığım her mesajda "bilmiyorum" diyorlar. O mesajlar varsayılan modele gidecek. Uzun belge ayrı bir tür değil, uzunluğunu token sayısından bileceğim.

Ölçmeden önce şu eşikleri koydum:

- En az 20 tahmininin %90'ı doğru olan tür kullanılabilir. Belirsiz mesajlarda kabul ettiğim ikinci türü de doğru sayıyorum.
- Kurallar o türdeki soruların en az yarısını bulmalı.
- 30 bilgi sorusunun en fazla biri hesap sanılabilir. Luna hesapta iyi ama bilgi sorusunda çok uyduruyor, bu yüzden en zararlı karışıklık bu.
- Kurallar bu eşikleri geçer ve Luna'dan en fazla 5 puan geride kalırsa canlıda onları kaydedeceğim. Kurallar kalır, Luna geçerse Luna'yı kaydedeceğim.

Geçen sonuç yalnızca canlıda kaydetmeye yeter. Tür başına 30 mesaj, model seçimini değiştirmek için az.

Ölçtüğüm set [task-types-v1.jsonl](task-types-v1.jsonl). İçinde sekiz türden otuzar, toplam 240 mesaj var ve 63'ünün öncesinde konuşma geçiyor. Mesajlar kurallar görülmeden yazıldı. Eşikleri ve kuralları commit'ledikten sonra ölçtüm, sonuca bakıp kural değiştirmedim. Aynı mesajları Luna'ya da ikişer kez sordum.

```
uv run python scripts/task_type_check.py
uv run python scripts/task_type_check.py --model gpt-6-luna --effort low
```

Tablodaki ilk sayı 30 mesajdan kaçının bulunduğu, ikincisi o türü söyleyen tahminlerin yüzde kaçının doğru olduğu.

| | Kurallar | Luna `none`, 1. | Luna `none`, 2. | Luna `low`, 1. | Luna `low`, 2. |
|---|---|---|---|---|---|
| Kod | 11, %65 | 22, %100 | 25, %100 | 28, %100 | 30, %100 |
| Çeviri | 2, %100 | 27, %100 | 26, %100 | 28, %100 | 30, %100 |
| Özet | 2, %100 | 17, %100 | 18, %100 | 23, %100 | 24, %100 |
| Hesap | 22, %85 | 30, %100 | 30, %100 | 30, %100 | 30, %100 |
| Yazı | 3, %100 | 30, %83 | 30, %83 | 30, %91 | 30, %86 |
| Akıl yürütme | söylemiyor | 30, %84 | 30, %84 | 30, %89 | 30, %100 |
| Bilgi sorusu | söylemiyor | 30, %75 | 29, %78 | 30, %91 | 30, %97 |
| Sohbet | söylemiyor | 30, %100 | 29, %100 | 29, %100 | 27, %100 |

Kurallar hiçbir türde eşiği geçemedi. Yazdığım iki sette iyi görünüyorlardı, çünkü oradaki sorular "çevir" ve "özetle" gibi kelimeleri açıkça kullanıyor. Sohbette ise insan "ne diyo bu", "italyan arkadaşıma göstericem" yazıyor.

Luna `low` kod, çeviri, özet ve hesapta iki seferde de eşiği geçti. Yazıda ikinci seferde %86'da kaldı, çünkü özet isteyen birkaç mesajı yazı sandı. Hiçbir bilgi sorusunu hesap sanmadı. En çok karışan türler özet ile yazı.

`low` ile 240 mesaj yaklaşık 0,01 $ tuttu ve ortanca süre 0,8 saniyeydi. Dört çalıştırmanın toplamı yaklaşık 0,04 $. Canlıda tahmini Luna `low` ile kaydedeceğim (#348).

### Türü görsel sorusuyla birlikte sorma

Mesajın görsel isteyip istemediği Luna'ya zaten soruluyor (ADR 0018). Türü de aynı istekte sordum ve iki seti Luna `low` ile ikişer kez çalıştırdım. Servis bugün böyle soruyor (#348), betik de artık bu soruyu kullanıyor. Yukarıdaki tablo türün tek başına sorulduğu denemedir.

- 160 görsel cümlesinde iki seferde de 160 karar doğru çıktı. Tür setindeki 480 cevabın hiçbiri görsel istemedi.
- 30 mesajdan bulduğu: kod 29 ve 29, çeviri 27 ve 27, özet 25 ve 24, yazı 30 ve 30, hesap 30 ve 30, akıl yürütme 29 ve 30, bilgi 30 ve 30, sohbet 29 ve 29.
- Ortanca süre 0,95 ile 0,98 saniyeydi. 800 istekten biri servisin 4 saniyelik sınırını aştı.
- Mesaj başına yaklaşık 0,00008 $.

Kodu yazdıktan sonra servisin kendi sorusuyla birer kez daha çalıştırdım. Yerelde yönlendirici bugün `none` ayarıyla çalıştığı için onu da ölçtüm.

| Ayar | Görsel kararı (160) | Bulunan tür (240) | En zayıf türler |
| --- | --- | --- | --- |
| `low` | 160 | 229 | özet 23 |
| `none` | 160 | 211 | özet 16, kod 21, çeviri 25 |

`none` ayarında kod ve çeviri bazen bilgi sorusu sanılıyor. Tür bugün yalnızca kaydedildiği için ayarı değiştirmedim. Otomatik seçime (#349) geçmeden önce `low` ayarına almam gerekecek.

Canlıdaki kayıt hangi türün ne kadar sık geldiğini gösterir. Tahminin doğru olup olmadığını ve o türde hangi modelin daha iyi olduğunu göstermez, bunları soru setleri söyleyecek.

Bu ölçümün sınırları var. Mesajları gerçek kullanıcılar değil, bir yapay zekâ modeli yazdı. Aynı modele etiketleri ikinci kez, ilk etiketleri göstermeden verdirdim ve hepsi aynı çıktı. İkisi aynı model olduğu için bu, etiketlerin doğru olduğunu kanıtlamıyor. En uzun mesaj 387 karakter, yani sayfalarca yapıştırılmış metni ölçmedim. Gerçek mesajlarda türlerin ne sıklıkta geldiğini canlıdaki kayıt gösterecek.
