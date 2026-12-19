# Yük denemesi

Çok sayıda kişi aynı anda yazınca ilk nerenin tıkandığını bu kurulumla ölçüyorum. Her sahte kullanıcı `fake-slow` modeline bir mesaj gönderiyor. Cevap 40 saniye sürüyor, bu yüzden istekler üst üste biniyor. Gerçek modele istek gitmiyor, OpenAI anahtarı bu kurulumda boş.

Deneme `codit-yuk` adıyla ayrı açılıyor ve kendi boş veritabanlarını kullanıyor. Yereldeki sohbetlere ve Dashboard'a karışmıyor. Keycloak'ın yerine `identity.py` çalışıyor ve sahte kullanıcıların token'ını imzalıyor.

## Çalıştırma

Yerel kurulumla birlikte belleğe sığmıyor. Önce onu durduruyorum, verileri duruyor:

```
docker compose --profile "*" stop
```

Komutlar uzun olduğu için PowerShell'de kısa bir ad veriyorum:

```
function yuk { docker compose -p codit-yuk -f compose.yaml -f infra/load-test/compose.yaml --profile apps --profile llm --profile load @args }
yuk build
yuk up -d traefik redis chat chat-worker model model-worker usage-worker billing billing-worker litellm fake-provider keycloak slow-model
yuk run --rm load-test --check
yuk run --rm load-test --users 250 --ramp 10
yuk run --rm load-test --users 1000 --ramp 20
```

Yük bitince betik herkesin kredisine bakıyor. Cevap alan herkesin kredisi düşmüş olmalı ve kimsede ayrılmış kredi kalmamalı. Cevap alamayanın kredisi eksilmemeli.

`--check` iki `chat` kopyasıyla durdurmayı ve sayfa yenilemeyi deniyor. Kopya sayısını `yuk up -d --scale model=4 model` gibi değiştiriyorum. Sınırlar `CHAT_MAX_ANSWERS`, `CHAT_DB_MAX_CONNECTIONS` ve `MODEL_DB_MAX_CONNECTIONS` ortam değişkenlerinden geliyor.

Bitince denemenin verilerini siliyorum ve yerel kurulumu açıyorum:

```
yuk down -v --rmi local
docker compose --profile "*" up -d
```

## 18 Aralık 2026 sonuçları

Docker'ın 8 çekirdeği ve 5,8 GB belleği vardı. İstekler 250'de 10, 1.000'de 20 saniyeye yayıldı.

| İstek | `chat` | `model` | LiteLLM | Cevap sınırı | Hata | İlk kelime, yarısı | İlk kelime, %95'i |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 250 | 2 | 2 | 1 | 200 | %0 | 0,15 sn | 0,59 sn |
| 1.000 | 2 | 2 | 1 | 200 | %60 | 1,65 sn | 5,94 sn |
| 1.000 | 2 | 2 | 1 | 600 | %0 | 14,96 sn | 54,32 sn |
| 1.000 | 2 | 2 | 2 | 600 | %10,4 | 2,09 sn | 19,64 sn |
| 1.000 | 2 | 2 | 3 | 600 | %14,6 | 2,80 sn | 21,12 sn |
| 1.000 | 2 | 4 | 3 | 600 | %0 | 3,29 sn | 17,98 sn |

Cevap sınırı bir `chat` kopyasınındır. LiteLLM'in iki ve üç kopyalı denemelerinde, yük sürerken `--check` de çalıştı. İstekler iki kopyaya neredeyse eşit dağıldı. Üretilen 4.410 cevabın hepsi `usage`'a ulaştı.

### 19 Aralık 2026, kredi açıkken

Mesajlar artık modele gitmeden önce `billing`'den kredi ayırıyor. 250 isteği iki `chat`, iki `model`, bir LiteLLM ve bir `billing` ile tekrarladım. Hata çıkmadı. İlk kelime yarısında 0,06, %95'inde 0,60 saniyede geldi, yani kredi sorusu cevabı geciktirmedi. 250 kişinin hepsinin kredisi düştü, kimsede ayrılmış kredi kalmadı. 1.000 isteği kredi açıkken denemedim.

### Sırayla neresi tıkanıyor?

1. **`chat`'in cevap sınırı.** Kopya başına 200 olduğu için iki kopya 400 cevap üretiyor. Sonraki 600 istek hemen `503` aldı. Bu bilerek konmuş bir sınır, kabul edilen 400 cevap sorunsuz bitti.
2. **LiteLLM.** Tek çekirdek kullanıyor ve 250 istekte o çekirdek doluyor. Sınırı kaldırınca hata çıkmadı, ama kullanıcıların yarısı ilk kelimeyi 15 saniye bekledi.
3. **`model`.** LiteLLM çoğalınca sıra ona geldi. Kopya başına 450 akışa yaklaşınca tahmin isteği 5 saniyelik zaman aşımını geçti ve kullanıcı `503` aldı. Dört kopyada hata kalmadı.
4. **Bilgisayar.** Son denemede 8 çekirdeğin 7,7'si doluydu. Bu yüzden 1.000 istekteki süreler sunucudakinden kötü olabilir.

### Kaç kopya gerekiyor?

- 250 eşzamanlı cevap için iki `chat`, iki `model` ve bir LiteLLM yetiyor.
- 400 cevapta LiteLLM'in ikinci kopyası gerekiyor, çünkü tek kopyada ilk kelime 6 saniyeye çıkıyor.
- 1.000 cevap için en az iki `chat` (sınır 500'ün üstünde), dört `model` ve üç LiteLLM gerekiyor. `chat` kopyaları da çekirdeklerini doldurdu, bu yüzden sunucuda üç kopyayla başlayacağım.
- `chat` ve `model` varsayılan ayarla toplam 78 bağlantıya kadar çıktı. PostgreSQL'in sınırı 100. Kopya eklerken kopya başına bağlantıyı düşürmek gerekiyor, dört `model` kopyasında 8 yaptım.

### Bulduğum eksik

`model`'in Redis bağlantı havuzu 100 bağlantıyla sınırlı ve dolunca beklemeden hata veriyor. Kopya başına 200 akışta tek tük, 500 akışta neredeyse her cevapta oluyor. Durdurma yarım saniye sonra yeniden denendiği için yük altında da çalıştı. Harcama kaydı ise bazen yazılamıyor. O sırada `model` çökerse cevabın tutarı bilinmeyen kalabilir.

Bunu #449'da düzelttim. Havuz doluysa istek artık sıra bekliyor. Yukarıdaki ölçümler düzeltmeden önceki halin sonuçları.
