# ui

`apps/web` ve ileride `apps/admin` için ortak arayüz parçaları. Parçalar shadcn/ui'den geliyor. shadcn/ui bir paket gibi kurulmaz, parçanın kodunu buraya kopyalar. Bu yüzden kodu istediğim gibi değiştirebilirim.

Renkler, yazı tipi ve köşe yuvarlaklığı `src/styles/globals.css` dosyasında. Marka renkleri gelince yalnızca o dosya değişecek. Adları shadcn'in adlarıyla aynı, bu yüzden hazır bir shadcn temasının renklerini oraya yapıştırabilirim. Bileşenlerde `bg-red-500` gibi elle yazılan renkleri ESLint reddediyor.

Koyu tema şimdilik bilgisayarın ayarını izliyor. Elle seçen bir düğme henüz yok.

Yeni bir parça eklemek için bu klasörde:

```
npx shadcn@4.24.1 add dialog
```

Araç eksik paketleri de kuruyor, ama eklediği sürümlerin başına `^` koyuyor. Sürümü `package.json`'da tam yaz ve repo kökünde `npm install` çalıştır.

Kullanmak için:

```tsx
import { Button } from "@codit/ui/components/button";
```
