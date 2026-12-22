# markdown

Modelin markdown ile yazdığı cevabı gösteren bileşen. Sitenin sohbeti ve yasal metinleri kullanıyor. Panelde soru seti cevaplarını okurken de aynı görünüm gerektiği için `apps/web`'den buraya taşıdım.

Cevaba güvenilmez. İçindeki HTML çalışmaz, bağlantılar yalnızca web ve e-posta adresine gider, görseller kendiliğinden yüklenmez. Formül paketi büyük olduğu için yalnızca formül olan cevapta yüklenir.

```tsx
import { Markdown } from "@codit/markdown";

<Markdown text={answer} isStreaming={false} />;
```
