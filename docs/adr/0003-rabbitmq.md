# 0003 — Mesaj kuyruğu: RabbitMQ

Durum: Kabul edildi · Tarih: 2026-12-04

## Bağlam
Servisler birbirine "mesaj tamamlandı", "model eklendi" ya da "ödeme alındı" gibi olayları asenkron gönderecek. Bunun için bir mesaj kuyruğu gerekiyor.

## Karar
RabbitMQ'yu seçtim. Olayları JSON Schema ile `contracts/events/` altında tanımlıyorum. Her olay kendine özgü bir `event_id` ve bir `trace_id` taşır. İşlenemeyen olaylar ölü mektup kuyruğuna (dead letter queue) düşer.

## Sonuçlar
- Artı: Bu ölçekte en yaygın kullanılan genel amaçlı kuyruk. Olgun, belgesi bol ve bir yönetim ekranı var.
- Eksi: Saniyede milyonlarca olay için Kafka daha uygun olurdu. Bu ölçeğe gelirsem kararı yeniden değerlendireceğim.

## Güncelleme (2026-12-31)

Her servise ayrı bir RabbitMQ kullanıcısı açtım (#1117). Önceden bütün servisler her şeyi yapabilen `codit` kullanıcısıyla bağlanıyordu. Bir servis ele geçirilse bütün kuyrukları okuyabilir ve başka servislerin adına olay gönderebilirdi.

- Her kullanıcı yalnızca kendi kuyruğunu okuyabiliyor ve yalnızca kendi olay türlerini gönderebiliyor. Yetki tablosu `contracts/events/README.md` içindeki "Kullanıcılar" bölümünde.
- RabbitMQ'nun izinleri olayın gövdesine bakmıyor. Bu yüzden dinleyen servis, RabbitMQ'nun doğruladığı gönderen adını (`user_id`) da denetliyor. Olay, türünü yayınlayan servisten gelmediyse işlenmiyor.
- Eksi: Ele geçirilen bir servis kendi olaylarını yine gönderebilir. Yeni bir olay türü eklerken şemanın yanında izni ve gönderen listesini de güncellemem gerekiyor. Unutursam testler kırmızı oluyor.
