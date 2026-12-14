# bff

`apps/web` ve yazacağım `apps/admin` için ortak sunucu kodu. Kullanıcının token'ı tarayıcıya verilmez, arayüzün kendi sunucusunda kalır. Bu düzenin adı BFF (backend for frontend), gerekçesi ADR 0012'de.

Giriş kodunu iki uygulamada ayrı ayrı yazmak istemedim, çünkü birinde düzelttiğim bir güvenlik hatası diğerinde kalabilirdi. Kodu buraya parça parça taşıyorum. Keycloak ile konuşan kod ve giriş adresleri şimdilik `apps/web`'de.

Bu paket uygulamaların ayarlarını bilmez. Her uygulama kendi değerlerini tek bir `lib/bff.ts` dosyasında verir:

```ts
export const config = createConfig({
  appUrl: "WEB_URL",
  sessionSecret: "WEB_SESSION_SECRET",
  clientSecret: "KEYCLOAK_WEB_CLIENT_SECRET",
});

export const { getSession, getLoginAttempt } = createSessions(config, {
  sessionCookie: "codit_session",
  loginCookie: "codit_login",
  sessionSeconds: 7 * 24 * 60 * 60,
});
```

`createConfig` değerlerin kendisini değil, ortam değişkenlerinin adını alır. Değerler ilk istekte okunur, bu yüzden derleme sırasında gerekmezler.

Çerez adları ve `sessionSecret` her uygulamada farklı olmalı. Yerelde tarayıcı çerezleri porta göre ayırmıyor, aynı adı kullanan iki uygulama birbirinin oturumunu bozardı.

| Dosya | Görevi |
|---|---|
| `src/config.ts` | Ortam değişkenleri |
| `src/session.ts` | Şifreli oturum çerezi ve giriş denemesinin çerezi |
| `src/content-security-policy.ts` | Sayfanın neyi yükleyip çalıştırabileceğini söyleyen kurallar |
| `src/problem.ts` | Arayüzün sunucusunun kendi verdiği hatalar |
| `src/log.ts` | Hata kaydı. Yalnızca hatanın adını yazar |
