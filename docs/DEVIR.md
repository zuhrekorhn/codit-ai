# Devir belgesi

Bu belge sistemi benden devralan kişi için. Sistemin ne olduğunu, nereye bakılacağını ve bir şey bozulunca ne yapılacağını anlatır. Kurulum, güncelleme ve sırlar [KURULUM.md](KURULUM.md)'de.

Bağlantı verdiğim diğer belgelerdeki komutlarda `--profile apps` gibi bir ek varsa onu sunucuda yazma. Açılacak parçaları `.env` seçiyor, ek yazılınca compose hata verip duruyor.

## Sistem kısaca

Kullanıcı siteye yazar. İstek Traefik'ten geçip altı servisten birine gider, cevabı LiteLLM üzerinden yapay zekâ sağlayıcısı üretir. Yöneticiler ayrı bir panel kullanır.

| Parça | Ne yapar | Kapanırsa ne olur |
| --- | --- | --- |
| `traefik` | Dışarıdan gelen her isteği karşılar | Hiçbir sayfa açılmaz |
| `web`, `admin` | Site ve yönetim paneli | O sayfa açılmaz |
| `keycloak` | Üyelik ve giriş | Yeni giriş yapılamaz. Açık oturumlar da birkaç dakika içinde yenilenemez hale gelir |
| `account` | Üyeler, onaylar, yöneticiler | Kimse siteye giremez, girmiş olanlara da sayfa hata gösterir |
| `chat` | Sohbetler ve mesajlar | Sohbet açılmaz |
| `model` | Model listesi, kurallar, fiyatlar | Cevap gelmez |
| `billing` | Kredi, paketler, harcama freni | Cevap gelmez, çünkü kredi mesajdan önce ayrılıyor |
| `usage` | Kullanım ve maliyet kaydı | Sohbet çalışır, panelin raporları açılmaz |
| `media-jobs` | Görseller | Görsel üretilmez ve açılmaz |
| `litellm` | Sağlayıcılara giden yol, anahtarları tutar | Cevap ve görsel gelmez |
| `postgres` | Bütün veriler | Hiçbir şey çalışmaz |
| `redis` | Hız sınırları ve kısa süreli kayıtlar | Yeni mesaj gönderilemez, cevap gelmez |
| `rabbitmq` ve `-worker`'lar | Servislerin birbirine haber vermesi | Sohbet bir süre çalışır, krediler ve raporlar geç işlenir. `billing-worker` uzun süre kapalı kalırsa günlük harcama freni erken dolar ve cevaplar durur. Haberler kaybolmaz, açılınca hepsi işlenir |

Dosya deposu sunucunun dışındadır. Ona ulaşılamazsa görsel üretilmez ve açılmaz.

Ayrıntısı [ARCHITECTURE.md](ARCHITECTURE.md)'de, kullanıcının gözünden akışlar [AKISLAR.md](AKISLAR.md)'de.

## Devralırken alınacaklar

Sistemi yönetmek için şunlara erişim gerekir. Bunları benden teslim al ve devirden sonra parolaları değiştir:

