# 0003 — Mesaj kuyruğu: RabbitMQ

Durum: Kabul edildi · Tarih: 2026-12-04

## Bağlam
Servisler birbirine "mesaj tamamlandı", "model eklendi" ya da "ödeme alındı" gibi olayları asenkron gönderecek. Bunun için bir mesaj kuyruğu gerekiyor.

## Karar
RabbitMQ'yu seçtim. Olayları JSON Schema ile `contracts/events/` altında tanımlıyorum. Her olay kendine özgü bir `event_id` ve bir `trace_id` taşır. İşlenemeyen olaylar ölü mektup kuyruğuna (dead letter queue) düşer.

## Sonuçlar
- Artı: Bu ölçekte en yaygın kullanılan genel amaçlı kuyruk. Olgun, belgesi bol ve bir yönetim ekranı var.
- Eksi: Saniyede milyonlarca olay için Kafka daha uygun olurdu. Bu ölçeğe gelirsem kararı yeniden değerlendireceğim.
