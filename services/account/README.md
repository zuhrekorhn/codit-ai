# account servisi

Durum: henüz kod yok (Faz 2–3).

## Sorumluluk
Profil, çalışma alanları ve üyelikleri, KVKK onay kayıtları, ücretsiz deneme hakkı, anonim sohbetin kayıt sonrası hesaba bağlanması.

## Sahip olduğu veri
profiller, çalışma alanları, üyelikler, onaylar, deneme oturumları

E-posta, parola ve roller Keycloak'ta durur. Bu servis e-postanın kopyasını tutmaz; gerektiğinde token'dan ya da Keycloak'tan okur.

## Yayınladığı olaylar
user.registered, user.deleted (planlanan: consent.changed)

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.
