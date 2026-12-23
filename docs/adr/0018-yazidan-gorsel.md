# 0018 — Yazıyla istenen görsel: isteği küçük bir model anlar

Durum: Kabul edildi · Tarih: 2026-12-22

## Bağlam
Görsel yalnızca "+" menüsünden "Görsel oluştur" seçilince oluşuyordu. Kullanıcı sohbete "sahil kenarında oturan bir kız çiz" yazınca model görsel oluşturamadığını söylüyordu. ChatGPT aynı cümlede görseli hemen oluşturuyor, kullanıcı bizde de bunu bekliyor (#699).

İki yolu gerçek modellerle denedim. Birincisinde küçük bir model (GPT-6 Luna) mesajdan önce karar veriyor. İkincisinde sohbet modeli (GPT-6.1 Terra) cevap yazarken bir görsel aracını çağırıyor. Kural metnini görmeden yazılmış 160 cümleyle ikisi de 160 cümlenin hepsinde doğru karar verdi. Cümlelerin 105'i görsel istemiyordu, 64'ünün öncesinde konuşma vardı.

## Karar
Karar mesajdan önce verilir. Bunu yapan parçaya yönlendirici diyorum.

- `chat`, metin mesajı gelince `model`'in `/internal/completions/route` ucuna son mesajları gönderir. Uç, görsel istenip istenmediğini ve istendiyse çizimin tarifini döner.
- Görsel istenmediyse bugünkü akış değişmeden sürer. İstendiyse `chat` "+" menüsündeki görsel akışını çalıştırır ve mesaj akış yerine 201 ile bekleyen görsel mesajı olarak döner.
- Kullanıcıya onay sorulmaz, görsel hemen oluşur. Harcanan kredi görselin altında yazar.
- Boyut ve kalite, sohbetteki son görselin ayarıdır. Sohbette görsel yoksa kare ve orta kalitedir.
- Yönlendirici 4 saniyede cevap vermezse ya da hata verirse mesaj normal sohbet gibi cevaplanır. Kullanıcı hata görmez.
- Yeniden üretilen cevapta karar yeniden verilmez. Metin metin olarak, görsel aynı tarifle yeniden oluşur.

### Neden araç değil
- Doğrulukta fark yok, ama yönlendirici bütün sohbet modelleriyle çalışıyor. Aracı Luna'ya verdiğimde ilk denemede 90 sorunun 6'sında gereksiz yere çizmeye kalktı.
- Karar cevaptan önce verildiği için aynı anda iki rezerv açılmıyor. Araçta metnin kredisi ayrılmışken görselinki de ayrılacaktı. Kredisi az olan üye bu yüzden görsel alamazdı.
- Bedeli, her mesajın geç başlaması. Görsel istemeyen mesajlarda ortanca 0,8 saniye ölçtüm.
- Aynı soruyu `/v1/responses` ucundan sorunca ortanca 0,5 saniyeye iniyor. O uç yalnızca OpenAI'da işe yaradığı için bütün sağlayıcıların anladığı `/v1/chat/completions` ucunu kullandım.

### Yönetici ne değiştirebilir
- Kararı hangi modelin vereceği `router` yönlendirme kuralında durur. Kural yoksa yönlendirici çalışmaz.
- Yönlendiricinin talimatı sistem promptunun üçüncü metnidir (`image_text`). Yönetici onu panelden yazar ve yayına alır. Bölüm boşsa yönlendirici çalışmaz.
- `image` kuralı yoksa da çalışmaz, çünkü çizecek model yoktur.

Üçünden birini kaldırmak özelliği yeni sürüm yayımlamadan kapatır.

### Tarif nerede durur
Yönlendiricinin yazdığı tarif, görsel cevabının içerik satırında şifreli durur. Yeni bir sütun gerekmez, sohbet ve hesap silinince o da silinir. Arayüze gönderilmez. "Yeniden oluştur" bu tarifi kullanır, çünkü kullanıcının "saçları kısa olsun" gibi kısa mesajı tek başına çizilemez. Sonraki mesajlarda modele giden nota da eklenir, böylece model neyin çizildiğini bilir.

### Misafir
Misafir görsel isteyince üyelik penceresi açılır (`403 membership_required`). Ücretsiz mesaj hakkı düşmez. Misafire görsel açarsam bu kontrolü kaldırmam yetmez, misafirin görsel sayısına ayrı bir sınır koymam gerekir.

### Maliyet
Bir karar yaklaşık 0,00005 dolar. Kullanıcının kredisinden düşmez, platform gideridir. `model` her karar için `model.tried` olayını `purpose: route` ile yayınlar, `usage` onu ayrı bir köken olarak kaydeder. Mesaj hızı sınırı yönlendiriciden önce sayılır.

## Sonuçlar
- Her metin mesajı ikinci bir model çağrısı demek. Çağrı ucuz, ama kullanım kaydına mesaj başına bir satır ekliyor.
- Cümleler Türkçe ağırlıklıydı. Yönlendiricinin modeli ya da talimatı değişince aynı deneme yeniden yapılmalı. Cümleler `services/model/evals/image-requests-v1.jsonl` dosyasında, deneme betiği `scripts/image_request_check.py` dosyasında durur.
- Tarifi model yazdığı için kullanıcının cümlesiyle birebir aynı olmaz. Görsel yalnızca metinden oluşur, eski görselin dosyası modele gitmez. "Saçları kısa olsun" denince aynı kız değil, aynı tarife uyan yeni bir kız çizilir.

## Ek: mesajın görev türü (2026-12-22, #348)
Yönlendirici aynı cevapta mesajın türünü de söylüyor: kod, çeviri, özet, yazı, hesap, akıl yürütme, bilgi ya da sohbet. Tür cevapla birlikte kaydediliyor ve hangi modelin cevap vereceğini değiştirmiyor. Otomatik model seçimi (#349) ayrı bir karar olacak.

- İki soruyu tek istekte sormak görsel kararını bozmadı. İki denemede 320 kararın hepsi doğru çıktı. Mesajın başlaması yaklaşık 0,15 saniye uzadı.
- Türlerin tanımı kodda duruyor, yönetici yalnızca görsel bölümünü yazıyor. Kayıttaki sürüm hangi modelin hangi ayarla tahmin ettiğini de söylüyor, ör. `llm-v1/gpt-6-luna/low`.
- Bozuk ya da tanınmayan tür boş yazılıyor. Görsel kararı bundan etkilenmiyor.
- Yeniden üretilen cevap, sorunun türünü devralıyor.
- Görsel kapatılınca tür de sorulmuyor. #349'dan önce ikisini ayırmam gerekecek, yoksa görseli kapatmak otomatik seçimi de kapatırdı.
- Yönlendiricinin harcaması sitenin günlük toplamına sayılır (#804). Ücretsiz kullanımın sınırına girmez, çünkü olay mesajı kimin yazdığını söylemez. Günlük sınır doluyken yönlendiriciye sorulmaz (#831).
- 24 Aralık'ta tür, kuralı varsa modeli de seçmeye başladı (#349). Kurallar `services/model/SCHEMA.md` dosyasında. Görsel ile tür hâlâ aynı istekte soruluyor. Görsel bölümü kapatılırsa tür kuralları da çalışmaz ve genel model cevaplar. Hiçbir türün kuralı açık olmadığı için ayırmayı erteledim.
- Yönlendiricinin modeli ya da talimatı değişince iki set de yeniden çalıştırılmalı: `image-requests-v1.jsonl` ve `task-types-v1.jsonl`.
