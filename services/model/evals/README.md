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

## Sınavı çalıştırmak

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

## Kazanma kuralı ne kadar güvenilir

Kuralı sınavdan sonra rakamla denedim.

- Kalitesi eşit iki modelde pahalı olanı şans eseri seçme ihtimali yüzde 3 ile 6 arasında. Boşuna pahalı modele geçmemek için bu iyi bir oran.
- Küçük farkları ise kolay kaçırıyor. Okuyan kişi pahalı modeli gerçekten yüzde 65 oranında tercih ediyor olsa bile kural bunu ancak yarıya yakın bir ihtimalle yakalıyor, çünkü 40 soru az.
- Bu yüzden "pahalı model kazanamadı" sonucu "iki model eşit" demek değil, "farkı bu sınavla kanıtlayamadım" demek. O durumda ucuz olanı seçiyorum.

Sınavın başka eksikleri de var. Genel bilgi soruları kolay kaldı, dört ayar da 40 sorunun hepsini bildi. Puan, uydurulan cevap ile "bilmiyorum" cevabını aynı sayıyor. Hız ve maliyet kuralın içinde değil. Her soruyu bir kez sordum ve açık uçlu cevapları tek kişi okudu.
