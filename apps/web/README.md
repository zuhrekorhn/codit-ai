# web

Kullanıcının gördüğü arayüz. Next.js, TypeScript ve Tailwind ile yazılıyor. Düğme gibi ortak parçalar `packages/ui` paketinden geliyor.

Şu an giriş ve çıkış çalışıyor. Profili açan `POST /v1/me` çağrısı ve token'ın yenilenmesi sıradaki parçada.

## Çalıştırmak

Node.js 26 gerekir. Ayarlar kökteki `.env` dosyasından okunur: `WEB_URL`, `WEB_SESSION_SECRET`, `KEYCLOAK_ISSUER` ve `KEYCLOAK_WEB_CLIENT_SECRET`. Örnekleri `.env.example`'da. Giriş için Keycloak da açık olmalı (`docker compose --profile auth up -d`).

Repo kökünde:

```
npm ci         # paketleri kurar
npm run dev    # http://localhost:3000 adresinde açar, dosya değişince sayfa kendiliğinden yenilenir
```

Adres olarak her zaman `localhost` kullan. Keycloak `127.0.0.1` adresinde çalışıyor ve tarayıcı çerezleri porta göre ayırmıyor. Arayüz de `127.0.0.1`'den açılsaydı ikisi aynı çerezleri paylaşırdı.

## Giriş nasıl çalışıyor

1. Kullanıcı "Giriş yap"a basar. `/auth/login` rastgele üç değer üretir, onları şifreli ve kısa ömürlü bir çereze yazar ve kullanıcıyı Keycloak'a yollar.
2. Kullanıcı Keycloak'ın sayfasında giriş yapar. Keycloak onu tek kullanımlık bir kodla `/auth/callback` adresine geri yollar.
3. `/auth/callback` dönen değerleri çerezdekilerle karşılaştırır. Tutuyorsa kodu token'a çevirir ve token'ları şifreli oturum çerezine yazar.
4. "Çıkış yap" `/auth/logout` adresine gider. Keycloak'taki oturum kapanır, çerez silinir.

Üç değerin işi şöyle: `state` dönüşün bu tarayıcıda başlayan girişe ait olduğunu, `nonce` kimlik token'ının bu giriş için üretildiğini, PKCE de kodu ancak girişi başlatanın kullanabileceğini gösterir. Kararların gerekçesi ADR 0012'de.

## Kontroller

CI'da çalışanların aynısı, repo kökünden:

```
npm run lint          # kod hataları (ESLint)
npm run format        # biçimi düzeltir (Prettier)
npm run typecheck     # türler
npm test              # testler (Vitest)
npm run build         # canlıya çıkacak hali derler
```

## Dosyalar

| Dosya | Görevi |
|---|---|
| `app/layout.tsx` | Bütün sayfaların dış çerçevesi |
| `app/page.tsx` | Ana sayfa. Oturuma bakar, görünümü `app/home.tsx`'e bırakır |
| `app/auth/login`, `callback`, `logout` | Giriş, Keycloak'tan dönüş ve çıkış adresleri |
| `app/auth/auth.test.ts` | Giriş ve çıkış kurallarının testleri |
| `lib/keycloak.ts` | Keycloak ile konuşan tek dosya |
| `lib/session.ts` | Şifreli oturum çerezi |
| `lib/config.ts` | Ortam değişkenleri |
| `lib/log.ts` | Hata kaydı. Yalnızca hatanın adını yazar |
| `next.config.ts` | Next.js ayarları |

`app/` altındaki her klasör bir adrestir. Örneğin `app/sohbet/page.tsx` dosyası `/sohbet` adresinde açılır. `route.ts` ise sayfa göstermez, isteğe cevap döner.
