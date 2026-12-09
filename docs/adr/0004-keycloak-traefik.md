# 0004 — Kimlik: Keycloak, gateway: Traefik

Durum: Kabul edildi · Tarih: 2026-12-04

## Bağlam
Kayıt, giriş, şifre sıfırlama, roller (kullanıcı, admin, içerik denetçisi) ve ileride kurumsal SSO gerekiyor. Tüm dış trafiğin tek kapıdan girmesi gerekiyor.

## Karar
- Kimlik: kendi sunucumuzda Keycloak. Servisler kimlik doğrulama yazmaz, sadece JWT doğrular.
- Gateway: Traefik. Yönlendirme, TLS, JWT doğrulama ve hız sınırı burada.

## Sonuçlar
- Artı: güvenlik açısından en riskli kod (kimlik) sıfırdan yazılmıyor; SSO'ya hazır; Traefik Docker ile kendiliğinden çalışır.
- Eksi: Keycloak'ın arayüzü ve ayarları öğrenme gerektirir; ayrı bir bileşen olarak işletilmesi gerekir.

## Güncelleme (2026-12-09)

JWT doğrulama gateway'de değil, her serviste yapılır. Gateway yönlendirme, TLS ve IP bazlı hız sınırını üstlenir.

- Traefik'in açık kaynak sürümünde hazır JWT doğrulama yoktur (ücretli sürümde vardır); açık kaynakta bir eklenti gerekir, bu da ek bağımlılık ve risk demektir.
- Servisler token'ı zaten okur (`uid`, `wids`, roller; bkz. `contracts/openapi/README.md`). İmzayı doğrulamak Keycloak'ın açık anahtarlarıyla (JWKS) yerel bir işlemdir, ağ çağrısı gerektirmez. Ortak kod `libs/platform`'dadır.
- Her servis kendi doğruladığı için gateway'deki bir hata ya da gateway'i atlayan bir istek servislere yetkisiz erişim sağlamaz.

Hız sınırı iki katmandır:

| Katman | Neye göre | Neyi önler |
| --- | --- | --- |
| Gateway (Traefik) | IP adresi | Bot ve aşırı istek dalgaları. Kimliğe bakmaz. |
| Servis (`libs/platform` + Redis) | Kullanıcı (`uid`) | Tek bir kullanıcının aşırı kullanımı. Sayaçlar Redis'te, servis kopyaları arasında ortaktır. Aşılınca `429` + `code: rate_limited`. |
