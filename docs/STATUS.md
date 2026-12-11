# STATUS

Güncelleme: 2026-12-10
Faz: 1 bitti (dış cevaplar #19'da, Faz 4'e taşındı), sırada Faz 2 (Platform iskeleti) · Sprint 1 işleri bitti, Sprint 2'nin (14–20 Aralık) işleri öne alındı
Pano: https://github.com/users/zuhrekorhn/projects/2

## Son yapılanlar
- WrongStack reposu incelendi; temel alınmayacak, provider katmanı fikir kaynağı.
- Mimari plan v2 hazırlandı: mikroservis, 6 iş servisi (bkz. `docs/ARCHITECTURE.md`).
- Teknik kararlar verildi ve ADR olarak yazıldı (`docs/adr/0001`–`0005`).
- Repo iskeleti ve dokümanlar oluşturuldu.
- Çalışma kuralları `docs/CONTRIBUTING.md` dosyasında toplandı.
- Geliştirme araçları kuruldu: Git, Docker Desktop, VS Code, uv 0.13, Python 3.12.16 (uv ile), Node.js 26 LTS, GitHub CLI. Git kimliği ve `init.defaultBranch=main` ayarlandı.
- `.vscode/extensions.json` (önerilen eklentiler) ve `.vscode/settings.json` (Ruff, mypy, Prettier ayarları) eklendi; `.gitignore` bu iki dosyaya izin verecek şekilde düzenlendi.
- GitHub girişi yapıldı, VS Code'da önerilen 12 eklenti kuruldu.
- Git deposu başlatıldı, `.gitattributes` (LF satır sonu) eklendi, GitHub reposu açıldı (9 Aralık'ta herkese açık bulundu, özele alındı): https://github.com/zuhrekorhn/codit-ai
- 10 fazın her biri için GitHub milestone'u ve "Codit AI" Projects panosu oluşturuldu: https://github.com/users/zuhrekorhn/projects/2
- `chat` servisinin veritabanı şeması taslak v1 yazıldı: `services/chat/SCHEMA.md` (sohbet başlığı da şifreli; anonim sohbet `trial_session_id` ile).
- Tablo adlarına `tbl_` öneki kararı verildi, kural `docs/CONTRIBUTING.md`'ye yazıldı ve chat şemasına uygulandı.
- `billing` servisinin şeması 1. bölüm yazıldı: `services/billing/SCHEMA.md` (kredi girişleri, kredi hareketleri, rezervler).
- Fiyatlar dolar olarak gösterilip o günün kuruyla TL tahsil edilecek (yasal teyit bekliyor). Seçenekleri ve soruları ADR 0006 taslağına yazdım, karar Faz 6'dan önce verilecek.

- `billing` şemasına plan, paket ve abonelik tabloları eklendi. Kararlar: zam yenilemede uygulanır, iptal dönem sonunda geçerli olur, ek paket yalnızca abonelere satılır.
- `model` servisinin şeması yazıldı: `services/model/SCHEMA.md` (katalog, fiyat geçmişi, router kuralları, eval).
- `chat`, `billing`, `model`, `account`, `usage` ve `media-jobs` şemaları örnek veriyle tablo tablo birlikte incelendi.
- `account` servisinin şeması yazıldı: `services/account/SCHEMA.md` (kullanıcılar, çalışma alanları, üyelikler, onay geçmişi, deneme oturumları). Kararlar: `workspace_id`'yi `account` üretir; e-posta yalnızca Keycloak'ta durur; profil ilk girişte açılır; IP ve cihaz gizli anahtarla hash'lenir. `ARCHITECTURE.md` ve account `README.md` buna göre güncellendi.
- `usage` servisinin şeması taslak olarak yazıldı: `services/usage/SCHEMA.md` (ham kullanım kayıtları, günlük özet). Ham kayıt asıl, özet aynı transaction içinde güncellenir; her kayıt fiyat kopyası taşır; ücretsiz deneme mesajı da maliyetiyle kaydedilir. Kararlar: gün İstanbul saatine göre, ham kayıt 2 yıl / özet süresiz, hesap silinince sayılar isimsiz kalır.
- `media-jobs` servisinin şeması taslak olarak yazıldı: `services/media-jobs/SCHEMA.md` (işler, üretilen dosyalar). Kararlar: sağlayıcı adapter'ları (fal.ai, LiteLLM görsel) `media-jobs`'ta; görsel/video sohbetin içinde istenir, istek metni yalnızca `chat`'te durur; plan izni (`features`) ve kredi `billing` rezerviyle kontrol edilir. Buna bağlı olarak `billing` (plan özellikleri, rezervde `source`/`ref_id`), `chat` (`media_job_id`, `media.*` dinleme) ve `model` şemaları ile `ARCHITECTURE.md` güncellendi. İnceleme sonrası kararlar: iş süre sınırı görsel 5 dk / video 20 dk; başlangıçta durum ara ara sorulur, webhook sonra.
- Altı servisin veritabanı şema taslakları tamamlandı.
- İlk altı olayın şemaları yazıldı: `contracts/events/` (`user.registered`, `user.deleted`, `message.completed`, `message.failed`, `media.completed`, `media.failed`). Dinleyeni olmayan altı olay "planlanan" listesine alındı. Kararlar: maliyeti `model` hesaplar ve olayla gelir, `billing` dolar maliyetini krediye kendisi çevirir; hesap silmenin sahibi `account`, `user.deleted` olayıyla her servis kendi verisini siler ya da isimsiz yapar. Şemalar, README'ler ve `ARCHITECTURE.md` buna göre güncellendi.
- Git kuralı: yalnızca belge içeren değişiklikler doğrudan `main`'e girebilir; kod dal + PR ile.
- Plan dört alanda (mimari, platform, ödeme/KVKK, AI ürün) gözden geçirildi ve yeniden yazıldı. Bütün işler GitHub'da issue olarak açıldı (#2–#54): Faz 1 ve 2 ayrı task'lar, Faz 3–10 kontrol listeli üst issue'lar. Panoya haftalık "Sprint" alanı eklendi, Sprint 1–7 atandı.
- Kararlar: Görsel üretimi (Faz 8) ödemeden (Faz 9) önce geliyor; video ve PDF yükleme yayın sonrasına kaldı; router verisi için olaylara eklenecek alanlar belirlendi (#4); kişisel veri ve iş takibi kuralları `CONTRIBUTING.md`'ye eklendi. `ROADMAP.md` sprint takvimiyle güncellendi.
- İnceleme, şemalarda kodlamadan önce düzeltilmesi gereken çelişkiler buldu; bunlar Sprint 1 işleri oldu (#2–#8).

- #2 (1.1) bitti: hata olayları artık `usage` tablosuna yazılabiliyor (`model_id` ve token/birim kuralı yalnızca hatalı kayıtta gevşedi); şemalardan `additionalProperties: false` kalktı, sıkı kontrol yayınlayanın testine geçti (#8'de yazılacak); `message.failed`'e üye/deneme ayrımı eklendi; `ARCHITECTURE.md` iletişim tablosu tamamlandı.

- #3 (1.2) bitti: para birimleri kuralı netleşti (maliyet USD mikro-cent, satış fiyatı USD cent, tahsilat TL kuruş; ADR 0005'e güncelleme notu); model `status = inactive`, plan/paket `is_active = false`; maliyeti `model` hesaplar, `chat` yalnızca olayla iletir; rezerv HTTP, kesinleştirme/iptal olayla.

- #4 (1.3) bitti: router ve cevap verisi `message.completed` / `message.failed` olaylarına ve `usage` ham kaydına eklendi (`selection_mode`, `requested_model_id`, `task_type`, `classifier_version`, `fallback_from_model_id`; başarılıda `finish_reason`, önbellek token'ları). Değerleri `model` üretir. Kural: bir alan, değerini üreten bir şey olduğunda eklenir; güven puanı ve zorluk Faz 7'de.

- #5 (1.4) bitti, karar: kullanıcı cevabı durdurursa üretilen kısım ücretlendirilir (`message.completed` + `finish_reason = cancelled`); bizim taraftaki hatada kullanıcıdan kredi alınmaz, sağlayıcının kestiği ücret platform kaybı olarak `usage`'da görünür. `message.failed` artık hataya kadar harcanan token'ları ve fiyat kopyasını taşıyor.

- #6 (1.5) bitti: model fiyatına önbellek fiyatları (`cache_read_per_mtok`, `cache_write_per_mtok`; kopyaları olayda ve `usage`'da); chat mesajlarına yeniden üretme için `variant` (benzersizlik `(conversation_id, seq, variant)`, güncel cevap en büyük sürüm) ve `finish_reason`; sohbette `selected_model` → `selection_mode` + `selected_model_id`.

- #7 (1.6) bitti, karar: rezervin süresi işe göre (isteyen servisin süre sınırı + 10 dk pay: sohbet ve görsel 15 dk, video 30 dk); süresi dolmuş rezerve geç gelen "tamamlandı" haberi yine kesinleştirilir, geç gelen "hata" bir şey değiştirmez. İlke: rezerv güvencedir, fatura gerçek kullanımdır.

- #9 (1.8) bitti: `contracts/openapi/README.md` ve `common.yaml` yazıldı. Hata biçimi (Problem Details, RFC 9457; kullanıcı metni arayüzde `code`'a göre); kimlik (`uid` ve `wids` Keycloak token'ında, servisler `account`'a sormaz, çalışma alanı adreste); tekrarlanan istek (`Idempotency-Key` başlığı, servisler arası doğal anahtar); imleçli sayfalama; servisler arası kimlik (client credentials, `/internal/` uçlar dışarı açılmaz); W3C `traceparent`, `/v1/` sürümleme, genel JSON biçimi.

- #10 (1.9) bitti, karar: mesaj içeriği baştan parça listesi (`[{"type": "text", ...}]`), ilk sürümde yalnızca metin; Markdown cevapta gösterilir; kullanıcı mesajı en fazla 100.000 karakter (öneri).
- Dış inceleme (9 Aralık): bulgular doğrulandı, #55'te toplandı; bir kısmı ilgili issue'lara not olarak düşüldü (#8, #19, #28, #47, #52). Repo herkese açık bulundu, özele alındı.
- #55 (1.22) bitti. Küçük tutarsızlıklar düzeltildi (media-jobs, `lost_cost`, `trace_id` biçimi, `manual` ⇒ `requested_model_id`, chat mesaj sınırları, anonim sohbet temizliği). Tasarım kararları:
  - Yarıda kalan cevap: `chat` içinde dakikada bir çalışan bekçi görev, süre sınırı + 2 dk geçmiş mesajı `failed` (`interrupted`) yapar; cevap metni yalnızca bitince yazılır.
  - Hesap silme: usage'da kimlikler boşaltılmaz, sabit "silinmiş hesap" kimliğine çevrilir; günlük özet "silinmiş hesaplar" satırına eklenir.
  - Rezerv: tahmini maliyeti `model` hesaplar (USD mikro-cent), `chat` iletir, `billing` krediye çevirir.
  - ADR 0004 güncellendi: JWT serviste doğrulanır; hız sınırı gateway'de IP'ye, serviste kullanıcıya göre (Redis).
  - Sağlayıcı token sayısını göndermezse `model` kendisi sayar (az sayarak), `usage_estimated = true`.
  - Tekrarlanan istek + akan cevap: ikinci cevap üretilmez, aynı `message_id` döner; kaldığı yerden devam ilk sürümde yok.
  - Anonim sohbet üyelikten hemen sonra senkron sahiplenilir; olay yedek yol olarak kalır.
- Takvim kararı (9 Aralık): Faz 1'de yalnızca ilk mesajın API'leri (account, chat, model) yazılır; billing, usage, media-jobs API'leri (#14–#16) kendi fazlarına taşındı. Faz 2 (kod) 14 Aralık haftasında başlar. İlk gerçek API anahtarı Ocak ortasına kadar gerekmez (LiteLLM önce sahte modelle). İlk demo yine Faz 4'te.

- Python tarafında tek bir uv workspace kullanmaya karar verdik ve bunu ADR 0007'ye yazdık. Bütün servisler aynı `uv.lock` dosyasını paylaşacak. Servislerin birbirinin kodunu içe aktarmasını lint ile engelleyeceğiz, her Docker imajına da yalnızca o servisin bağımlılıkları kurulacak. Kararı hangi durumlarda yeniden düşüneceğimiz ADR'de yazıyor. Bu, #23'teki 2.1 maddesinin kararıydı.
- account servisinin HTTP sözleşmesini yazdık (#11, `contracts/openapi/account.yaml`). Profil, KVKK onayları, hesap silme ve ücretsiz deneme uçları burada. Ziyaretçi deneme oturumunu doğrudan account'tan açıyor ve aldığı misafir token'ını `X-Trial-Token` başlığıyla taşıyor.
  - Sözleşme iki kez bağımsız olarak incelendi ve bulunan sorunlar düzeltildi. Hesap silinince kullanıcı Keycloak'ta da kapatılıyor, silmeden önce de son beş dakika içinde giriş yapmış olması isteniyor. Zorunlu onaylar geri alınamıyor ve şimdilik yalnızca arayüzde denetleniyor; sunucu tarafındaki denetim Faz 3'te gelecek.
  - Bot saldırılarına karşı günlük toplam bir ücretsiz mesaj tavanı koyduk. Bu tavanı ve IP eşiğini ileride admin panelden değiştirebileceğiz, o zamana kadar değerler `.env` dosyasından okunacak.
- chat servisinin HTTP sözleşmesini iki parçada yazdık (#12, `contracts/openapi/chat.yaml`). İlk parçada sohbet ve mesaj uçları ile akan cevabın kuralları var. Boş sohbet açılmıyor, sohbeti ilk mesaj açıyor. Kullanıcının bağlantısı koparsa cevap arkada tamamlanıyor ve kaydediliyor.
  - İnceleme, aynı anda gelen isteklerin çift rezerv açabildiğini ve "Durdur" isteğinin başka bir sunucu sürecine düşünce cevabı durduramadığını gösterdi. İsteklerin sırasını netleştirdik ve bir sohbette aynı anda tek cevap akmasını veritabanı kuralına bağladık. "Durdur" artık yalnızca bir işaret koyuyor, cevabı bitiren her zaman onu üreten süreç oluyor.
  - İkinci parçada misafir uçları ve anonim sohbetin sahiplenilmesi var. Misafirin aynı isteği tekrar göndermesi artık ikinci bir ücretsiz hak harcamıyor. Sahiplenme ucunu da yalnızca giriş sırasında bir deneme oturumu bağlandıysa çağırıyoruz.
- model servisinin sözleşmesinin ilk parçasını yazdık (#13, `contracts/openapi/model.yaml`). Burada kullanıcının model seçtiği liste ve chat'in kullandığı üç iç uç var: tahmin, cevap üretme ve durdurma. chat önce "hangi model, en fazla ne kadar tutar?" diye soruyor, bu tutarla kredi ayırıyor, sonra cevabı istiyor. Cevabın son olayında gerçek maliyet geliyor.
  - Sohbet başlığı için yapay zekâ kullanmıyoruz. Başlık, ilk mesajın ilk 50 karakteri oluyor ve kullanıcı istediği zaman değiştirebiliyor. Model listesinde de şimdilik fiyat göstermiyoruz, çünkü kredi birimi henüz belli değil.
  - İnceleme birkaç önemli boşluk buldu. Hata olayında token alanları boş olabilmeliydi, durdurma isteği cevap başlamadan gelirse kaçırılabiliyordu, tahmin de önbellek fiyatını hesaba katmıyordu. Bunları düzelttik. Sohbet modelin kaldıramayacağı kadar uzarsa artık açık bir hata dönüyor; eski mesajları kırpma işi Faz 3'te.
- model sözleşmesinin ikinci parçası olan admin uçlarını yazdık ve #13'ü bitirdik. Admin buradan model ekliyor, değiştiriyor, aktif ve pasif yapıyor, fiyat giriyor ve yönlendirme kurallarını yazıyor.
  - Kararlar: yeni fiyat geçmişten başlayamıyor, en erken bir dakika sonra başlıyor. Henüz başlamamış bir fiyat yanlış girildiyse silinebiliyor, başlamış fiyat hiçbir zaman silinmiyor. Modeli aktif yapmak için eval şart değil, eval uçları Faz 4'te. `default` ve `trial` kuralları silinemiyor, yalnızca değiştirilebiliyor; bu iki kurala yalnızca metin modeli yazılabiliyor.
  - İnceleme on beş bulgu çıkardı, hepsi düzeltildi. En önemlileri: metin modeli yanlış geçide yazılabiliyordu, iki admin aynı anda kural yazınca veritabanı kilitlenebiliyordu, sohbet yedek modele sığmıyorsa boşa bir yedek denemesi yapılıyordu, ileri tarihli bir zam akan cevabın rezervini aşabiliyordu.
- 1.1'in örnek satırlarla gözden geçirmesi kapatıldı. İlk iki maddeyi konuştuk; 3. (üye ve misafir ayrımı) ve 4. (iletişim tablosu) maddeler atlandı, Faz 2–3'te kodu yazarken öğrenilecek.
- Faz 2'nin ilk işi (#24): repo kökünde uv workspace ve geliştirme araçları kuruldu (`pyproject.toml`, `uv.lock`). Kontroller: ruff (lint ve biçim), mypy --strict, pytest. Commit öncesi pre-commit kontrolleri: ruff, mypy, gitleaks, olay şemaları ve OpenAPI doğrulaması. Kontrollerin hatalı dosyayı gerçekten yakaladığı denendi. Kurulum adımları kök `README.md`'de.
- #25: GitHub Actions CI kuruldu (`.github/workflows/ci.yml`). Her PR'da ve `main`'e her girişte pre-commit kontrolleri, commit geçmişinde gitleaks taraması ve pytest çalışıyor; ilk denemede yeşil. Python sürümü `.python-version` ile 3.12'ye sabitlendi. Karar: `main` için branch koruması şimdilik yok, CI kırmızıyken PR birleştirilmez (CONTRIBUTING, Git). İnceleme sonrası: `main`'de çalışmalar iptal edilmiyor, gitleaks haftada bir bütün geçmişi tarıyor.
- #26: Dependabot kuruldu (`.github/dependabot.yml`). Her pazartesi 09:00'da Python paketleri, GitHub Actions eklentileri ve pre-commit kancaları için ekosistem başına tek PR açar; Yeni sürüm yayımlandıktan sonra 3 gün beklenir. Ayrıca repo ayarlarında Dependabot güvenlik uyarıları ve güvenlik güncellemeleri açıldı: kullanılan bir pakette açık çıkınca uyarı gelir ve açığı kapatan PR haftayı beklemeden açılır. CI'daki eklentiler commit SHA'sıyla sabitlendi, Dependabot bunları da günceller. Docker (#30) ve Node paketleri ilk dosyaları yazılınca eklenecek.
- Birleşen dallar artık GitHub'da kendiliğinden siliniyor (repo ayarı açıldı); birikmiş eski dallar temizlendi.
- #27: Docker hazırlığı yapıldı. Kökte `compose.yaml` açıldı (şimdilik boş), profiller ve komutlar `infra/README.md`'de. Profiller: temel parçalar (PostgreSQL, Redis, RabbitMQ) profilsiz, her zaman açılır; `auth` Keycloak, `obs` izleme araçları. Docker'ın bellek sınırı (`.wslconfig`) 4 GB'tan 6 GB'a çıkarıldı.
- #28: PostgreSQL 18 ve Redis 8'i Docker'da çalıştırdım. Her servisin kendi veritabanı ve kendi kullanıcısı var. Bir servisin kullanıcısı başka bir servisin veritabanına bağlanamıyor, bunu denedim. Parolalar `.env` dosyasında duruyor, örneği `.env.example`'da. Dependabot artık bu imajların yeni sürümlerini de takip ediyor.
- #17 ve #29: RabbitMQ'nun düzenine karar verdim ve RabbitMQ 4.4'ü Docker'a ekledim. Bütün olaylar tek bir exchange'e (`codit.events`) gidiyor, olay dinleyen her servisin tek bir kuyruğu var. Bir olay 5 kez işlenemezse o servisin ölü mektup kuyruğuna geçiyor. Düzen `infra/rabbitmq/definitions.json` dosyasında, nedenleri `contracts/events/README.md`'de yazılı. Bir deneme olayı gönderip doğru kuyruklara düştüğünü ve 5. başarısız denemede ölü mektup kuyruğuna geçtiğini gördüm. Şimdilik bütün servisler aynı RabbitMQ kullanıcısını kullanıyor, servis başına kullanıcıyı yayından önce açacağım.
- Altyapıyı bağımsız bir incelemeden geçirdim. İnceleme iki düzeltme önerdi. PostgreSQL'in sağlık kontrolü ilk açılışta betik bitmeden geçebiliyordu, onu düzelttim. Tekrar deneme kurallarını da kuyruklardan policy'ye taşıdım, artık kuyrukları silmeden değiştirilebiliyorlar.
- #8: Her olay için örnek olaylar yazdım (`contracts/events/examples/`) ve projenin ilk Python testini ekledim. Test, örneklerin şemaya uyduğunu, örneklerde şemada olmayan bir alan bulunmadığını ve bozuk olayların şemaya takıldığını kontrol ediyor. Şemayı ve bir örneği bilerek bozdum, test ikisini de yakaladı. Testler artık CI'da da çalışıyor. Bunun için `jsonschema` ve iki yardımcı paketi geliştirme bağımlılığı olarak ekledim.
- #21: Sözleşme kontrolünün iki parçası çalışıyor, issue'yu kapattım. OpenAPI lint aracını (Spectral ya da Redocly) şimdi eklemedim, çünkü Node.js istiyor. Arayüzü yazarken Node.js projeye girince ekleyeceğim, bu işi Faz 3'ün listesine (#47) taşıdım.
- #18: Admin işlemlerinin denetim kaydına karar verdim ve ADR 0008'e yazdım. Her servis kendi işlemlerinin kaydını kendi veritabanında, değişiklikle aynı transaction'da tutuyor. Kayıt tablosuna yalnızca satır eklenebiliyor, silme ve düzeltmeyi veritabanı reddediyor. Kararı bağımsız bir incelemeden geçirdim ve bulunan boşlukları kapattım. Kayıtların saklama süresini KVKK danışmanına soracağım (#19).
- Gece yapılan ikinci dış incelemeyi (9 Aralık) repoyla karşılaştırdık. Bulguların çoğu doğru çıktı.
  - Düzelttik: daha önce üye olmuş biri misafirken yazıp sonra giriş yaparsa sohbeti kayboluyordu. Artık `POST /me` profil zaten varken de bağlanmamış deneme oturumunu bağlıyor. Ortak bilgisayarda başkasının sohbeti hesaba geçmesin diye arayüz, giriş misafirin ikinci mesajıyla açılmadıysa önce kullanıcıya soruyor.
  - Bu senaryo ve "kayıttan sonra taslak gider" senaryosu Faz 5 issue'suna (#49) uçtan uca test olarak eklendi.
  - Düzelttik: başarısız yeniden üretme artık güncel cevap olmuyor. Güncel cevap en büyük başarılı sürüm (metni boş olmayan `completed` ya da `cancelled`; görsel/video `completed`). Başarılı cevabı olmayan sıranın kullanıcı mesajı, modele giden geçmişte sonraki kullanıcı mesajıyla birleştiriliyor; böylece kullanıcı ve model mesajları hep sırayla gidiyor. Kırpma da çift çift yapılıyor.
  - Kapattık: misafir mesajı ve yurt dışı aktarım soruları ile hoş geldin kredisi kararı #19'a eklendi; account şemasındaki "çerez" ifadesi sözleşmeyle uyumlu hale getirildi (misafir token'ı `X-Trial-Token` başlığıyla gider); #47'deki eski başlık üretimi maddesi düzeltildi.
  - Açık kalan: kayıttan sonra taslağın 402 alması, yönetim kararı bekliyor (#19).
- #20: ADR 0006'nın iskeletini yazdım (`docs/adr/0006-dolar-fiyat-tl-tahsilat.md`). Belge henüz karar vermiyor. Üç seçeneği (TL fiyat, dolar fiyat ile TL tahsilat, dolar tahsilat), şu anki varsayımı ve karardan sonra netleşecek teknik konuları topluyor. Kurun sahibi ve kaynağı, kurun saklanması, yuvarlama, iade ve ters ibraz bu konular arasında. Avukata, muhasebeciye ve e-ticaret sorumlusuna gidecek soruları da içine yazdım. Taslağı bağımsız bir incelemeden geçirdim. İnceleme sonrası iade ve ters ibrazı, kurun elle düzeltilmesini ve POS'un her ay değişen tutarı destekleyip desteklemediği sorusunu ekledim. ROADMAP'te Faz 6'daki "TL fiyat tablosu" ifadesini seçenekten bağımsız yazdım.
- #22: Faz 1'i kapatmadan önce `contracts/` klasörünü baştan sona gözden geçirdim. Dosyaların birbirini tutup tutmadığına baktım ve misafir mesajından hesap silmeye kadar sekiz senaryoyu adım adım yürüttüm. Bulduğum sorunları düzelttim:
  - chat'te kullanıcı mesajı ile ilk cevap aynı sıra numarasını taşıdığı için veritabanı kuralına takılıyordu. Kurala `role`'ü de ekledim.
  - Bekçi görev, çöken cevabın olayını dolduracak seçim bilgisine ulaşamıyordu. Seçimi artık `pending` cevap satırına da yazıyorum.
  - "Durdur" iki belgede farklı anlatılıyordu, ikisini aynı davranışa getirdim. Hata kodlarını tek bir tabloda topladım (`contracts/events/README.md`).
  - ARCHITECTURE'daki mesaj akışında tahmin ile rezervin sırası tersti. Anonim sohbetin bağlanması da birkaç yerde eski haliyle anlatılıyordu. İkisini de düzelttim.
  - Kararlar: Kredi sistemi Faz 5'te geldiği için o zamana kadar üye mesajının olayında rezerv alanı boş kalabiliyor, Faz 5'te yeniden zorunlu olacak. Hesap silinince chat sohbetleri hemen gizliyor, akan cevabı durduruyor ve 10 dakika sonra kalıcı olarak siliyor. Tek sohbet silmede ise saklama süresi bekleniyor.
- Servislerin Python paket adına karar verdim. Her servisin paketi kendi adını taşıyor: `chat_service`, `account_service`, `media_jobs_service`. Bütün servisleri tek uv workspace'te ve tek mypy çalıştırmasında kontrol ediyorum, hepsinin adı `app` olsaydı orada çakışırlardı. `CONTRIBUTING.md`'deki servis yapısını buna göre değiştirdim.
- `libs/platform`'un Python paket adını `codit_platform` olarak belirledim. `platform` adını kullanamadım, çünkü standart kütüphanedeki aynı adlı modülü gölgeliyor. Kararı `CONTRIBUTING.md`'ye yazdım.
- #30'un ilk parçası: chat servisinin kod iskeletini kurdum. `services/chat` ve `libs/platform` artık uv workspace'in üyeleri. `chat_service` paketinde CONTRIBUTING'deki katman klasörleri var. Şimdilik tek uç `GET /health`, kodu bütün servisler kullansın diye `codit_platform`'da duruyor. Testi önce yazdım, kırmızı gördüm, sonra ucu yazdım.
  - Servisler arası ve katmanlar arası import yasağını ruff ile kurdum (`TID251`). Göreli import'u da yasakladım (`TID252`), yoksa yasak `from ..adapters import x` ile atlanabiliyordu. Her katmana bilerek yasak bir import koydum, ruff hepsini yakaladı. Alt klasördeki `ruff.toml` üstteki yasak listesini devralmadığı için diğer servislerin yasağı her katman dosyasında tekrar yazılı.
  - Sağlık ucunu servislerin yaml dosyalarına yazmadım. Bu uç işletme içindir, kuralını `contracts/openapi/README.md`'ye ekledim.
  - Eklediğim paketler: `fastapi` ve `uvicorn` (servisin kendisi), geliştirme için `httpx2` (FastAPI'nin test istemcisi). Starlette 1.10 düz `httpx`'i eskimiş sayıyor, bu yüzden `httpx2`'yi seçtim. mypy'ye pydantic eklentisini, pytest'e `--import-mode=importlib`'i ekledim. CI ve kök README artık `uv sync --all-packages` kullanıyor.
- #30'un ikinci parçası: chat'in Dockerfile'ını yazdım. İmaj iki aşamada derleniyor ve son imaja yalnızca servisin sanal ortamı giriyor. Servis root olmayan bir kullanıcıyla çalışıyor, Docker sağlığı `/health`'ten kontrol ediyor. İmajı derleyip açtım, konteyner sağlıklı göründü ve içine test araçlarının girmediğini kontrol ettim.
  - CI artık her PR'da chat imajını derliyor ve konteyneri açıp `/health`'i deniyor.
  - Dependabot servislerin Dockerfile'larındaki imajları da takip ediyor. Proje 3.12'ye sabit olduğu için Python imajında yalnızca yama sürümünü alıyor.
- #31: `libs/platform`'a config ve log ekledim. Ayarları `pydantic-settings` ile okuyorum. Eksik ya da yanlış bir ayar servis açılırken hata veriyor. Log için Python'un kendi `logging` modülünü kullanıyorum ve her satırı tek bir JSON nesnesi olarak yazdırıyorum. uvicorn'un satırları da aynı biçime giriyor. Kararın nedeni: structlog yeni bir bağımlılık olurdu ve uvicorn'u ona bağlamak ek ayar isterdi.
- #32'nin ilk parçası: `libs/platform`'a veritabanı bağlantısını ekledim. Servisler PostgreSQL'e SQLAlchemy ve psycopg 3 sürücüsüyle bağlanıyor. psycopg'yi asyncpg yerine seçtim, çünkü aynı sürücü hem async hem normal çalışıyor ve Alembic tarafı basit kalıyor. Kısıtların adları ortak bir kurala göre veriliyor.
- #32'nin ikinci parçası: `libs/platform`'a Alembic yardımcısını (`run_migrations`) ekledim. chat'e `ChatSettings`, `tables.py` ve `migrations/` klasörünü açtım. Migration'lar ayrı bir komutla çalışıyor (`uv run alembic -c services/chat/pyproject.toml upgrade head`). Veritabanı testleri her test için ayrı, geçici bir veritabanı açıyor. CI'a da PostgreSQL ekledim. chat'in migration testi, `tables.py`'ye eklenip migration'ı yazılmayan tabloyu yakalıyor.
  - Log'a yalnızca kimlikler ve sayılar yazılıyor. `content`, `email`, `ip`, `token` gibi adları taşıyan alanlar yazılmadan önce gizleniyor. uvicorn'un erişim satırını kapattım, çünkü istemcinin IP adresini taşıyor. Kural `libs/platform/README.md`'de.
  - chat açılışta log'u kuruyor. Servisi açıp satırların JSON çıktığını ve `/health` isteğinin IP'li satırının yazılmadığını gördüm. `trace_id` alanını OpenTelemetry işi (#40) ekleyecek.
- #33: chat'in migration testine geri alma turunu ekledim. Test migration'ları boş veritabanına uyguluyor, hepsini geri alıyor, yeniden uyguluyor ve en sonda `alembic check` çalıştırıyor. Bozuk ya da eksik bir `downgrade()` bu turda yakalanıyor. Test CI'da gerçek PostgreSQL üzerinde koşuyor. chat'in henüz migration'ı yok, bu yüzden tur ilk tablo migration'ıyla birlikte gerçek bir şey denetlemeye başlayacak.
- #34: Sırların ve mesaj şifreleme anahtarlarının nasıl yönetileceğine karar verdim ve ADR 0009'u yazdım. Mesajları zarf şifrelemeyle şifreleyeceğim. Veri anahtarları `chat` veritabanında ana anahtarla şifrelenmiş duracak. Ana anahtar bugün `.env`'de duruyor, canlı ortamın sunucusu seçilince bir anahtar kasasına (KMS) taşınacak. `services/chat/SCHEMA.md`'ye `tbl_data_keys` tablosunu ekledim. Mesajları ileride kendi modelimi eğitmek için kullanmayı planlıyorum, bunun kurallarını da aynı ADR'ye yazdım. Yalnızca izni açık olan üyelerin mesajları, kişisel bilgileri temizlenerek alınacak.
- #35: LiteLLM'i `llm` profiliyle `compose.yaml`'a ekledim ve ADR 0010'u yazdım. İçinde şimdilik `fake-chat` adlı sahte bir model var. Bu model para harcamıyor ve anahtar istemiyor. Sahte modele hem normal hem akan istek gönderdim, ikisi de cevap verdi. Anahtarsız istek `401` aldı. LiteLLM veritabanı kullanmıyor. Tekrar deneme ve yedek model LiteLLM'de kapalı, bu kararları `model` servisi verecek. Harcama tavanı sağlayıcıların panelindeki aylık limit olacak. Mesaj içerikleri LiteLLM'in log'una yazılmıyor.
- #36'nın ilk parçası: Keycloak'ı `auth` profiliyle kendi PostgreSQL veritabanında kurdum. `codit` realm'i dosyadan yükleniyor. İçinde `user`, `admin` ve `moderator` rolleri, arayüzün `codit-web` istemcisi ve token'a `uid`, `wids`, `roles` ve `aud` alanlarını ekleyen ayarlar var. Kullanıcı kendi `uid` ve `wids` alanlarını değiştiremiyor, bunu deneyerek doğruladım. İki test kullanıcısını ayrı bir dosyaya koydum. Bu dosya yalnızca yerel geliştirmede kullanılıyor ve staging'e gitmeyecek. Parolayla token veren `codit-dev` istemcisi de yalnızca `.env`'deki bir ayarla açılıyor.
- #36'nın ikinci parçası: Test kullanıcısının token'ını alan `scripts/keycloak_token.py` betiğini yazdım. Betik yalnızca standart kütüphaneyi kullanıyor. `--claims` ile token'ın içindeki bilgileri gösteriyor.
- #38: Traefik'i ve chat'i `apps` profiliyle `compose.yaml`'a ekledim. Gateway'in adresi `127.0.0.1:8000`. Yönlendirme tablosu bir dosyada duruyor ve sözleşmelerdeki yollarla birebir eşleşiyor. Bunu bir test denetliyor. Test, `/internal/` uçlarının ve `/health`'in dışarıya açılmadığına da bakıyor. IP başına cömert bir hız sınırı koydum. Akan bir cevabın Traefik'ten biriktirilmeden ve 70 saniyelik bir beklemede bile kesilmeden geçtiğini denedim. Traefik'e Docker'ın yönetim bağlantısını vermedim. Testler için PyYAML'ı geliştirme bağımlılığı olarak ekledim.
- #39: İzleme için `grafana/otel-lgtm`'i `obs` profiliyle `compose.yaml`'a ekledim. Grafana `127.0.0.1:3001`'de açılıyor, çünkü 3000'i ileride arayüz kullanacak. Elle bir iz, bir log satırı ve bir ölçüm gönderdim, üçü de Grafana'da göründü. İzleme verisine mesaj içeriği ve kişisel veri girmeyeceğini `libs/platform/README.md`'ye kural olarak yazdım. Bu imaj yalnızca geliştirme için, staging'de parçaları ayrı kuracağım.

## Sıradaki adım
- Sprint 1 bitti (#2–#7, #9, #10, #55). Sprint 2'yi öne aldık: #11, #12 ve #13 bitti, yani ilk mesajın üç API'si (account, chat, model) hazır.
- Faz 2: #23–#26 kapandı. Kök yapılandırma ayrıca bağımsız incelemeden geçti (#60), ilk servise kalan notlar #30'da. Dependabot ilk PR'ını açtı (#59, gitleaks 8.30.1); CI'daki sürüm #61 ile eşitleniyor. Docker hazırlığını (#27), PostgreSQL ile Redis'i (#28) ve RabbitMQ'yu (#17, #29) bitirdim. chat iskeletinden (#30) önce Faz 1'in açık kalan işlerini bitiriyorum. Yol haritasında bunlar Docker işleriyle aynı sprintte duruyor. #8, #21 ve #18'i bitirdim. #20'yi (ADR 0006 iskeleti) de bitirdim. #22 ile Faz 1'i kapattım, milestone da kapandı. Dış cevap bekleyen #19'u Faz 4 milestone'una taşıdım, çünkü sorularının en erken son tarihi Faz 4'ten önce. Kendi fazlarına taşıdığım billing, usage ve media-jobs sözleşmelerinin (#14, #15, #16) başlıklarındaki "1.x" numarasını kaldırdım ve onları fazlarının ana issue'larına (#49, #50, #52) ekledim. Faz 8 ve Faz 9 milestone'larının açıklamaları yer değiştirmişti, onları da düzelttim. #30'u iki PR'da bitirdim (paket, katmanlar, `/health`, import kuralları, Dockerfile). #31 ile `libs/platform`'a config ve log'u ekledim. #32'yi iki PR'da bitirdim (veritabanı bağlantısı, Alembic ve chat'in migration klasörü). #33 ile migration testine geri alma turunu ekledim. #34 ile sırların ve şifreleme anahtarlarının yönetimine karar verdim (ADR 0009). #35 ile LiteLLM'i sahte modelle kurdum (ADR 0010). #36 ile Keycloak'ı kurdum ve token alma betiğini yazdım. #37'yi ADR 0004'teki karara bağlayarak kapattım. #38 ile Traefik'i, #39 ile izlemeyi (otel-lgtm) kurdum. Sırada #40 var (`libs/platform`'a OpenTelemetry ve `trace_id`). #40'ta Traefik'in ilk isteğe `traceparent` eklemesini ve servis log'larının Loki'ye nasıl ulaşacağını da karara bağlayacağım. Staging kurulurken otel-lgtm'in yerine Grafana, Loki, Tempo ve Prometheus ayrı ayrı kurulacak. Staging kurulurken realm'in ortamlar arasında aynı kalması için keycloak-config-cli gibi bir aracı değerlendireceğim, çünkü Keycloak realm varsa dosyadaki değişikliği görmüyor. Gerçek API anahtarları Ocak'ta gelince her sağlayıcıda aylık harcama limitini ve veri ayarlarını kontrol edeceğim (ADR 0010). #19'daki soru listelerini kişilere ben göndereceğim.
- Sprint 2 (14–20 Ara): #11–#13 (account, chat, model OpenAPI), #19 soru listelerinin gönderilmesi; Faz 2 başlangıcı #23–#26 (uv, kök yapılandırma, CI, Dependabot). Python araçlarının kurulumu Zühre'nin kendi terminalinde yapılır.
- Paralel: e-ticaret sorumlusuna POS sorusu (#19). API anahtarları için yönetime tek sayfalık açıklama Ocak ortasında birlikte hazırlanır.
- Sahipsiz konular 4–8 ilgili fazlara dağıtıldı: e-posta → Faz 9, dosya yükleme → Faz 8, denetim logu → #18, içerik denetimi → Faz 10, veri indirme → Faz 3 başı.

## Sahipsiz konular

Belgelerde geçen ya da ürünün çalışması için gereken, ama hangi servisin yapacağı yazılı olmayan işler (2026-12-08 taraması). Her biri sırası gelince karara bağlanacak; öneriler kesin değildir.

Olay listesinde karar verilecek (servisler arası akış):

1. Hesap silme. **Karar verildi (2026-12-08):** sahibi `account`, `user.deleted` olayı; her servis kendi kuralını uygular. `billing`'in saklama süresini muhasebeci ve KVKK danışmanı belirleyecek.
2. Görsel/video için kredi. **Karar verildi (2026-12-08):** `media-jobs` işten önce `billing`'den rezerv ister; `billing` plan iznini (`features`) ve krediyi kontrol eder; `media.*` olaylarıyla kesinleştirir ya da iptal eder.
3. Ücretsiz deneme mesajının maliyeti. **Karar verildi (2026-12-08):** olayda `workspace_id` ve `reservation_id` boş, `trial_session_id` dolu; `billing` atlar, `usage` kaydeder.

Sahibi hiç olmayan sorumluluklar:

4. E-posta bildirimleri (abonelik bitiyor, ödeme alınamadı, fatura, kampanya). Keycloak yalnızca kendi e-postalarını atar. Öneri: `account` (kullanıcıyı ve pazarlama onayını bilir).
5. Sohbete dosya yükleme (görsel, PDF). `media-jobs` yalnızca üretilen medyayla ilgilidir. Öneri: `chat`, dosya MinIO'da.
6. Admin denetim logu. **Karar verildi (2026-12-10, ADR 0008):** her servis kendi `tbl_audit_logs` tablosunda, değişiklikle aynı transaction'da tutar.
7. İçerik denetimi ve kullanıcı engelleme. "İçerik denetçisi" rolü var, işi yapacak veri yok. Öneri: şikâyetler `chat`'te, engelleme `account`'ta.
8. KVKK veri indirme talebi. Öneri: `account`, hesap silmeyle aynı mantıkla.

Sonraki fazlarda karar verilecek:

9. Beğeni/beğenmeme verisi (router v2 buna dayanır). ROADMAP'e göre butonlar Faz 3'te geliyor. Sahibi büyük ihtimalle `chat`, ucu ve tablosu Faz 3 başında yazılacak.
10. Maliyet alarmı. Faz 6; muhtemelen `usage` + Grafana.
11. Günlük döviz kuru (dolar fiyat, TL tahsilat). ADR 0006 taslağında öneri `billing`, karar Faz 6'dan önce.

## Açık sorular ve engeller
- mypy test dosyalarında çakışıyor. #32'de ilk kez oldu: platform'da ve chat'te iki `test_migrations.py` vardı. Platform'dakinin adını `test_run_migrations.py` yaptım. Kalıcı çözümü ikinci servisi açarken seçeceğim, çünkü servislerin `migrations/env.py` dosyaları da aynı sorunu yaşayacak. İki klasörde aynı adlı bir dosya olunca tek mypy çalıştırması "Duplicate module" hatası veriyor. pytest bu sorunu `--import-mode=importlib` ile çözüyor. mypy'de ise ya servis servis çalıştırmak ya da klasörleri paket yapmak gerekecek.
- Repo şimdilik kişisel GitHub hesabında; Codit organizasyonu açılınca oraya taşınacak. Dış inceleme için yeniden herkese açıldı; inceleme bitince özele alınacak ve git e-postası GitHub'ın noreply adresine çevrilecek.
- Kayıttan sonra taslak mesaj kredi olmadığı için 402 alıyor. Seçenekler: küçük, süreli, yalnızca ucuz modelde geçen bir hoş geldin kredisi (`trial` kaynağı; maliyet bizde, bot riski var) ya da kayıttan sonra plan seçme ekranı (Abacus'a yakın). Faz 5'ten önce yönetimle karar verilecek.
- Sanal POS sağlayıcısının adı, API bilgileri, tekrarlayan ödeme desteği (e-ticaret sitelerini yöneten kişiye sorulacak).
- e-Arşiv entegratörü ve KDV (muhasebe).
- KVKK metinleri ve yurt dışı aktarım (avukat/danışman).
- Aylık API bütçesi ve maliyet alarm eşiği (yönetim).
- Silinen ve anonim sohbetlerin saklama süreleri (öneri 30 / 7 gün; KVKK danışmanı).
- Mesajları model eğitiminde kullanmak için avukata soracaklarım (ADR 0009): Açık rıza yeterli mi ve rıza metni neyi söylemeli? Kullanıcı iznini geri alırsa daha önce eğitilmiş modeller için ne yapmam gerekiyor? Claude, GPT ve Gemini'nin cevaplarını eğitimde kullanabilir miyim, yoksa yalnızca kullanıcının kendi mesajlarını mı kullanmalıyım?
- Fiyatı dolar gösterip TL tahsil etmek yasal olarak uygun mu, e-Arşiv faturası nasıl kesilecek (muhasebeci/avukat).
- Çok üyeli (kurumsal) çalışma alanında alan sahibi üyelerin sohbet içeriğini görebilecek mi? Öneri: hayır; sahip yalnızca sayıları (mesaj, kredi) görür, kullanıcı isterse tek bir sohbeti paylaşır. Kurumsal sürümden önce KVKK danışmanıyla karar verilecek.
- 1 kredi neye eşit olacak (kredi birimi; yönetim). Olaya dolar maliyeti gelir, `billing` krediye çevirir; birim bu çevirme oranıdır. Diğer billing soruları `services/billing/SCHEMA.md` içinde.

## Bu hafta öğrendiklerim
- Tablo, sütun türleri, birincil anahtar (PK), yabancı anahtar (FK), NULL, CHECK, index.
- Bire-çok ilişkide FK "çok" tarafına konur (mesaj sohbetini gösterir).
- Hesaplanabilen veri saklanmaz. Soft delete. Şifreleme ≠ hash.
- Outbox ve processed_events tablolarının neden gerektiği.
- Kredi defteri: giriş (tahsis) ve düşüş (hareket) ayrı satırlar. Satır silinmez, süresi dolan kredi yeni bir eksi satırla düşer.
- Defter bakiyesi ile kullanılabilir bakiye farkı (kartta provizyon gibi); rezerv ve kesinleştirme.
- Tekrar gelen olay tutarla değil, mesajın kimliğiyle (UNIQUE) tanınır.
- Model fiyatı: giriş ve çıkış token'ı ayrı, 1 milyon token başına. Para float değil, küçük birimde tam sayı (mikro-cent).
- Fiyat geçmişi: yeni fiyat yeni satırdır; mesaja, gönderildiği andan önce başlayan en son fiyat uygulanır.
- Router kural tablosu ve yedek model; kuralda kullanılan model, yerine başkası seçilmeden pasifleştirilemez.
- `workspace_id` (sahibi) ile `created_by` (başlatan) farkı; seçilen model (`selected_model_id`) ile kullanılan model (`model_id`) farkı.
- Token ve kredi bilgileri cevabın (`assistant`) satırında durur; boş (NULL) ile 0 farklıdır.
- Başka servisin kimliğini saklamak, onun tablosuna erişmek değildir (FK değil, sadece numara).
- Şifreleme geri çözülür (mesajlar), hash çözülmez (parolalar).
- Outbox: olay, iş verisiyle aynı anda giden kutusuna yazılır, ayrı bir program kuyruğa verir; haber kaybolmaz. Processed events: alan servisin "işlendi" listesi, tekrar gelen olay yok sayılır.
- Para neden tam sayı: float ikilik sistemde bazı ondalıkları tam tutamaz (0,1 + 0,2 ≠ 0,3); JavaScript'te sayılar float olduğu için diller arası aktarımda da en küçük birimde tam sayı güvenlidir. Sütun adı birimi söyler (`price_usd_cents`).
- `code` (kod için, değişmez) ile `name` (ekran için, değişebilir) farkı. Aynı serviste FK, farklı servislerde sadece numara.
- Model kataloğu: `provider` (modeli yapan firma) ile `gateway` (bizim isteğin geçtiği yol: LiteLLM ya da fal.ai) farkı; yetenekler (`vision`, `tools`); router kuralında sadece `active` modeller kullanılır. Sağlayıcı key'leri LiteLLM'de, kullanıcı girişi Keycloak'ta.
- Eval sonuçları (puan, hız, maliyet) router kurallarının dayanağıdır.
- Senkron (HTTP) mu asenkron (olay) mu: gönderen, devam etmek için cevabı beklemek zorundaysa senkron; sadece haber veriyorsa asenkron.
- Plan bir menü, abonelik bir sipariştir. Fiyat satış anında kayda kopyalanır, böylece geçmiş bozulmaz.
- Keycloak "bu kişi gerçekten Ayşe mi?" sorusunu, `account` "Ayşe bizim üründe kim, hangi alanda, neye onay verdi?" sorusunu cevaplar. Diğer servisler `keycloak_sub`'ı değil, `account`'un verdiği `id`'yi kullanır.
- Çoka-çok ilişki (bir kişi birçok alanda, bir alanda birçok kişi) ara tabloyla kurulur. Aynı ikili iki kez yazılamasın diye iki sütun birlikte birincil anahtar olur (bileşik anahtar).
- Sohbetin hangi alanda olduğunu `workspace_id`, alan içinde kimin olduğunu `created_by` söyler.
- KVKK onayları geçmiş olarak tutulur: geri alma da yeni satırdır; onaylanan metnin sürümü saklanır ki metin değişince yeniden onay istenebilsin.
- Koşullu UNIQUE: benzersizlik yalnızca koşula uyan satırlara uygulanır (bir kullanıcının tek kişisel alanı olur, ekip alanı sınırsız).
- Hash: aynı girdi hep aynı sonucu verir, sonuçtan geri gidilemez. IP'yi saklamadan "bu ziyaretçi daha önce geldi mi?" sorusu cevaplanır.
- Mikroservis bağımsızlığı çalışma anıyla ilgilidir (ayrı konteyner, veritabanı, deploy); kodun tek repoda durması bunu bozmaz. uv workspace = servislerin ortak sürüm listesi (`uv.lock`), tek program demek değil.
- Veritabanındaki zorunlu alan, formdaki yıldızlı alan gibidir: boşsa satır yazılmaz. Model alanı yalnızca başarılı mesajda zorunludur, çünkü model seçilmeden de hata olabilir.
- Olayı gönderen servis sıkı olur, yalnızca tarif edilen alanları gönderir. Okuyan servis hoşgörülü olur, tanımadığı alanı atlar. Böylece yeni bir alan eklemek sistemi durdurmaz.
