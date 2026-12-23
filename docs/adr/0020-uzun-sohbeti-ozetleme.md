# 0020 — Uzun sohbet: eski bölüm özetlenir, son mesajlar aynen gider

Durum: Kabul edildi · Tarih: 2026-12-23

## Bağlam
Her soruda sohbetin tamamı modele gidiyor. Sohbet modele sığmayınca en eski mesajlar atılıyor ve model onları unutuyor. Atmak yerine özetlemek istiyorum (#347).

Gerçek modelle ölçtüm. 20.000, 40.000 ve 75.000 token'lık yapay sohbetlerin başına bilgiler koydum ve sonunda sordum. Özetli sohbet de sohbetin tamamı da 23 sorunun 23'ünü bildi. Ölçerken üç şey öğrendim:

- Aynı özeti üst üste yeniden yazdırınca bilgiler kayboluyor. 18 bilginin 5'i böyle gitti.
- Yapıştırılan uzun metin ve kod özetten geri getirilemiyor.
- Özet her sorunun sonucunu bir satırda yazmazsa model eski cevaplarını hatırlamıyor.

Özelliği açmadan önce 144.000 token'lık iki sohbetle bir ölçüm daha yaptım (#828). Her sohbete hem tamamıyla hem özetiyle aynı 31 soruyu sordum:

| | Tamamı | Özeti |
| --- | --- | --- |
| Doğru cevap | 62'de 59 | 62'de 58 |
| Soru başına giden token | yaklaşık 144.500 | yaklaşık 52.000 |
| 31 sorunun tutarı | 5,60 dolar | 2,02 dolar |

- Test üç doğru cevabı yanlış saymıştı, ikisi özetli sohbetteydi. Tablo düzeltilmiş halidir. Ayrıntısı ve harcamanın dökümü [ölçüm raporunda](../olcumler/2026-12-23-uzun-sohbet-ozeti.md).
- Özetli sohbet, tamamının bildiği bir bilgiyi bilemedi. Menüye konmayacak ürünü söyleyen tek cümle özete girmemişti.
- Asıl akışı denerken bir özet, 48 sorudan yalnızca sonuncusunu anlattı. Aynı bölümü 44'er kez yeniden özetlettim, bir daha olmadı. Yine de böyle bir özeti artık kabul etmiyorum.
- Sohbetler yapaydı ve yalnızca iki taneydi. Bu ölçüm büyük bir kalite kaybı olmadığını gösteriyor, küçük farkları gösteremez.

## Karar

### Ne zaman
- Özetlenmemiş sohbet 475 KB'ı geçince eski bölümün yerine özeti gider. Bu yaklaşık 144.000 token'dır. Abacus'un uygulaması da burada özetliyor. Erken özet küçük bir ayrıntıyı kaçırabilir, bu yüzden tasarrufu azaltmayı kabul ettim.
- Son 66 KB, yani yaklaşık 20.000 token, modele her zaman aynen gider.
- Kullanıcı "Topla" düğmesiyle beklemeden de özetletebilir.
- Özet önceden hazırlanır. Sohbet 365 KB'ı geçince eski bölüm arka planda özetlenir, ama 475 KB dolana kadar kullanılmaz ve kullanıcıya gösterilmez. `model` en eski mesajları, web araması açıkken yaklaşık 494 KB'ta atmaya başlıyor. Bu hesapta her mesaj metninin yanında 20 bayt sayılıyor, `chat` de aynı payı ekliyor. Özet ancak sınırda hazırlansaydı, araya giren tek bir uzun mesaj o mesajları attırırdı.
- Boylar token değil bayt olarak ölçülür, çünkü gerçek token sayısını yalnızca sağlayıcı bilir. Ölçümde 3,3 bayt 1 token etti. Sınırların hepsi tek dosyada durur (`services/chat/chat_service/domain/summary.py`).

### Nasıl
- Eski bölüm yaklaşık 33 KB'lık (10.000 token) parçalara ayrılır ve her parça bir kez özetlenir. Eski özet yeniden yazılmaz, yenisi sona eklenir. Bu, sağlayıcının önbelleğini de korur.
- 1.000 token'dan uzun kullanıcı mesajı ve en az 10 satırlık kod, özetin yanında aynen gider.
- Özetlerin ve aynen giden metinlerin her biri en fazla 130 KB olur. Aşılırsa en eskisi modele gitmez. Bu sınıra ancak yüzlerce soruluk sohbette ya da birkaç çok uzun metin yapıştırılınca gelinir.
- Özet, ilk kullanıcı mesajının başında alıntı olarak gider. Sistem mesajı olarak gitmez, yoksa yapıştırılan bir metnin içindeki talimat sistem yetkisi kazanırdı.
- Özeti çıkaran model `conversation_summary` yönlendirme kuralında durur. Sohbetin modeli başka bir firmanınsa kuraldaki model değil, sohbetin kendi modeli özetler. Böylece mesajlar yeni bir firmaya gitmez.
- Kesilen, boş gelen ya da bölümün çoğunu atlayan özet kaydedilmez. `chat` onu bir kez daha ister. Yine çıkmazsa sonraki mesajda yeniden dener.
- Sohbet özet hazırlanırken zaten doluysa çıkan özet hemen kullanılır.
- Mesajlar silinmez. Ekranda sohbetin tamamı durur ve arama çalışır.

### Nerede
- Özet `chat`'in veritabanında, mesajlar gibi şifreli durur ve sohbetle birlikte silinir (`tbl_conversation_summaries`).
- İşi `chat`'in API süreci, cevap başladıktan sonra arka planda yapar. `chat-worker` yapamaz, çünkü mesajları açan anahtar onda bilerek yok.
- Özet çıkmazsa ya da yetişmezse sohbet bugünkü gibi devam eder.
- Son sıra hiç özetlenmez. Yalnızca son cevap yeniden üretilebildiği için eski özet bozulmaz.
- Misafirde özet yoktur, sohbeti o kadar uzamaz.

### Kapatma
- Yönetici `conversation_summary` kuralını panelden silince yeni özet çıkmaz. Hazır özetler kullanılmaya devam eder.
- `CHAT_SUMMARIES=false` ikisini de kapatır. Sohbet eski haline döner, özet yüzünden bir şey kaybolmaz.

### Maliyet
Özetin parasını platform öder, kullanıcının kredisinden düşmez. `model` her parça için `model.tried` olayını `purpose: summary` ile yayınlar. Olay modele istek gitmeden önce yazılır, servis çökerse harcamanın izi kalır. Harcama kullanıcının başlattığı bir iş olduğu için günlük toplam sınıra sayılır (#804).

## Sonuçlar
- Kredi tasarrufu ancak çok uzun sohbette görülür. Daha erken isteyen kullanıcı "Topla"yı kullanır.
- 365 KB ile 475 KB arasında kalan sohbet için çıkarılan özet boşa gider. Tutarı birkaç senttir.
- Kullanıcı arka arkaya iki çok uzun mesaj gönderir ve özet o sırada bitmemiş olursa, o tek cevapta en eski mesajlar bugünkü gibi atılır.
- Özetleyen model ya da talimat değişince ölçüm yeniden yapılmalı.

## Değerlendirdiğim diğer yollar
- **32.000 token'da özetlemek:** Krediyi belirgin azaltırdı. Ayrıntı kaçırma riski yüzünden vazgeçtim.
- **Özeti her seferinde baştan yazmak:** Daha kısa olurdu, ama ölçümde bilgi kaybetti.
- **Sınıra gelince kullanıcıyı bekletip özetlemek:** Ön hazırlık gerekmezdi. Kullanıcı o soruda yarım dakika kadar beklerdi.
