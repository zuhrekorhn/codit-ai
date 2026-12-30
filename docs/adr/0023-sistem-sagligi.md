# 0023 — Sistem sağlığını `usage`'ın toplaması

Durum: Kabul edildi · Tarih: 2026-12-30

## Bağlam
Panelde servislerin, veritabanının, kuyrukların ve LiteLLM'in durumunu tek sayfada görmek istiyorum (#341). Bugün bunu yalnızca Docker'ın listesine ya da Grafana'ya bakarak anlıyorum.

Durumu bir servisin toplaması gerekiyor. Yeni servis açmıyorum (ADR 0001). Panelin sunucusu da servislere yalnızca gateway üzerinden gidiyor, RabbitMQ'yu ve LiteLLM'i göremiyor.

Planı kod yazmadan önce bağımsız bir senior ve bir principal mühendise incelettim.

## Karar

### Durumu `usage` toplar
- Uç `GET /v1/admin/usage/system-health`. Yalnızca iki adımlı giriş yapmış yönetici çağırabilir.
- `usage`'ı seçtim, çünkü yönetici raporlarını o veriyor ve kullanıcının isteği ondan geçmiyor. Bu iş `usage`'ı yavaşlatsa bile sohbet etkilenmez.
- `usage` bugüne kadar başka bir servisi çağırmıyordu. Bu uç ilk istisna. Servislerden yalnızca durum ve sayı okur.
- İstek gelince hepsine aynı anda sorar ve cevabı saklamaz. Geçmiş ve alarm bu işin parçası değil (#328, #342).

### Her servis kendi durumunu söyler
- Her servis `GET /status` ucunu açar. Uç veritabanına ve kullanıyorsa Redis'e ulaşıp ulaşmadığını, giden kutusunda bekleyen olayları söyler. Başka servisin veritabanı okunmadığı için bunu `usage` kendisi bulamaz.
- Uç token istemez, `/ready` gibi yalnızca Docker ağının içinden açılır. Token isteseydi Keycloak kapanınca bütün servisler kapalı görünürdü. Cevapta adres, sürüm ve hata metni yoktur.
- `/ready` değişmez. O uç "istek alabilir miyim" sorusuna 200 ya da 503 ile cevap verir.
- PostgreSQL ve Redis'e `usage` ayrıca sormaz, durumlarını servislerin cevaplarından çıkarır.

### Worker'ı RabbitMQ'dan anlarım
- Worker'ların HTTP ucu yok. Dinlediği kuyrukta dinleyen yoksa worker kapalıdır.
- `account-worker` ve `model-worker` hiçbir olayı dinlemiyor. İkisine `account-worker.alive` ve `model-worker.alive` kuyruklarını açıyorum. Bu kuyruklara hiçbir olay gelmiyor, yalnızca dinleyeni sayıyorum.
- Worker'ın veritabanına düzenli olarak "buradayım" yazmasını seçmedim, çünkü her servise yeni bir tablo ve migration gerekirdi.
- Sayıları RabbitMQ'nun parola istemeyen ölçüm ucundan okuyorum. Yönetim ucu `usage`'a RabbitMQ'nun parolasını vermemi gerektirirdi.

### Bilmediğimi 0 göstermem
- Dört durum var: çalışıyor, sorunlu, ulaşılamıyor, bilinmiyor.
- Okunamayan sayı `null`, durumu "bilinmiyor" olur. RabbitMQ kapalıysa worker'lar "kapalı" değil "bilinmiyor" görünür.
- Ölü mektup kuyruğunda tek bir olay bile varsa o kuyruk sorunludur. Gönderilemeyen olay 5 dakikayı geçerse servis sorunludur. Grafana panosu da aynı süreyi kullanıyor.

### Süre sınırları
- Her soru toplam en fazla 4 saniye sürer ve tekrar denenmez. Panel 5 saniye beklediği için donmuş tek bir servis bütün sayfayı düşürmemeli.
- Her hedefin kendi istemcisi ve devre kesicisi var. Token doğrulayan Keycloak istemcisini paylaşmıyorum, yoksa bu sayfanın hataları yönetici girişini etkilerdi.

## Bilerek bıraktığım eksikler
- `usage` ya da gateway kapanırsa sayfa açılmaz.
- Keycloak kapanırsa sayfa bunu yalnızca birkaç dakika gösterebilir. Yöneticinin token'ı 5 dakikada bitiyor ve Keycloak olmadan yenilenmiyor.
- Donup kalan ama kapanmayan worker geç fark edilir, çünkü RabbitMQ bağlantının koptuğunu hemen anlamaz.
- Bir servisin birden fazla kopyası olursa sayfa yalnızca cevap veren kopyayı gösterir (#451).
- Görselin dosya deposuna bakılmaz. `usage` o ağda değil (ADR 0016).

## Ne zaman yeniden düşünürüm
Sunucuda izleme kurulunca (#328) aynı bilgi Prometheus'ta da duracak. O zaman sayfanın sayıları oradan okuyup okumayacağına bakarım.
