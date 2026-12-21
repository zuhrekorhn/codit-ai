# 0016 — Dosya deposu

Durum: Kabul edildi · Tarih: 2026-12-21 · Güncelleme: 2026-12-21 (depo çağrılarının thread havuzu, #353)

## Bağlam
`media-jobs` görselleri şifreleyip bir S3 uyumlu depoya yazacak (ADR 0015). Yol haritası depo olarak MinIO diyordu. MinIO'nun topluluk sürümü Aralık 2025'te bakım moduna girdi, 2026'da arşivlendi ve imajları Docker Hub'dan kaldırıldı. Yeni bir kurulumda kullanmıyorum.

#352 dört soruya cevap istiyor:
- Yerelde hangi depoyu kuracağım?
- Kod S3'ün ne kadarını kullanacak?
- Dosyalara kim erişebilecek?
- Silinen dosya gerçekten nasıl yok olacak?

Planı bağımsız bir senior ve bir principal mühendise inceletim. Senior her iddiayı SeaweedFS 4.58 ile denedi. Üçüncü turun sonunda bu kararlarda anlaştık.

## Karar

### Yerelde SeaweedFS, canlıyı sonra seçiyorum
Yerelde ve CI'da SeaweedFS 4.58'i tek konteynerde (`weed mini`) çalıştırıyorum. Lisansı Apache-2.0. `mini` yalnızca yerel ve CI içindir. Canlıda kullanılmaz.

Canlı depoyu şimdi seçmiyorum. Kod S3'ün küçük bir alt kümesini kullanıyor, depo da yalnızca şifreli bayt görüyor. Bu yüzden canlıda yönetilen bir S3 de seçilebilir (AWS S3, Cloudflare R2, Hetzner) kendi kurduğumuz bir SeaweedFS de. Seçim dışarıdan kullanıcı almadan önce, Faz 5'te yapılacak. Ölçütleri:

- **Veri nerede duracak.** Görselin yurt dışındaki bir depoda durması KVKK'ya göre aktarım sayılır mı, bunu avukata soruyorum. Dosya şifreli ve anahtar bizde olsa da sağlayıcının erişim log'larında nesne adları kalıyor.
- **Çıkış ücreti.** Her okuma `media-jobs`'tan geçiyor. Depo, servislerin çalıştığı yerle aynı bölgede olmalı.
- **Versioning yok.** Yanlış bir silme geri alınamaz. Bu yüzden toplu silme yolunun freni var (aşağıda).
- **Ortam ayrımı.** Her ortamın kendi bucket'ı ve kendi kimliği olur. Staging canlının bucket'ına ulaşamaz. Bucket adı ayardır, çünkü AWS'de adlar bütün dünyada tek.
- **Aynı testler.** `tests/infra/test_storage.py` adresi, anahtarları, bölgeyi ve adres biçimini ortamdan alır. Aday depoya karşı çalıştırılır, geçmeyen depo seçilmez.
- **SeaweedFS'i kendimiz kurarsak:** `weed server`, JWT (`security.toml`), `[guard] white_list`, gRPC için mTLS sertifikaları ve S3 dışındaki her port ayrı bir ağda.

### Kodun kullandığı S3
- PutObject, GetObject, HeadObject, DeleteObject ve önekle sayfalı ListObjectsV2. İmza SigV4.
- Bölge ayardır (`MEDIA_JOBS_STORAGE_REGION`, varsayılan `us-east-1`). Bölge imzaya girdiği için yanlış bölge her isteği bozar. Hetzner `fsn1`, R2 `auto` bekliyor.
- Adres biçimi ayardır (`MEDIA_JOBS_STORAGE_ADDRESSING_STYLE`). Yerelde `path`. AWS yeni özelliklerini yalnızca virtual-hosted adresle veriyor.
- Kullanmadıklarım: imzalı adres, ACL, bucket policy, depo tarafı şifreleme, versioning, lifecycle kuralı, multipart, ETag ve koşullu yazma. Silmeyi uygulama yapar. Görsel birkaç MB olduğu için tek parça yeter. Video gelince bakacağım.
- Kimliğin List izni de olmalı. List izni olmayan kimlik AWS'de olmayan nesne için 404 yerine 403 alıyor.

### İstemci: boto3, ayrı thread havuzunda
Üç kütüphaneye baktım:

- **aiobotocore.** Async ve botocore'un imzasını kullanıyor. Ama repoda olmayan ikinci bir HTTP katmanı getiriyor (aiohttp, yarl, multidict, frozenlist). botocore'u sıkı sabitliyor ve botocore'un gerisinden geliyor.
- **obstore.** Python bağımlılığı yok ve async. Ama yalnızca veri yolunu biliyor: ACL, bucket policy ve bucket açma isteklerini gönderemiyor. Erişim kuralının testleri tam bu istekleri deniyor. Ayrıca 0.x sürümünde.
- **boto3.** Olgun, S3'ün bütün API'si var. Getirdiği urllib3 zaten lock'ta. Senkron, bu yüzden async koddan ayrı bir thread havuzunda çağrılıyor.

boto3'ü seçtim. Kurallar:

- İstemci servis açılırken bir kez kurulur: `boto3.session.Session().client(...)`. boto3'ün varsayılan session'ı thread'ler arasında güvenli değil.
- Depo çağrıları kendi `anyio.CapacityLimiter`'ından geçer (16). botocore'un `max_pool_connections` ayarı da 16. anyio'nun varsayılan 40'lık havuzu FastAPI'nin senkron işleriyle ortak. Yavaşlayan bir depo o havuzu tüketip sağlık kontrolü dahil bütün API'yi durdurabilirdi.
  - *Güncelleme (2026-12-21):* `anyio.CapacityLimiter` yerine 16 işçili kendi `ThreadPoolExecutor`'ım ve bir `asyncio.Semaphore(16)` var (`media_jobs_service/adapters/storage_pool.py`). anyio'nun `to_thread.run_sync`'i asyncio'nun kendi iptalinde (`asyncio.timeout`, `task.cancel()`) hemen dönüyor ve jetonu thread bitmeden bırakıyor. Böylece "en fazla 16 çağrı" sözü tutmuyordu. Şimdi jeton thread bitince bırakılıyor. İndirmeler ayrıca 12'lik bir sınırdan geçiyor, yazma ve silmeye her zaman en az 4 yer kalıyor. Yerel SeaweedFS'te 20 MiB'lık bir yazma 0,08 sn, okuma 0,03 sn sürdü.
- `request_checksum_calculation` ve `response_checksum_validation` `when_required`. botocore 1.36'dan beri her isteğe CRC32 ekliyor, akan gövdede aws-chunked ve trailer kullanıyor. Bazı S3 uyumlu depolar bunu reddediyor. Bütünlüğü zaten şifrenin doğrulama etiketi sağlıyor. Gövde her zaman `bytes`.
- Süre: bağlantı 2 sn, okuma 10 sn, botocore'un standart modunda en fazla 3 deneme. Depo işi en kötü yaklaşık 40 saniye sürer. LiteLLM'in bekleme sınırı, depo ve commit birlikte işin 5 dakikalık süre sınırına sığar.
- `botocore`, `boto3` ve `urllib3` log'ları `LOG_LEVEL`'dan bağımsız olarak WARNING'de durur. İmzalı isteğin başlıkları log'a düşmez.
- Bellek: tek parça şifreleme dosyayı bellekte açıyor. Bir istek şifreli bayt, açık bayt ve cevap için 20 MiB'lık dosyanın 2–3 katını tutar. Havuz aynı anda en fazla 16 isteğe izin verdiği için üst sınır yaklaşık 1 GiB. Arayüzün sunucusunun tamponu buna dahil değil.

### Her dosyanın kendi anahtarı var
ADR 0015 dosyaları `chat`'teki gibi paylaşılan veri anahtarlarıyla şifrelemeyi yazıyordu. Bu kararla değiştiriyorum: her dosyanın kendi rastgele AES-256 anahtarı var. Anahtar ana anahtarla şifrelenir ve dosyanın satırında durur (`tbl_media_files.key_encrypted`). Şifrelenirken dosyanın kimliğine bağlanır, başka bir satıra kopyalansa açılmaz.

İki nedeni var:

- **Silinen dosya gerçekten açılamaz.** SeaweedFS silinen nesneyi önce yalnızca işaretliyor, baytlar diskte vacuum çalışana kadar duruyor. Canlı deponun yedeğinde de kopya kalabilir. Paylaşılan anahtarla bu kopyalar anahtar emekliye ayrılana kadar, yani bir yıla kadar açılabilirdi. Dosyanın kendi anahtarı satırla birlikte gidince kalan kopya açılamaz. Yalnızca silinmeden önce alınmış veritabanı yedeği, WAL ve PITR arşivi durdukça açılabilir.
- **Veri anahtarını değiştirmek gerekmiyor.** Paylaşılan anahtarı değiştirmek bütün dosyaları indirip yeniden şifrelemek demekti. Ana anahtar değişince yalnızca satırlardaki küçük anahtarlar yeniden şifrelenir. Bir anahtar sızarsa yalnızca bir dosya açılır.

Bu ADR 0009 ile çelişmiyor. 0009 kullanıcı ya da çalışma alanı başına anahtarı reddediyordu, dosya başına anahtarı değil.

### Yazma ve silme sırası
Doğruluğun tek kaynağı `media-jobs`'un veritabanı. Bu sıralar değişmez:

**Yazma.**
1. `startJob` işi `running` yaparken dosyanın kimliğini de işin satırına yazar.
2. Görsel gelince şifrelenir ve `{workspace_id}/{file_id}` adıyla depoya yazılır.
3. Dosyanın satırı (anahtarıyla), işin sonucu ve olay tek bir transaction'da yazılır.

Koşullu yazma 0 satır döndürürse iş bu arada süpürülmüştür. Görev nesneyi siler. Commit'in sonucu belirsizse (bağlantı koptu) nesne silinmez, karar süpürücüye kalır. Commit olmadıysa dosyanın anahtarı hiç kaydedilmemiştir ve nesne zaten açılamaz.

**Silme.**
1. Tek bir transaction'da `deleted_at` dolar ve `key_encrypted` silinir. Dosya o anda okunamaz, depoya ulaşılamasa bile.
2. Nesne silinir. Olmayan nesne başarı sayılır.
3. Satır silinir.

Satır hiçbir zaman nesneden önce silinmez.

**Sahipsiz nesne.** Asıl yol veritabanı. Süpürücü, yarıda kalan işin nesnesini işin satırındaki dosya kimliğiyle siler. Hesap silinince `{workspace_id}/` öneki iki kez listelenir: olay gelince ve işlerin en uzun süresi geçince. Bir de günde bir tam liste var. Bu, versioning olmadan geri alınamayan tek toplu silme yolu. Bu yüzden freni var:

- Yalnızca `{uuid}/{uuid}` biçimindeki ve 24 saatten eski anahtarlar aday olur. Başka bir biçime hiç dokunulmaz.
- Aday yalnızca dosya satırlarında aranır. İşlerin dosya kimliklerine bakılmaz, çünkü 24 saattir süren bir iş olamaz. Yarıda kalmış bir işin geç gelen yazması da böylece yakalanır.
- Tur başına bir üst sınır var. Veritabanında hiç dosya yokken depoda nesne varsa ya da adayların oranı eşiği geçerse tur durur ve alarm verir. Yanlış, boş ya da yedekten dönmüş bir veritabanı böyle yakalanır.
- İlk çalışmalar yalnızca sayar, silme bir ayarla açılır.

Acele etmeye gerek yok. Bu nesnelerin anahtarı hiç kaydedilmediği için kişisel veri riski taşımıyorlar, yalnızca yer kaplıyorlar.

**Depodaki nesne.** Adı `{workspace_id}/{file_id}`. `workspace_id` takma adlı bir kimliktir, kişinin kim olduğunu söylemez ama sağlayıcının log'unda görünür. Content-Type her zaman `application/octet-stream`, gerçek tür veritabanında. Nesneye metadata yazılmaz. Dosyanın adı (yükleme gelince) depoya hiç gitmez.

**Boyut.** Dosya şifresiz halinde en fazla 20 MiB. Sınır yazmadan önce uygulanır. Okurken GetObject'in boyutu tam olarak `size_bytes + 29` olmalı (1 bayt sürüm, 12 bayt nonce, 16 bayt etiket). Değilse dosya açılmaz. Kesilmiş ya da yer değiştirmiş dosya böyle erken yakalanır.

### Yerel kurulumun erişim kuralı
- Depo yalnızca `127.0.0.1:8333`'ten, yani S3 portundan, makineye açılır.
- Tek kimlik `media-jobs`. Yalnızca `media-files` bucket'ında okuma, yazma ve listeleme yetkisi var. Admin kimliği yok. Bucket'ı açılışta `-bucket` açar. Konteynere `AWS_ACCESS_KEY_ID` verilmez, verilirse `mini` bir admin kimliği açıyor.
- SeaweedFS'in iç parçaları da port açıyor: filer, master, volume ve gRPC. Bunların kendi kimlik denetimi yok. Senior aynı ağdaki başka bir konteynerden filer'ın HTTP portuyla bir nesneyi okuyup silebildi. gRPC portundan `weed shell` ile nesne de silebildi. İki koruma kurdum:
  - **Ayrı ağ.** `storage` yalnızca kendi `storage` ağında. O ağda ileride yalnızca `media-jobs` olacak. gRPC'yi koruyan tek şey bu.
  - **JWT.** Açılış betiği her açılışta rastgele JWT anahtarlarıyla `security.toml` yazar. Filer'ın ve volume'un HTTP yolu artık imzasız isteğe 401 dönüyor. Dosya `seaweed` kullanıcısının değilse SeaweedFS onu sessizce atlayıp JWT'siz açılıyor. Betik bu yüzden dosyayı o kullanıcı olarak okumayı dener, okuyamazsa konteyner açılmaz.
- Kapattığım parçalar: telemetri (varsayılan açık, anonim istatistik gönderiyor), admin arayüzü, WebDAV, MQ, Iceberg, Lance, vektör, IAM ucu ve otomatik bucket açma.
- Açık portlar bir testle denetlenir. SeaweedFS'in yeni bir sürümü varsayılan olarak açık yeni bir parça getirirse test kırılır.
- İmaj etiketiyle ve digest'iyle sabit. Tek bakımcılı bir imaj ve depo anahtarlarını görüyor.

## Değerlendirdiğim diğer yollar
- **MinIO.** Arşivlendi, imajı yok.
- **RustFS.** Apache-2.0, ama 1.0 sürümü Eylül 2026'da çıktı, çok genç.
- **Garage.** Kurulumda düğüm düzeni adımları gerekiyor ve S3 kapsamı dar. Lisansı AGPL-3.0, ama değiştirmeden ağ servisi olarak kullanmak yükümlülük getirmiyor. Bu yüzden lisans eleme gerekçesi değil.
- **Ceph RGW.** Yerel için ağır.
- **Paylaşılan veri anahtarı.** Yukarıda.
- **Liste farkıyla saatlik silme.** Nesne sayısıyla büyüyor ve freni olmayan bir toplu silme olurdu. Veritabanından gitmek daha ucuz ve daha güvenli.

## Sonuçlar
- Artı: Depo yalnızca şifreli bayt görüyor ve kod S3'ün küçük bir kısmını kullanıyor. Canlı depoyu seçmek bir ayar ve bir test koşusu.
- Artı: Silinen dosya silme anında açılamaz hale geliyor.
- Artı: Erişim kuralını ve açık portları testler denetliyor.
- Eksi: Her okuma ve yazma bir ana anahtar işlemi. Bugün `.env`'deki anahtarla mikro saniyeler. KMS'e geçince okuma başına bir çağrı olur. Gerekirse kısa süreli bir bellek önbelleği eklerim.
- Eksi: Ana anahtar değişince bütün dosya satırlarının anahtarı yeniden şifrelenir. İş toplu yapılır, dosyalara dokunulmaz.
- Eksi: boto3 thread'de çalışıyor. Aynı anda en fazla 16 depo çağrısı yapılabiliyor. Görsel trafiği için bugün yeterli.
- Eksi: Yerel depo yaklaşık 300 MB indiriliyor ve boşken 64 MiB bellek kullanıyor.

## Ne zaman yeniden değerlendirilir
- Canlı depo seçilirken (Faz 5).
- Video geldiğinde: parça parça şifreleme ve multipart.
- SeaweedFS imajı yayından kalkarsa: kaynaktan derlemek ya da başka bir depo.
