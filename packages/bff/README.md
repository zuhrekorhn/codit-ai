# bff

`apps/web` ve yazacağım `apps/admin` için ortak sunucu kodu. Kullanıcının token'ı tarayıcıya verilmez, arayüzün kendi sunucusunda kalır. Bu düzenin adı BFF (backend for frontend), gerekçesi ADR 0012'de.

Giriş kodunu iki uygulamada ayrı ayrı yazmak istemedim, çünkü birinde düzelttiğim bir güvenlik hatası diğerinde kalabilirdi. Kodu buraya parça parça taşıyorum. Giriş, dönüş ve çıkış adresleri şimdilik `apps/web`'de.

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

export const { gatewayClient, relay } = createGateway(config);

export const { startLogin, finishLogin, refreshLogin, endLogin } = createKeycloak(config, "codit-web");

export const openProfile = createOpenProfile({ gatewayClient, refreshLogin });
```

`createConfig` değerlerin kendisini değil, ortam değişkenlerinin adını alır. Değerler ilk istekte okunur, bu yüzden derleme sırasında gerekmezler.

Çerez adları ve `sessionSecret` her uygulamada farklı olmalı. Yerelde tarayıcı çerezleri porta göre ayırmıyor, aynı adı kullanan iki uygulama birbirinin oturumunu bozardı.

| Dosya | Görevi |
|---|---|
| `src/config.ts` | Ortam değişkenleri |
| `src/session.ts` | Şifreli oturum çerezi ve giriş denemesinin çerezi |
| `src/keycloak.ts` | Keycloak ile konuşan tek dosya: giriş, token yenileme ve çıkış |
| `src/gateway.ts` | Servislere giden istekler: zaman aşımı, tekrar deneme ve tarayıcının isteğini iletme |
| `src/profile.ts` | İlk girişte `account`'ta profili açar |
| `src/content-security-policy.ts` | Sayfanın neyi yükleyip çalıştırabileceğini söyleyen kurallar |
| `src/problem.ts` | Arayüzün sunucusunun kendi verdiği hatalar ve servislerden gelen hata |
| `src/log.ts` | Hata kaydı. Yalnızca hatanın adını yazar |
