# bff

`apps/web` ve `apps/admin` için ortak sunucu kodu. Kullanıcının token'ı tarayıcıya verilmez, arayüzün kendi sunucusunda kalır. Bu düzenin adı BFF (backend for frontend), gerekçesi ADR 0012'de.

Giriş kodunu iki uygulamada ayrı ayrı yazmak istemedim, çünkü birinde düzelttiğim bir güvenlik hatası diğerinde kalabilirdi.

Bu paket uygulamaların ayarlarını bilmez. Her uygulama kendi değerlerini tek bir `lib/bff.ts` dosyasında verir:

```ts
export const config = createConfig({
  appUrl: "WEB_URL",
  sessionSecret: "WEB_SESSION_SECRET",
  clientSecret: "KEYCLOAK_WEB_CLIENT_SECRET",
});

const sessions = createSessions(config, {
  sessionCookie: "codit_session",
  loginCookie: "codit_login",
  sessionSeconds: 7 * 24 * 60 * 60,
});

const keycloak = createKeycloak(config, "codit-web");
```

Dosyanın devamında bunlardan giriş adreslerini ve API kapısını kuruyor. Next.js'in adres dosyaları (`route.ts`) onları yalnızca dışarı veriyor, örneğin `export { login as GET } from "@/lib/bff"`. `proxy.ts` içindeki `matcher` satırı ise her uygulamada yazılı kalmalı. Next.js o satırı derlerken okuyor ve başka bir dosyadan alınınca derleme hata veriyor.

`createKeycloak`'a `alwaysAskPassword: true` verilirse her girişte parola sorulur ve parolanın o giriş başladıktan sonra girildiğine bakılır. Yönetim paneli bunu kullanıyor.

`createApiRoute`'a `onlyUnder` verilirse kapı yalnızca o adresin altındaki uçlara gider. Panel bunu `/v1/admin/` olarak veriyor.

`prepareSession` token alındıktan sonra, oturum yazılmadan önce çalışır. Site burada `account`'ta profili açıyor. Hata verirse giriş yine geçerli sayılır.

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
| `src/auth-routes.ts` | Giriş, Keycloak'tan dönüş ve çıkış adreslerinin yaptığı iş |
| `src/api-route.ts` | Tarayıcının servislere ulaştığı kapı. İsteğe token'ı ekleyip iletir |
| `src/proxy.ts` | Her sayfadan önce çalışır, token'ı yeniler ve güvenlik başlığını ekler |
| `src/testing/fake-servers.ts` | Testlerin sahte Keycloak'ı ve gateway'i. Yalnızca testler kullanır |
