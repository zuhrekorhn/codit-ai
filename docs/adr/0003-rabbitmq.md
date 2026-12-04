# 0003 — Mesaj kuyruğu: RabbitMQ

Durum: Kabul edildi · Tarih: 2026-12-04

## Bağlam
Servisler arası asenkron olaylar (mesaj tamamlandı, model eklendi, ödeme alındı) için bir mesaj kuyruğu gerekiyor.

## Karar
RabbitMQ kullanılır. Olaylar JSON Schema ile `contracts/events/` altında tanımlanır. Her olayın tekil `event_id`'si ve `trace_id`'si olur. İşlenemeyen olaylar ölü mektup kuyruğuna (dead letter queue) düşer.

## Sonuçlar
- Artı: bu ölçekte en yaygın kullanılan genel amaçlı kuyruk; olgun, belgesi bol; yönetim ekranı var.
- Eksi: çok yüksek hacimli olay akışı (milyonlarca/saniye) için Kafka daha uygun olurdu; bu ölçeğe gelinirse yeniden değerlendirilir.