- Sunucunun SSH erişimi ve sunucu sağlayıcısının hesabı
- Alan adının ve sertifikanın yönetildiği hesap
- GitHub reposu
- Parola yöneticisindeki `.env` kopyası ve üç ana anahtar
- Dosya deposunun, e-posta sağlayıcısının, Cloudflare'ın ve model sağlayıcılarının hesapları
- Yedeklerin durduğu yer
- Panelde senin adına bir yönetici hesabı ([nasıl açılır](KURULUM.md#ilk-yönetici))

## Düzenli yapılacaklar

Bugün bunların hiçbiri kendiliğinden yapılmıyor ve sistem bir sorunu haber vermiyor. Sunucu kurulunca yedeği #327'de, alarmları #342'de otomatikleştireceğim.

| Ne zaman | Ne |
| --- | --- |
| Her gün | [Yedek al](../infra/README.md#yedek-ve-geri-yükleme) ve sunucunun dışına kopyala. Panelin Sistem sağlığı sayfasına bak. |
| Her hafta | `df -h` ile diske, panelin Maliyet sayfasından harcamaya bak. Bekleyen şikâyetleri oku. |
| Her ay | Bir yedeği başka bir makinede geri yükle ve bir sohbetle bir görsel aç. Güvenlik güncellemesi gelen sürüme geç. |
| Süresi dolmadan | HTTPS sertifikasını yenile, sonra `docker compose restart traefik` çalıştır. |

Güncellemeler diskte eski imajları bırakır. `docker image prune -a` kullanılmayanları siler. Geri dönmek istersen eski sürüm yeniden iner.

Volume'lara dokunma. `docker compose down -v` ve `docker volume rm` bütün verileri siler ve geri alınamaz.

## Nereye bakılır

1. **Panelin Sistem sağlığı sayfası.** Sorunları cümleyle yazar ve 15 saniyede bir yenilenir. `usage`, Traefik ya da Keycloak kapalıysa bu sayfa sorunu gösteremez, o zaman sunucuya bakılır.
2. **Parçaların durumu.** Sunucuda, repo klasöründe:

   ```bash
   docker compose ps -a
   ```

   `-migrate` ile bitenlerde, `rabbitmq-setup` ve `litellm-keys`'te `Exited (0)` doğrudur. Diğerlerinde `Up` yazmalı. `Restarting` yazan parça açılıp kapanıyor demektir.
3. **Log.** Parçanın son yarım saatindeki hatalar ve uyarılar:

   ```bash
   docker compose logs --since 30m chat | grep -E '"level": ?"(warning|error|critical)"'
   ```

   Bu süzgeç altı servis, worker'ları, site ve panel içindir. `traefik`, `keycloak`, `litellm`, `postgres`, `redis` ve `rabbitmq` başka biçimde yazar, onlarda `grep` kısmını çıkar.

   Her parça en fazla 50 MB log tutar, eskisi silinir. Parça yeniden oluşturulunca eski log'u da gider. Log'da mesaj metni ve kişisel veri yoktur. Bir isteğin izini `trace_id` ile bütün servislerde arayabilirsin.
4. **Panelin API istek kayıtları.** Hangi isteğin hangi modelde neden hata aldığını gösterir.
5. **Panelin İşlem geçmişi.** Bir ayarı kimin ne zaman değiştirdiğini gösterir. "Dün çalışıyordu" denen sorunda buradan başlarım.

## Bozulunca ne yapılır

Bir parçayı yeniden başlatmak (`docker compose restart <parça>`) veri kaybettirmez. Ama önce log'una bak, çünkü yeniden başlatınca neden kapandığını bulmak zorlaşır.

| Belirti | Olası neden | Ne yapmalı |
| --- | --- | --- |
| Hiçbir sayfa açılmıyor | Traefik kapalı, sertifikanın süresi dolmuş ya da `public.yml` bozuk | `docker compose logs traefik`. `public.yml` bozukken sağlık kontrolü yeşil kalır, hata yalnızca log'da yazar. |
| Site açılıyor, giriş yapılamıyor | Keycloak kapalı ya da sunucunun saati kaymış | `docker compose ps keycloak`, sonra `timedatectl`. |
| Üyelik ya da parola e-postası gelmiyor | E-posta sağlayıcısı reddediyor ya da parolası değişmiş | `docker compose logs keycloak`. `.env`'i düzelttikten sonra `scripts/keycloak_admin.py update-settings` çalıştır. |
| Hiçbir modelden cevap gelmiyor | `redis`, `billing`, `model` ya da `litellm` kapalı, sağlayıcı anahtarı geçersiz, sağlayıcıdaki bakiye bitmiş ya da kural yok | Önce Sistem sağlığı sayfasına bak. Orada sorun yoksa panelde Sağlayıcılar sayfasında anahtarın yanında "Çalışmıyor" yazıyor mu bak. Modeller sayfasındaki "Dene" düğmesi nedeni söyler, küçük bir ücreti vardır. `model`'in log'unda `routing.unavailable` varsa kuralı ya da fiyatı eksiktir. |
| Yalnızca bir model cevap vermiyor | O sağlayıcıda kesinti var | Sağlayıcının durum sayfasına bak. Uzun sürerse Yönlendirme kuralları sayfasında ana modeli değiştir. |
| Herkes "bugünkü sınır doldu" gibi bir uyarı alıyor | Günlük harcama freni dolmuş | Önce Maliyet sayfasında harcamayı kimin yaptığına bak. Harcama olağansa `billing-worker`'ın açık olduğuna bak, kapalıyken fren erken dolar. O da açıksa sınırı panelden yükselt. |
| Görsel üretilmiyor ya da açılmıyor | Dosya deposuna ulaşılamıyor | `docker compose logs media-jobs`. Deponun adresini, anahtarını ve bölgesini kontrol et. |
| `files.master_key_missing` ya da `MasterKeyError` | Ana anahtar yanlış ya da eksik | `.env`'deki değeri parola yöneticisindekiyle karşılaştır. Yeni anahtar üretme, eskisini bul. |
| Log'da `moderation.unavailable` | İçerik denetimi cevap vermiyor, mesajlar denetlenmeden geçiyor | OpenAI anahtarına bak, sonra `docker compose up -d --no-deps --force-recreate litellm-keys` çalıştır. |
| Sistem sağlığı "arka plan süreci kapalı" yazıyor | Worker açılamıyor | `docker compose logs <servis>-worker`. |
| Sistem sağlığı "olaylarını … dakikadır gönderemiyor" yazıyor | RabbitMQ'ya ulaşılamıyor | `docker compose ps rabbitmq`. RabbitMQ açılınca bekleyen olaylar kendiliğinden gider. |
| Sistem sağlığı "işlenemeyen … olay var" yazıyor | Bir olay ölü mektup kuyruğuna düşmüş | [Aşağıdaki](#işlenemeyen-olaylar) adımlar. |
| Disk doldu | Yedekler ya da eski imajlar | `df -h` ve `docker system df`. Dışarıya kopyalanmış yedekleri ve kullanılmayan imajları sil. |
| Güncellemeden sonra bozuldu | Yeni sürüm | [Eski sürüme dön](KURULUM.md#eski-sürüme-dönmek), nedenini sonra ara. |
| Sunucu gitti ya da veriler bozuldu | | [Yedekten dön](KURULUM.md#4-yedekten-dönmek). |

### İşlenemeyen olaylar

Bir servis bir olayı beş denemede işleyemezse RabbitMQ onu ölü mektup kuyruğuna (`.dlq`) ayırır. Olay orada kaybolmadan bekler. Hangi kuyrukta kaç olay olduğunu şu komut gösterir:

```bash
docker compose exec rabbitmq rabbitmqctl list_queues name messages consumers
```

1. Kuyruğun adı servisi söyler. O servisin worker log'unda hatanın nedenini bul ve düzelt. Düzeltmeden taşınan olay yeniden aynı kuyruğa düşer. Log'da `consumer.wrong_sender` yazıyorsa olayı, onu göndermemesi gereken bir servis göndermiştir. O olayı taşıma. Satırdaki `sender` alanı gönderen servisin adıdır, önce o servise bak. Alan boşsa olay büyük olasılıkla güncelleme sırasında eski sürümden kalmıştır.
2. RabbitMQ'nun ekranı dışarıya kapalıdır, SSH üzerinden açılır. Önce sunucuda adresini öğren, sonra kendi bilgisayarında tüneli aç:

   ```bash
   docker compose exec rabbitmq hostname -i
   ssh -L 15672:<adres>:15672 <kullanıcı>@<sunucu>
   ```

3. Tarayıcıda `http://127.0.0.1:15672` adresini aç. Kullanıcı adı `codit`, parola `RABBITMQ_PASSWORD`.
4. Olayları asıl kuyruğa [geri taşı](../infra/README.md#mesajı-geri-taşıma). Daha önce işlenmiş olay ikinci kez sayılmaz.

### Birine erişimi hemen kapatmak

- **Üye:** Panelde Kullanıcılar sayfasından engelle. Oturumları kapanır, verileri durur.
- **Yönetici:** Panelde Yöneticiler sayfasından yetkisini al. Telefonu ya da parolası çalındıysa sunucuda `uv run python scripts/keycloak_admin.py reset-phone ad@ornek.com` çalıştır.
- **Sızan sağlayıcı anahtarı:** Önce sağlayıcının kendi sitesinde kapat, sonra panelden yenisini gir.
- **Sızan başka bir sır:** [Sırlar](KURULUM.md#5-sırlar) tablosundaki adımı uygula. Sohbetlerin ana anahtarı (`CHAT_MASTER_KEYS`) sızdıysa oradaki komutlar [chat'in sızıntı sırasıyla](../services/chat/README.md#anahtar-değiştirme) çalıştırılır. Görsellerin anahtarı sızdıysa yeni anahtar yalnızca bundan sonraki görselleri korur.

## Bugünkü eksikler

Devralan kişinin bunları bilmesi gerekiyor. Yapılacakların hepsi [ROADMAP.md](ROADMAP.md)'de.

- Sistem bir sorun çıkınca kimseye haber vermiyor (#342). Canlıda Grafana da yok, geçmişe dönük ölçüm tutulmuyor (#328).
- Yedek elle alınıyor (#327).
- Yedekten sonra silinen hesapları ve sohbetleri yeniden silen bir komut yok (#327).
- Görselleri yeni ana anahtara geçiren bir komut yok (#369).
- Her şey tek sunucuda ve tek kopya. Sunucu kapanırsa site de kapanır (#326, #451).
- Güncelleme elle ve kısa bir kesintiyle yapılıyor (#326).
- KVKK metinleri taslak. Hazır olmadan şirket dışından kullanıcı alınmaz (#367).
