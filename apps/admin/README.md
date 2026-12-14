# admin

Yönetim paneli. Modelleri, fiyatları ve yönlendirme kurallarını buradan yöneteceğim. Next.js, TypeScript ve Tailwind ile yazılıyor. Düğme gibi ortak parçalar `packages/ui` paketinden, oturum ve Keycloak ile konuşan ortak sunucu kodu `packages/bff` paketinden geliyor.

Şu an admin giriş yapıyor ve katalogdaki modelleri görüyor. Modeli deneme, açma, kapama, düzenleme ve ekleme ekranlarını #237 ile yazıyorum.

## Çalıştırmak

Node.js 26 gerekir. Ayarlar kökteki `.env` dosyasından okunur: `ADMIN_URL`, `ADMIN_SESSION_SECRET`, `GATEWAY_URL`, `KEYCLOAK_ISSUER` ve `KEYCLOAK_PANEL_CLIENT_SECRET`. Örnekleri `.env.example`'da. Giriş için Keycloak, gateway ve `account` da açık olmalı.

Repo kökünde:

```
npm ci               # paketleri kurar
npm run dev:admin    # http://localhost:3002 adresinde açar
```

Site aynı anda `npm run dev` ile 3000'de açık kalabilir. Kontrol komutları iki uygulamayı da denetler, listesi [apps/web/README.md](../web/README.md) dosyasında.

## Kim neyi görüyor

Giriş sitedekiyle aynı adımlardan geçer, onları [apps/web/README.md](../web/README.md) anlatıyor. Girişten sonra panel token'daki bilgilere bakar:

| Durum | Ne görür |
|---|---|
| Giriş yapmamış | "Giriş yap" düğmesi |
| Admin değil | Yetkisi olmadığını söyleyen yazı ve çıkış düğmesi |
| Admin, ama profili açılamamış | "Tekrar dene" ve çıkış düğmeleri |
| Admin | Panelin içi |

Yeni yazılan her sayfa, veri okumadan önce `loadAdmin()` çağırmalı ve sonuç `ready` değilse `Entrance` ekranını göstermeli. Servislere ulaşan istemciyi yalnızca `loadAdmin()` veriyor ve onu yalnızca admin için veriyor. Kontrolü unutan bir sayfa bu yüzden veri de okuyamaz. Bu kontrolü ortak çerçeveye (`layout.tsx`) koymadım, çünkü Next.js sayfalar arasında gezerken çerçeveyi yeniden çalıştırmıyor. Asıl kontrolü yine servisler yapar, admin olmayan bir token'a `403` dönerler.

Siteye hiç girmemiş bir admin'in token'ında `uid` ve `wids` bulunmaz. Giriş sırasında `account`'ta profili açılır ve token yenilenir. Admin olmayan kullanıcı için profil açılmaz.

## Siteden farkı

Panel siteden ayrı bir uygulama ve kendi adresinde açılır. Gerekçesi ADR 0012'de.

- Keycloak'ta kendi istemcisi var, adı `codit-admin`. Admin rolü arayüzlerden yalnızca bu istemcinin token'ında bulunur.
- Çerezinin adı `codit_admin_session`. Yerelde iki uygulama da `localhost`'ta çalışıyor ve tarayıcı çerezleri porta göre ayırmıyor. Adlar aynı olsaydı biri diğerinin oturumunu ezerdi.
- Her girişte parola sorar, sitede oturumu açık olan admin de parolasını girer. Panel, parolanın o giriş başladıktan sonra girildiğine de bakar.
- `/api/v1/` kapısı yalnızca `/v1/admin/` altındaki uçlara gider, başka her adrese `404` döner. Panelin sohbetlere ya da hesap silmeye ihtiyacı yok.
- Panelden çıkınca sitedeki oturum da en geç 5 dakika içinde kapanır. Tersi de aynı.
- Oturum çerezi en fazla 12 saat yaşar, sitede bu süre 7 gün.

## Dosyalar

| Dosya | Görevi |
|---|---|
| `app/page.tsx` | İlk adres. Admin'i model listesine yollar, diğerlerine giriş ekranını gösterir |
| `app/modeller/page.tsx` | Model listesi |
| `components/panel.tsx` | Panelin içindeki sayfaların çerçevesi, üst menü ve çıkış |
| `components/model-list.tsx` | Listenin görünümü |
| `lib/models.ts` | Modelleri servisten okur |
| `lib/price-text.ts` | Fiyatı dolar olarak yazar, yuvarlamaz |
| `lib/model-text.ts` | Durum ve sağlayıcı adlarının ekrandaki karşılığı |
| `app/entrance.tsx` | İçeri giremeyen ziyaretçinin gördüğü ekran |
| `app/auth/` | Giriş, Keycloak'tan dönüş ve çıkış adresleri. İşi `packages/bff` yapar |
| `app/api/v1/` | Panelin ekranlarının admin uçlarına ulaştığı kapı. İşi `packages/bff` yapar |
| `lib/access.ts` | Token'a bakıp kullanıcının ne görebileceğini söyler |
| `lib/admin.ts` | Sayfaların çağırdığı yetki kontrolü, `loadAdmin()` |
| `lib/bff.ts` | Panelin giriş ayarları: ortam değişkenlerinin, çerezlerin ve Keycloak istemcisinin adı, oturum süresi |
| `proxy.ts` | Her sayfadan önce çalışır, token'ı yeniler ve güvenlik başlığını ekler |
| `test/fake-servers.ts` | Testlerin panelin ayarlarıyla açtığı sahte Keycloak ve gateway. Kendileri `packages/bff`'te |
