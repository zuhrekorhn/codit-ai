"use client";
// Günlere göre önbellekten okunan metnin payı.
import type { UsageDay } from "@codit/api-client";

import { cacheShareText, savingText } from "@/lib/cache-text";
import { dayText } from "@/lib/date-range";
import { tokenCountText } from "@/lib/token-count";

import { Card } from "./card";
import { DayColumns } from "./day-columns";

export function CacheChart({ days, today }: { days: UsageDay[]; today: string }) {
  return (
    <Card title="Günlere göre pay" note="Çubuğu olmayan günde önbellekten okunan metin yok.">
      <DayColumns
        days={days.map((day) => ({
          date: day.date,
          value: percentOf(day),
          lines: linesOf(day, today),
        }))}
        today={today}
        label="Önbellekten okunan metin grafiği"
        tickText={(percent) => `%${percent}`}
      />
    </Card>
  );
}

// Yüzde olarak çizilir, eksen tam sayılara bölünür.
function percentOf({ cached_input_tokens: cached, cacheable_input_tokens: input }: UsageDay) {
  return input === 0 ? null : (cached / input) * 100;
}

function linesOf(day: UsageDay, today: string) {
  const isToday = day.date === today ? ["Gün sürüyor"] : [];
  if (day.cacheable_input_tokens === 0) {
    return [dayText(day.date), "Sayılacak cevap yok", ...isToday];
  }
  return [
    dayText(day.date),
    `Önbellekten ${cacheShareText(day)}`,
    `${tokenCountText(day.cacheable_input_tokens)} token gönderildi`,
    `Net kazanç: ${savingText(day.cache_saving)}`,
    ...isToday,
  ];
}
