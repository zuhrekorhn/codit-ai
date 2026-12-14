# admin

Yönetim paneli. Modelleri, fiyatları ve yönlendirme kurallarını buradan yöneteceğim. Next.js, TypeScript ve Tailwind ile yazılıyor. Düğme gibi ortak parçalar `packages/ui` paketinden, oturum ve Keycloak ile konuşan ortak sunucu kodu `packages/bff` paketinden geliyor.

Şu an yalnızca boş bir ilk sayfası var. Admin girişi bir sonraki parçada gelecek (#236).

## Çalıştırmak

Node.js 26 gerekir. Ayarlar kökteki `.env` dosyasından okunur: `ADMIN_URL`, `ADMIN_SESSION_SECRET`, `KEYCLOAK_ISSUER` ve `KEYCLOAK_PANEL_CLIENT_SECRET`. Örnekleri `.env.example`'da.

Repo kökünde:

```
npm ci               # paketleri kurar
npm run dev:admin    # http://localhost:3002 adresinde açar
```

Site aynı anda `npm run dev` ile 3000'de açık kalabilir. Kontrol komutları iki uygulamayı da denetler, listesi [apps/web/README.md](../web/README.md) dosyasında.

## Siteden farkı

Panel siteden ayrı bir uygulama ve kendi adresinde açılır. Gerekçesi ADR 0012'de.

- Keycloak'ta kendi istemcisi var, adı `codit-admin`. Admin rolü arayüzlerden yalnızca bu istemcinin token'ında bulunur.
- Çerezinin adı `codit_admin_session`. Yerelde iki uygulama da `localhost`'ta çalışıyor ve tarayıcı çerezleri porta göre ayırmıyor. Adlar aynı olsaydı biri diğerinin oturumunu ezerdi.
- Oturum çerezi en fazla 12 saat yaşar, sitede bu süre 7 gün.

## Dosyalar

| Dosya | Görevi |
|---|---|
| `app/` | Sayfalar |
| `lib/bff.ts` | Panelin giriş ayarları: ortam değişkenlerinin, çerezlerin ve Keycloak istemcisinin adı, oturum süresi |
| `proxy.ts` | Her sayfadan önce çalışır, token'ı yeniler ve güvenlik başlığını ekler |
| `test/fake-servers.ts` | Testlerin panelin ayarlarıyla açtığı sahte Keycloak ve gateway. Kendileri `packages/bff`'te |
