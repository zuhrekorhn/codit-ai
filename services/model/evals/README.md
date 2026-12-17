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
