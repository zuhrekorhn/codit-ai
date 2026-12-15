# 0004 — Kimlik: Keycloak, gateway: Traefik

Durum: Kabul edildi · Tarih: 2026-12-04

## Bağlam
Kayıt, giriş, şifre sıfırlama ve roller (kullanıcı, admin, içerik denetçisi) gerekiyor. İleride kurumsal SSO da gerekecek. Dışarıdan gelen bütün trafiğin de tek kapıdan girmesini istiyorum.

## Karar
- **Kimlik:** Keycloak'ı kendi sunucumuzda çalıştırıyorum. Servislerde kimlik doğrulama yazmıyorum, servisler yalnızca JWT'yi doğruluyor.
- **Gateway:** Traefik'i seçtim. Yönlendirme, TLS, JWT doğrulama ve hız sınırı burada olacak.

## Sonuçlar
- Artı: Güvenlik açısından en riskli kodu, yani kimliği sıfırdan yazmıyorum. Keycloak SSO'ya hazır, Traefik de Docker ile kendiliğinden çalışıyor.
- Eksi: Keycloak'ın arayüzünü ve ayarlarını öğrenmem gerekiyor. Ayrı bir bileşen olarak işletmem de gerekiyor.

## Güncelleme (2026-12-09)

JWT doğrulamayı gateway'den servislere taşıdım. Gateway yönlendirmeyi, TLS'i ve IP'ye göre hız sınırını üstleniyor.

- Traefik'in açık kaynak sürümünde hazır JWT doğrulama yok, yalnızca ücretli sürümünde var. Açık kaynakta bir eklenti kullanmam gerekirdi, bu da ek bağımlılık ve risk demekti.
- Servisler token'daki `uid`, `wids` ve rolleri zaten okuyor (`contracts/openapi/README.md`). İmzayı Keycloak'ın açık anahtarlarıyla (JWKS) kendi içlerinde doğruluyorlar, her istek için ağ çağrısı gerekmiyor. Ortak kod `libs/platform`'da.
- Her servis token'ı kendisi doğruladığı için gateway'deki bir hata ya da gateway'i atlayan bir istek yetkisiz erişim sağlamaz.

Hız sınırı iki katmandır:

| Katman | Neye göre | Neyi önler |
| --- | --- | --- |
| Gateway (Traefik) | IP adresi | Bot ve aşırı istek dalgaları. Kimliğe bakmaz. |
| Servis (`libs/platform` + Redis) | Kullanıcı (`uid`) | Tek bir kullanıcının aşırı kullanımı. Sayaçlar Redis'te, servis kopyaları arasında ortaktır. Aşılınca `429` + `code: rate_limited`. |
