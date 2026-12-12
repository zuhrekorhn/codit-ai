# web

Kullanıcının gördüğü arayüz. Next.js, TypeScript ve Tailwind ile yazılıyor. Düğme gibi ortak parçalar `packages/ui` paketinden geliyor.

Şu an yalnızca ürünün adını gösteren bir açılış sayfası var. Keycloak girişi bağlanana kadar "Giriş yap" düğmesi kapalı.

## Çalıştırmak

Node.js 26 gerekir. Repo kökünde:

```
npm ci         # paketleri kurar
npm run dev    # http://localhost:3000 adresinde açar, dosya değişince sayfa kendiliğinden yenilenir
```

Adres olarak her zaman `localhost` kullan. Keycloak `127.0.0.1` adresinde çalışıyor ve tarayıcı çerezleri porta göre ayırmıyor. Arayüz de `127.0.0.1`'den açılsaydı ikisi aynı çerezleri paylaşırdı.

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
| `app/page.tsx` | Ana sayfa |
| `app/page.test.tsx` | Ana sayfanın testi |
| `next.config.ts` | Next.js ayarları |

`app/` altındaki her klasör bir adrestir. Örneğin `app/sohbet/page.tsx` dosyası `/sohbet` adresinde açılır.
