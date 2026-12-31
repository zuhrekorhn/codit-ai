# Saklama süreleri ve hesap silme

Bu belge hangi verinin ne kadar saklandığını, hesap silinince ne olduğunu ve bir süre değişirse nereye dokunacağımı anlatır (#191).

## Durum: geçici

Bu süreler hukuki teyit almadı (karar 2026-12-14). KVKK danışmanının ve muhasebecinin cevabını (#19) beklemeden kodu yazabilmek için benzer ürünlerin yaptığını ve yönetmeliğin sınırlarını temel aldım. Cevap gelince yalnızca aşağıdaki tabloyu ve yanında yazan yeri değiştireceğim. Dışarıdan kullanıcı almadan önce tabloda "teyit bekliyor" yazan satır kalmayacak.

## Süreler

| Veri | Süre | Durum | Değişirse nereye dokunacağım |
| --- | --- | --- | --- |
| Kullanıcının sildiği sohbet, mesajları, özetleri, beğenileri, şikâyetleri ve görsellerin dosya kimlikleri | 30 gün sonra kalıcı silinir | Danışman teyidi bekliyor | `DELETED_KEPT_FOR`, `services/chat/chat_service/application/manage_conversations.py` |
| Hesabını silen kullanıcının sohbetleri, mesajları, özetleri, beğenileri, şikâyetleri ve görsellerin dosya kimlikleri | 10 dakika sonra kalıcı silinir | Danışman teyidi gerekmiyor, sınırdan çok kısa | `DELETED_ACCOUNT_KEPT_FOR`, `services/chat/chat_service/domain/deleted_account.py` |
| Hesabını silen kullanıcının Keycloak kaydı ve adı | 25 gün sonra kalıcı silinir | Danışman teyidi bekliyor | `IDENTITY_KEPT_FOR`, `services/account/account_service/domain/deletion.py`. Silme ekranındaki "25 gün" yazısı, `apps/web/app/hesap/sil/delete-account.tsx` |
| E-postasını doğrulamayan kişinin Keycloak'taki adı ve e-postası | Üye olduktan 7 gün sonra kalıcı silinir | Kesin, teknik karar | `UNVERIFIED_SIGNUP_KEPT_FOR`, `services/account/account_service/domain/deletion.py` |
| Üyeliğe kabul edilmeyen kişinin Keycloak'taki adı ve e-postası, `account`'taki kimliği (`tbl_rejected_signups`) | Son denemesinden 7 gün sonra kalıcı silinir | Kesin, teknik karar | `REJECTED_SIGNUP_KEPT_FOR`, `services/account/account_service/domain/deletion.py` |
| Keycloak'ın yönetici olay kaydı (yönetim ekranından, betikle ya da `account`'un yaptığı değişiklik, ayrıntısıyla. İçinde üyenin adı ve e-postası olabilir) | 20 gün | Kesin, teknik karar (31 Aralık 2026) | `adminEventsExpiration`, `infra/keycloak/realm/codit-realm.json`. Saniye olarak yazılır. Çalışan realm'e `keycloak_admin.py update-settings` ile geçer |
| Onay geçmişi ve silme kaydı | Hesap silindikten 3 yıl sonra silinir | Danışman teyidi bekliyor | `DELETED_ACCOUNTS_KEPT_FOR`, `libs/platform/codit_platform/deleted_accounts.py`. Silme ekranındaki "3 yıl" yazısı, üst satırdaki dosyada |
| Silinmiş hesapların listesi (`tbl_deleted_accounts`) | 3 yıl. `billing`'de kredi hareketleri durduğu sürece kalır | Danışman teyidi bekliyor | Üst satırdaki sabitle aynı |
| Kullanıcının sildiği sohbetin görselleri (mesaja bağlanamamış görsel de dahil) | Sohbet kalıcı silinince `conversation.purged` olayı gelir ve anahtarları o anda silinir, açılamazlar. Depodaki dosya ve kayıt en geç 10 dakika sonra gider. Kullanıcının silmesinden sayınca sohbetin süresi ve en geç 2 saat | Danışman teyidi bekliyor, sohbetin satırına bağlı | `FILE_CLEANUP_EVERY`, `services/media-jobs/media_jobs_service/application/file_cleanup.py`. Sohbetin süresi yukarıdaki `DELETED_KEPT_FOR` |
| Hesabını silen kullanıcının görselleri | `user.deleted` gelince anahtarları o anda silinir. Depodaki dosya ve kayıt en geç 10 dakika sonra gider. Kaydı hiç yazılmamış dosya da 1 saat içinde bulunup silinir. Toplam en geç 2 saat | Danışman teyidi gerekmiyor, sınırdan çok kısa | `FILE_CLEANUP_EVERY` ve `CLOSED_PREFIX_LISTED_FOR`, aynı dosya |
| Depoda kaydı olmayan dosya (kaydedilirken çöken iş) | Yarıda kalan işin dosyası iş kapanınca silinir. Hiçbir kayda bağlanmayan dosya 24 saatten eskiyse günlük kontrolde bulunur. Kontrol şimdilik yalnızca sayıyor, silmeyi `MEDIA_JOBS_DELETE_ORPHANS` ile dışarıdan kullanıcı almadan önce açacağım. Anahtarı hiç kaydedilmediği için açılamaz | Kesin, teknik karar | `ORPHAN_AFTER`, `services/media-jobs/media_jobs_service/application/orphan_check.py` |
| Silinmiş dosyanın kaydı | Silinme anında anahtarı yok edilir. Depodaki dosya silinince kayıt da silinir. Depoya ulaşılamazsa kayıt anahtarsız olarak ulaşılana kadar kalır | Kesin, teknik karar | `FILE_CLEANUP_EVERY`, `services/media-jobs/media_jobs_service/application/file_cleanup.py` |
| Kalıcı silinen sohbetlerin listesi (`tbl_deleted_conversations`, yalnızca sohbet ve çalışma alanı numarası) | 90 gün. Silmeden sonra biten işin dosyası bu listeden bulunur | Kesin, teknik karar | `LATE_DATA_EXPECTED_FOR`, `libs/platform/codit_platform/deleted_accounts.py` |
| Silinen dosyanın depoda kalan kalıntısı (diskten henüz temizlenmemiş bayt, depo yedeği) | Silinme anında açılamaz hale gelir. Yalnızca silinmeden önce alınmış veritabanı yedeği, WAL ve PITR arşivi durdukça açılabilir | Yedek süresi Faz 5'te | Faz 5, yedek ayarı |
| Görsel işinin kaydı (`tbl_media_jobs`: kim istedi, hangi model ve boyut, tutar. İstek metni yok) | Hesap silinince ve sohbet kalıcı silinince görselleriyle birlikte silinir | Danışman teyidi bekliyor, sohbetin satırına bağlı | `services/media-jobs/SCHEMA.md` |
| Görsel işinin iptal izi (`tbl_job_cancellations`, yalnızca mesaj numarası) | 1 gün | Kesin, teknik karar | `JOB_CANCELLATIONS_KEPT_FOR`, `services/media-jobs/media_jobs_service/adapters/cleanup.py` (kodu #353'te) |
| Yüklenip hiçbir mesajla gönderilmeyen görsel | 24 saat sonra anahtarı silinir ve açılamaz. Depodaki dosya ve kayıt en geç 10 dakika sonra gider | Kesin, teknik karar | `UNATTACHED_UPLOADS_KEPT_FOR`, `services/media-jobs/media_jobs_service/application/file_cleanup.py` |
| Kullanım kayıtları (sayılar ve sorunun türü, ör. kod ya da çeviri. Mesajın metni yok) | 2 yıl, hesap silinince hemen isimsizleşir | Danışman teyidi bekliyor | `USAGE_RECORDS_KEPT_FOR`, `services/usage/usage_service/adapters/cleanup.py` |
| Sağlayıcı anahtarlarının günlük harcaması (`tbl_usage_daily_keys`: gün, anahtarın kimliği ve tutar. Kullanıcı bilgisi yok) | Silinmez | Gerek yok, kişisel veri değil | `services/usage/SCHEMA.md` |
| Günlük kullanım özeti (`tbl_usage_daily`: gün, çalışma alanı, model ve sayılar) | Silinmez, hesap silinince hemen isimsizleşir | Danışman teyidi bekliyor | `services/usage/SCHEMA.md` |
| Kredi hareketleri, fatura ve ödeme kayıtları | Cevap gelene kadar silinmez | Muhasebeci ve danışman cevabı bekliyor | Faz 5 ve Faz 9, `billing` |
| Günlük harcama freninin kaydı (çalışma alanı ya da deneme oturumu, tutar) | 7 gün | Kesin, teknik karar | `SPENDINGS_KEPT_FOR`, `services/billing/billing_service/adapters/cleanup.py` |
| Hesabını silen kullanıcının kredi notları | Hemen silinir | Danışman teyidi gerekmiyor, sınırdan çok kısa | `services/billing/billing_service/adapters/deleted_accounts.py` |
| Hoş geldin kredisi kapalıyken gelen çalışma alanının numarası | Hesap açık kaldığı sürece. Hesap silinince hemen silinir | Danışman teyidi gerekmiyor, kredinin yanlışlıkla verilmesini önlüyor | `services/billing/billing_service/adapters/deleted_accounts.py` |
| Hesabını silen kullanıcının kredi rezervlerindeki mesaj numarası | 7 gün | Danışman teyidi gerekmiyor, sınırdan çok kısa | `DELETED_REFS_KEPT_FOR`, `services/billing/billing_service/adapters/cleanup.py` |
| Üye olmayan ziyaretçinin sohbeti ve mesajları | Sohbet açıldıktan 7 gün sonra kalıcı silinir. Hesaba bağlanan sohbet kalır | Danışman teyidi bekliyor | `GUEST_CONVERSATIONS_KEPT_FOR`, `services/chat/chat_service/adapters/cleanup.py` |
| Deneme oturumu (IP'nin ve cihaz kimliğinin hash'i) | 7 gün, hesaba bağlanmış olsa da silinir | Danışman teyidi bekliyor | `TRIAL_SESSIONS_KEPT_FOR`, `services/account/account_service/domain/trial.py` |
| Tekrar istek anahtarı | 24 saat | Kesin, teknik karar | `REQUEST_KEYS_KEPT_FOR`, `services/chat/chat_service/adapters/cleanup.py` |
| Cevabın harcama kaydı (Redis, mesaj metni ve kullanıcı bilgisi yok) | 24 saat | Kesin, teknik karar | `SPENDING_TTL_SECONDS`, `services/model/model_service/adapters/spendings.py` |
| Gönderilmiş olay | 7 gün | Kesin, teknik karar | `SENT_EVENTS_KEPT_FOR`, `libs/platform/codit_platform/cleanup.py` |
| Sistem promptunun sürümleri ve yayın geçmişi (kaydeden ve yayına alan yöneticinin kimliği) | Silinmez, admin denetim kaydıyla aynı kural (ADR 0008). Yalnızca yönetici kimliği var, kullanıcı verisi yok | Denetim kaydının süresiyle birlikte karar verilecek | `services/model/SCHEMA.md` |
| Fiyat değişikliklerinin kaydı (`tbl_model_price_changes`, kararı veren ve gören yöneticinin kimliği) | Silinmez, admin denetim kaydıyla aynı kural (ADR 0008). Kullanıcı verisi yok | Denetim kaydının süresiyle birlikte karar verilecek | `services/model/SCHEMA.md` |
| Soru setinin sonuçları (sorular, modellerin cevapları ve sınavı başlatan yöneticinin kimliği) | Silinmez, admin denetim kaydıyla aynı kural (ADR 0008). Kullanıcı verisi yok | Denetim kaydının süresiyle birlikte karar verilecek | `services/model/SCHEMA.md` |
| Panelden yapılan tek denemenin tutarı (`tbl_model_tries`, metin ve kimin denediği yok) | 62 gün | Kesin, teknik karar | `TRIES_KEPT_FOR`, `services/model/model_service/adapters/try_events.py` |
| Modellerin günlük düşünme toplamı (`tbl_thinking_daily`, mesaj ve kullanıcı bilgisi yok) | Silinmez. Bir model ve ayar için yılda en çok 365 satır oluşur | Kesin, teknik karar | `services/model/SCHEMA.md` |
| İşlenmiş olay kaydı | 90 gün | Kesin, teknik karar | `PROCESSED_EVENTS_KEPT_FOR`, `libs/platform/codit_platform/cleanup.py` |
| Denetim konularının ayarı (`tbl_moderation_topics`, `tbl_moderation_thresholds`; ayarı değiştiren yöneticinin kimliği) | Silinmez, admin denetim kaydıyla aynı kural (ADR 0008). Satırları veritabanı da sildirmiyor, kullanıcı verisi yok | Denetim kaydının süresiyle birlikte karar verilecek | `services/model/SCHEMA.md` |
| Engellenen istekler (`tbl_moderation_blocks`; kanal, konu, kademe, puan, eşik, sağlayıcı sürümü, zaman) | Kişi, çalışma alanı ve mesajın metni yazılmıyor, satır tek başına kimlik taşımıyor. Bu yüzden hesap silmeden etkilenmiyor | Süre avukatın cevabını bekliyor (#19), cevap gelene kadar silinmiyor | `services/model/SCHEMA.md` |

Yedekler ve servislerin admin denetim kaydı (ADR 0008) bu tabloda yok. Her birine kendi fazında karar vereceğim.

## Görseller

Görseller `media-jobs`'ta, her biri kendi anahtarıyla şifreli durur ([ADR 0016](adr/0016-dosya-deposu.md)). Anahtar dosyanın kaydında durduğu için dosya silinince anahtarı da gidiyor. Depoda bir kopya kalsa bile (diskten henüz temizlenmemiş bayt, deponun yedeği) açılamıyor.

Görsel sohbetiyle birlikte durur. Kullanıcı sohbeti silince chat sohbeti 30 gün geri getirilebilir tutuyor, görseller de bu sürede kalıyor. Sohbet kalıcı silinince görselleri de gidiyor. Süre payını görselde değil sohbetin süresinde bırakıyorum: görsel sohbetin süresine en fazla 2 saat ekliyor.

Yedek kuralı: `media-jobs`'un veritabanı, yani dosyaların anahtarları, ve depo birlikte yedeklenir ve birlikte geri yüklenir. Ana anahtar parola yöneticisinde ayrı durur. Ana anahtar kaybolursa hiçbir dosya açılamaz. Yedekten geri yüklenince, yedekten sonra yapılmış silmeler yeniden uygulanmalı. Bu bütün servisler için geçerli ve dışarıdan kullanıcı almadan önce Faz 5'te çözülecek.

Görsel cevabının dosya kimlikleri de beğeni gibi sohbetle birlikte silinir. Beğeninin ayrı bir süresi yok. Cevabın sohbeti ne zaman silinirse beğeni de onunla birlikte silinir. Kullanıcı seçimini geri alırsa beğeni hemen silinir. Şikâyetin de ayrı bir süresi yok, o da sohbetle birlikte silinir. Şikâyetin notu kullanıcının kendi cümlesi olduğu için şifreli duruyor. Aydınlatma metnine şikâyeti ekletmem gerekiyor (#367).

Süreler kodda adı olan birer sabittir, ortam ayarı değildir. Bir saklama süresinin geliştirme ortamında başka, canlıda başka olması için bir neden yok. Sabiti değiştirmek tek satırlık bir iştir ve değişiklik git geçmişinde görünür.

Silinen sohbetin 30 günü, silme anında satıra yazılır (`purge_after`). Süreyi değiştirirsem daha önce silinmiş sohbetler eski süreyle devam eder. Süre kısalırsa onları ayrıca güncellemem gerekir.

## Model sağlayıcısında kalan veri

Kullanıcının mesajı cevap üretilsin diye OpenAI'a gidiyor. OpenAI bu mesajları ve cevapları kötüye kullanım denetimi için en fazla 30 gün saklayabiliyor. Yasa gerektirirse ya da hizmetini korumak için ihtiyaç duyarsa bu süre uzayabiliyor. Kullanıcı sohbetini ya da hesabını silince bendeki veri siliniyor, OpenAI'daki denetim kaydı ise kendi süresi dolunca siliniyor.

OpenAI, hesap sahibi izin vermedikçe bu veriyi eğitimde kullanmıyor. Hesapta bu iznin açık olup olmadığını göremedim, çünkü panele erişimim yok. Mesajların denetim kaydına hiç yazılmaması için OpenAI'ın onayı gerekiyor. Avrupa'da saklama seçeneği var, Türkiye listede yok.

Web aramasında ([ADR 0017](adr/0017-web-aramasi.md)) cevaplar OpenAI'ın başka bir ucundan geçiyor. O uç varsayılan olarak cevabı ayrıca saklıyor, bu yüzden her istekte `store: false` gönderiyorum. Yukarıdaki denetim kaydı bundan etkilenmiyor. Aranan sorgu metnini kendi tarafımda hiçbir yere yazmıyorum. OpenAI sorguyu kendi arama ortaklarına iletebilir, bunu aydınlatma metninin nihai sürümüne yazmam gerekiyor. Cevabın kaynakları (adres ve başlık) mesajın parçasıdır, mesajla birlikte şifreli durur ve onunla silinir.

Kaynaklar (17 Aralık 2026'da baktım): [OpenAI'ın veri belgesi](https://developers.openai.com/api/docs/guides/your-data), [veri bölgeleri](https://developers.openai.com/api/docs/guides/data-residency).

## Neden bu süreler

- **Benzer ürünler.** ChatGPT ve Claude, silinen sohbeti 30 gün içinde kalıcı siliyor. İkisinde de hesap silme geri alınamıyor. ChatGPT'de silinen hesabın e-postasıyla ancak 30 gün sonra yeniden üye olunabiliyor. Perplexity de hesabı 30 gün içinde siliyor, ama bu sürede yeniden giriş yapan kullanıcı silmeyi durdurabiliyor.
- **Yönetmelik.** Kişisel Verilerin Silinmesi Yönetmeliği, kullanıcının silme talebinin en geç 30 gün içinde sonuçlandırılmasını istiyor. Silme işlemlerinin kaydı da en az 3 yıl saklanıyor.
- **25 gün.** Keycloak kaydını 30. günde silmeye kalkarsam tek bir hata yasal süreyi aşmama yeter. 5 günü yeniden deneme payı olarak bıraktım.
- **Yönetici olay kaydı 20 gün.** Bir üye hesabını silince `account` girişini kapatıyor ve bu değişiklik e-postasıyla birlikte kayda geçiyor. Süre 25 günden kısa olduğu için bu satır hesaptan önce gidiyor. Keycloak bir hesabı silerken de kullanıcı adını, yani e-postayı kayda yazıyor. Bu yüzden `account` silmeden hemen önce kullanıcı adını ve e-postayı kişiyi göstermeyen bir değerle değiştiriyor. Hesabı Keycloak'ın yönetim ekranından elle silersem e-posta 20 gün daha kayıtta kalır.
- **Geri alma yok.** Perplexity'nin yaptığı gibi bir bekleme koymadım. Hesap silme zaten parolayı yeniden soruyor ve ne silineceğini söylüyor. Bekleme koysaydım sohbetleri 10 dakikada silemezdim.

Kaynaklar (14 Aralık 2026'da baktım): [ChatGPT hesap silme](https://help.openai.com/en/articles/6378407-how-to-delete-your-account), [Claude saklama süreleri](https://privacy.claude.com/en/articles/10023548-how-long-do-you-store-my-data), [Claude hesap silme](https://support.claude.com/en/articles/9028421-delete-your-claude-account), [Perplexity hesap silme](https://www.perplexity.ai/help-center/en/articles/10354879-account-deletion.md), [KVKK yönetmeliği](https://www.kvkk.gov.tr/Icerik/5441/KISISEL-VERILERIN-SILINMESI-YOK-EDILMESI-VEYA-ANONIM-HALE-GETIRILMESI-HAKKINDA-YONETMELIK).

## Hesap silinince ne olur

Örnek: Ayşe 1 Mart'ta hesabını siler.

| Ne zaman | Ne olur |
| --- | --- |
| Hemen | Ayşe'nin oturumları kapanır, yeniden giriş yapamaz. `user.deleted` olayı yayınlanır. |
| Birkaç saniye sonra | Sohbetleri ekrandan kalkar. Kullanım kayıtları isimsizleşir, sayılar kalır. |
| 10 dakika sonra | Sohbetleri kalıcı silinmeye hazır olur. Saatte bir çalışan temizlik görevi ilk turunda siler. |
| En geç 2 saat sonra | Görselleri `media-jobs`'tan ve depodan silinir. Silme sırasında biten bir işin görseli de bir sonraki turda gider. |
| 26 Mart | Keycloak'taki kaydı silinir. E-postasını Keycloak dışında tutan servis olmadığı için o da gitmiş olur (yedekler hariç). Aynı e-postayla yeni hesap açılabilir. `account`'taki adı silinir. |
| 3 yıl sonra | `account`'ta kalan satır ve onay geçmişi silinir. |

26 Mart ile 3 yıl arasında `account`'ta yalnızca kullanıcının ve çalışma alanının numarası, hesabın açılış ve silinme zamanı ve onay geçmişi kalır. Bunlar silmenin yapıldığını gösteren kayıttır. Numaranın kime ait olduğu artık bulunamaz. Bunun karşılığında, 25 günden sonra "bu onayı şu kişi vermişti" de diyemem. Danışmana bunun yeterli olup olmadığını soracağım.

### Panelden indirilen rapor

Panelin Analitik sayfasından inen kullanıcı raporunda üyelerin adı var. Dosya yöneticinin bilgisayarında durduğu için hesap silinince ben onu silemem. Sayfa bunu indirme düğmesinin yanında söylüyor. Raporu kimin, ne zaman ve hangi tarih aralığıyla indirdiği `account`'un işlem geçmişine yazılıyor (#1080). Kayıt yazılamazsa dosya inmiyor. Kayıtta üyelerin adı yok.

### Doğrulayıp siteye hiç girmeyen kişi

E-postasını doğrulayıp siteye hiç girmeyen kişinin adı ve e-postası Keycloak'ta kalıyor. Bu kişinin `account`'ta satırı olmadığı için hesabını silme düğmesi de yok, ama istediği an giriş yapıp silebilir. Sayıları çoğalırsa bunlar için de bir süre koyacağım.

### Aynı e-postayla yeniden üye olmak

Bunu yerel Keycloak'ta denedim (14 Aralık 2026).

| Ne zaman | Ayşe ne görür |
| --- | --- |
| İlk 25 gün, eski parolasıyla giriş yaparsa | Hesabın kapalı olduğunu ve aynı e-postayla, sildiği günden 25 gün sonra yeniden üye olabileceğini okur. Beklemek istemezse başka bir e-posta kullanabilir. |
| İlk 25 gün, aynı e-postayla üye olmaya çalışırsa | Bu e-postayla açılmış bir hesap olduğunu ve hesabını sildiyse 25 gün beklemesi gerektiğini okur. |
| 25 günden sonra | Aynı e-postayla üye olur. Yeni ve boş bir hesabı olur, eski hesabıyla bağı yoktur. |

İlk iki metin giriş sayfasının temasında duruyor (`infra/keycloak/themes/codit`). Süre değişince onlar da değişmeli, `tests/infra/test_keycloak_theme.py` bunu denetliyor.

### Denemenin sonucu

14 Aralık 2026'da yerelde geçici bir kullanıcıyla üye oldum, onay verdim, iki sohbet açtım, bir cevabı beğendim ve sohbetlerden birini sildim (#205). Sonra hesabı sildim. Kullanıcının kimliklerini, e-postasını, adını ve mesajlarının numaralarını beş veritabanının bütün tablolarında aradım.

| Veritabanı | Silmeden ve temizlik görevinden sonra ne kaldı | Ne zaman gidecek |
| --- | --- | --- |
| `chat` | Sohbet, mesaj, beğeni, görsel dosya kimliği ve istek anahtarı kalmadı. Silinmiş hesaplar listesinde bir satır ve gönderilmiş iki olay kaldı. | Olaylar 7 gün, liste satırı 3 yıl sonra |
| `usage` | İki kullanım kaydı kaldı. İçlerinde kullanıcı ve çalışma alanı yok, mesaj numarası var. Silinmiş hesaplar listesinde bir satır kaldı. | Kayıtlar 2 yıl, liste satırı 3 yıl sonra |
| `account` | Profil, çalışma alanı, üyelik, dört onay kararı ve gönderilmiş iki olay kaldı. | Olaylar 7 gün, ad 25 gün, kalanlar 3 yıl sonra |
| Keycloak | Kapatılmış kullanıcı kaydı, parolanın hash'i ve e-posta kaldı. Oturumlar silindi. | 25 gün sonra |
| `model` | Hiçbir şey yok. Bu servis kullanıcıyı tanımıyor. | |

Sonuç yukarıdaki tablolarla uyuşuyor. Önceden sildiğim sohbet de 30 günü beklemeden gitti. Silinen hesapla giriş yapamadım. E-posta, ad ve mesaj metni log'larda da yoktu.

Veritabanlarının dışında bu belgede yazmayan iki yer buldum:

- **Dinleyeni olmayan kuyruklar.** Dinlenmeyen kuyruktaki olayda kullanıcının ve mesajın numarası birlikte duruyor. Kuyruk boşalana kadar, isimsiz kullanım kaydının kime ait olduğu oradan bulunabilir. `billing.events` kuyruğunu `billing-worker` artık dinliyor, birikmiş olaylar 19 Aralık'ta işlendi (#473). `media-jobs` 21 Aralık'tan beri `user.deleted`'i ve `conversation.purged`'ü dinliyor (#356). Kuyruğunda bekleyen eski olay yoktu. chat'in o güne kadar sildiği 15 hesabın media-jobs'ta ne dosyası ne iş kaydı vardı, bunu kontrol ettim. Bir silme olayı kaybolursa chat-worker günde bir media-jobs'un görselli sohbet listesine bakıyor. Yeniden yayını `CHAT_REPUBLISH_PURGED` ile dışarıdan kullanıcı almadan önce açacağım. Ölü mektup kuyruklarına düşen olay da elle alınana kadar orada kalır. Görsel olaylarını `billing`, `usage` ve `chat` 21 Aralık'tan beri işliyor, ölü mektup kuyruklarında bekleyenleri o gün taşıdım (#355).
- **İzler (Tempo).** İsteğin adresinde çalışma alanının, sohbetin ve Keycloak kaydının numarası geçiyor. Yerelde izler konteynerle birlikte siliniyor. Staging'i kurarken izlere ve log'lara bir saklama süresi koyacağım (#49).

İzleri dışarıdan kullanıcı almadan önce çözeceğim.

Hesap silinince kredi hareketleri `billing`'de kalır. Üzerlerinde çalışma alanının numarası, tutar ve zaman durur, 7 günden sonra mesaj numarası durmaz. Tutarı ve zamanı kullanım kaydıyla karşılaştıran biri çoğu satırı yine eşleyebilir. Bu yüzden bu kayıtlara isimsiz demiyorum, danışmana böyle soracağım.

## Silmeden sonra gelen veri

Ayşe hesabını sildiğinde elindeki token birkaç dakika daha geçerlidir. Akan bir cevabın olayı da `user.deleted`'den sonra gelebilir. Olayı bir kez işleyip geçsem bu veri silinmeden kalırdı.

Bunu bir listeyle çözdüm. `user.deleted` olayını dinleyen her servis, silinen çalışma alanını kendi `tbl_deleted_accounts` tablosuna yazar.

| Sütun | Tür | Açıklama |
| --- | --- | --- |
| `workspace_id` | uuid | Birincil anahtar. Silinen hesabın çalışma alanı. |
| `user_id` | uuid | Silinen kullanıcı. |
| `deleted_at` | timestamptz | Olayın bu serviste işlendiği zaman. |

Temizlik görevi her turunda bu listedeki alanlara ait yeni veri var mı diye bakar ve aynı silme kuralını yeniden uygular. `chat` sohbetleri siler, `usage` kayıtları isimsiz yapar. Kural iki kez çalışınca sonuç değişmez.

Görev yalnızca son 90 günde silinen hesaplara bakar (`LATE_DATA_EXPECTED_FOR`, aynı dosyada). Ölü mektup kuyruğundan elle geri koyacağım bir olay en fazla 90 günlük olabilir, daha geç veri gelmez. Satır 3 yıl kalır, çünkü servisin silmeyi yaptığının kaydı da budur.

Yalnızca bir süre sonra ikinci kez çalışan bir görev de düşündüm. O görevin de hangi alanların silindiğini bir yerde tutması gerekirdi ve süreyi yanlış seçersem geç gelen veri yine kalırdı.

## Veri indirme

Kullanıcının verisini ekrandan indirmesini yayından sonraya bıraktım (27 Aralık, #330). O zamana kadar kullanıcı verisini e-postayla isteyecek. Bu isteği karşılayacak komutu ve adımları dışarıdan kullanıcı almadan önce yazacağım (#990). Gönderdiğim dosyayı ne zaman sileceğim de o işte belli olacak.

## Danışmana sorulacaklar

- Kullanıcının verisini ekrandan indirmek yerine e-postayla istemesi yeterli mi? Kaç gün içinde cevap vermeliyim?
- Tabloda "teyit bekliyor" yazan süreler uygun mu?
- Onay geçmişini kimliği belli olmadan 3 yıl saklamak yeterli mi, yoksa kime ait olduğunu da saklamam mı gerekiyor?
- Kullanım kaydında sorunun türünü de tutuyorum (kod, çeviri, bilgi sorusu gibi sekiz seçenek). Bu tür mesajın içeriğinden çıkıyor ve sohbet silinince de 2 yıl kalıyor. Bunu aydınlatma metninde ayrıca yazmam gerekir mi?
- Kullanım kayıtlarında kimliği sabit bir numarayla değiştirmem anonim hale getirme sayılır mı?
- Kullanıcının tek bir sohbeti silmesi de 30 günlük süreye giriyor mu? Giriyorsa `DELETED_KEPT_FOR`'u pay bırakarak (ör. 28 gün) kısaltacağım, sohbetin görselleri de onunla birlikte gider.
- OpenAI mesajları denetim için en fazla 30 gün saklayabiliyor. Bunu aydınlatma metninde nasıl yazmalıyım? Kullanıcı hesabını silince bu kayıt için ayrıca bir şey yapmam gerekiyor mu?
- Model internette ararken OpenAI arama sorgusunu kendi arama ortaklarına iletebiliyor. Sorguyu model yazıyor ve içinde kullanıcının sorusundan parçalar olabiliyor. Bunu aydınlatma metnine nasıl yazmalıyım, ayrı bir onay gerekiyor mu?
- Kullanıcı artık mesajına fotoğraf ekleyebiliyor. Fotoğraf da mesaj gibi yurt dışındaki modelin sağlayıcısına gidiyor ve bizde şifreli duruyor. Çekildiği yer gibi gizli bilgileri yüklenirken siliyorum. Taslak aydınlatma metni yalnızca mesajları ve sohbet geçmişini anlatıyor, fotoğraftan söz etmiyor. Metne ne eklemeliyim? Fotoğrafta başka birinin yüzü, bir kimlik kartı ya da sağlık raporu olabilir. Bunun için kullanıcıyı ayrıca uyarmam ya da ayrı bir onay almam gerekiyor mu?
- Hesabını silen kullanıcının mesajlarını eğitim için saklayabilir miyim? Saklayabilirsem sözleşmede ve rıza metninde ne yazmalı? Mesajın içinde ad, telefon ya da sağlık bilgisi olabilir, bu yüzden yalnızca hesabın adını silmek metni anonim yapmıyor. (avukat)
- Kişisel bilgileri temizlenmiş ve gerçekten anonim hale gelmiş mesajlar, kullanıcı hesabını sildikten sonra eğitim veri setinde kalabilir mi? Bir metnin anonim sayılması için ne yapmam gerekiyor? (avukat)
- Faturalar kaç yıl saklanacak ve hesap silinince üzerindeki hangi bilgiler kalacak? (muhasebeci)
