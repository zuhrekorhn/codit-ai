# api-client

Arayüzün servislerle konuşurken kullandığı istemci. Adresleri ve alan adlarını `contracts/openapi/` altındaki sözleşmelerden biliyor. Arayüzde yanlış bir adres ya da alan adı yazarsam TypeScript bunu kod çalışmadan önce gösteriyor.

```ts
import { createApiClient } from "@codit/api-client";

const api = createApiClient({ baseUrl: "http://127.0.0.1:8000" });
const { data, error } = await api.GET("/v1/me", {
  headers: { Authorization: `Bearer ${token}` },
});

if (error) {
  // error.code sözleşmedeki hata kodudur, ör. "profile_required"
} else {
  // data.user.display_name
}
```

Sunucunun döndüğü hata fırlatılmaz, `error` alanında gelir. Sunucuya hiç ulaşılamazsa `fetch` hata fırlatır, onu çağıran kodun yakalaması gerekir.

Servislerin kendi aralarında kullandığı `/internal/` uçları istemcide yok.

## Sözleşme değişince

`src/generated/` klasörünü elle değiştirme. Repo kökünde:

```
npm run lint:openapi   # sözleşmeyi denetler (Redocly)
npm run generate:api   # türleri yeniden üretir
```

Üretilen dosyalar sözleşmeyle aynı commit'e girer. Unutursam CI kırmızı olur.

Yeni bir servisin sözleşmesini eklemek için onu kökteki `redocly.yaml` dosyasına ve `src/index.ts` içindeki `PublicPaths` türüne yaz.

Tarayıcıda çalışan kod `@codit/api-client/browser` içindeki `browserClient()` ile istek gönderir. İstek uygulamanın kendi `/api/v1/` adresine gider, token'ı orada sunucu ekler. Token tarayıcıya hiç inmez.
