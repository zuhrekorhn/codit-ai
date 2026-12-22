// Önbellek sayfasının üstündeki iki sayı: ucuza okunan metnin payı ve net kazanç.
import type { UsageTotals } from "@codit/api-client";

import { cacheShareText, savingText } from "@/lib/cache-text";
import { ENOUGH } from "@/lib/speed-text";
import { tokenCountText } from "@/lib/token-count";

import { Card } from "./card";

// previous null ise önceki dönem servisten okunamadı.
type Props = { totals: UsageTotals; previous: UsageTotals | null; previousText: string };

export function CacheSummary({ totals, previous, previousText }: Props) {
  const { cacheable_input_tokens: input, cached_input_tokens: cached, cache_saving } = totals;
  // Görseller ve hatalar da istek sayısındadır, cevap sayısı bundan fazla olamaz.
  const isFew = totals.request_count < ENOUGH;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card
        title="Önbellekten okunan metin"
        note="Modele gönderilen metnin indirimli okunan kısmı."
      >
        <p className="text-4xl font-semibold tracking-tight sm:text-5xl">
          {cacheShareText(totals)}
        </p>
        <div className="flex flex-col gap-1 text-muted-foreground">
          <p>
            {tokenCountText(input)} token&apos;ın {tokenCountText(cached)} kadarı.
          </p>
          <p>{comparison(previous, previousText)}</p>
          {isFew && <p>Bu tarihlerde az istek var, oran kolay değişir.</p>}
        </div>
      </Card>
      <Card
        title={cache_saving < 0 ? "Önbelleğin ek maliyeti" : "Net kazanç"}
        note="Önbellek hiç olmasaydı ödeyeceğimiz tutarla fark."
      >
        <p className="text-4xl font-semibold tracking-tight sm:text-5xl">
          {savingText(Math.abs(cache_saving))}
        </p>
        <div className="flex flex-col gap-1 text-muted-foreground">
          {cache_saving < 0 && (
            <p>
              Metni önbelleğe yazmak normal okumadan pahalıdır. Bu tarihlerde yazılan metnin çoğu
              yeniden okunmamış, bu yüzden kazanç yerine maliyet çıkmış.
            </p>
          )}
          {cache_saving >= 0 && <p>Önbelleğe yazmanın ek ücreti düşülmüştür.</p>}
          <p>
            Yönetici denemeleri, soru setleri, görseller ve yarıda kesilen cevaplar iki sayıya da
            girmez.
          </p>
        </div>
      </Card>
    </div>
  );
}

function comparison(previous: UsageTotals | null, previousText: string) {
  if (previous === null) return "Önceki dönem okunamadı.";
  if (previous.cacheable_input_tokens === 0) {
    return `Önceki dönemde (${previousText}) sayılacak cevap yok.`;
  }
  return `Önceki dönemde (${previousText}) ${cacheShareText(previous)}.`;
}
