"use client";
// Günlük harcamanın çubuk grafiği. Aynı sayılar tablo olarak da görülebilir.
import { useState } from "react";

import type { UsageDay } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { dayText } from "@/lib/date-range";
import { usdText } from "@/lib/price-text";
import { tokenCountText } from "@/lib/token-count";
import { shareText, spentText } from "@/lib/usage-text";

import { Card } from "./card";
import { DayColumns } from "./day-columns";

type Props = { days: UsageDay[]; today: string };

export function DailyChart({ days, today }: Props) {
  const [asTable, setAsTable] = useState(false);
  const highest = days.reduce((top, day) => (day.total_cost > top.total_cost ? day : top));
  return (
    <Card
      title="Günlük harcama"
      note={
        highest.total_cost > 0
          ? `En yüksek gün ${dayText(highest.date)}: ${spentText(highest)}`
          : undefined
      }
      action={
        <Button variant="outline" size="sm" onClick={() => setAsTable(!asTable)}>
          {asTable ? "Grafik olarak göster" : "Tablo olarak göster"}
        </Button>
      }
    >
      {asTable ? (
        <DayTable days={days} today={today} />
      ) : (
        <DayColumns
          days={days.map((day) => ({
            date: day.date,
            value: day.total_cost,
            lines: dayLines(day, today),
          }))}
          today={today}
          label="Günlük harcama grafiği"
          tickText={usdText}
        />
      )}
    </Card>
  );
}

function dayLines(day: UsageDay, today: string) {
  const { request_count: requests, failed_count: failed, admin_count: tries } = day;
  return [
    dayText(day.date),
    spentText(day),
    `${tokenCountText(requests)} istek${failed > 0 ? `, ${tokenCountText(failed)} hata` : ""}`,
    ...(tries > 0 ? [`${tokenCountText(tries)} yönetici denemesi`] : []),
    ...(day.date === today ? ["Gün sürüyor"] : []),
  ];
}

function DayTable({ days, today }: Props) {
  return (
    // tabIndex: uzun tablo klavyeyle de kaydırılabilir.
    <div
      role="region"
      aria-label="Günlük harcama tablosu"
      tabIndex={0}
      className="max-h-96 overflow-auto rounded-sm pr-3 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
    >
      <table className="w-full text-right tabular-nums">
        <thead className="sticky top-0 bg-card text-muted-foreground">
          <tr className="[&>th]:py-2 [&>th]:pl-4 [&>th]:font-medium [&>th:first-child]:pl-0 [&>th:first-child]:text-left">
            <th scope="col">Gün</th>
            <th scope="col">Harcama</th>
            <th scope="col">İstek</th>
            <th scope="col">Hata oranı</th>
          </tr>
        </thead>
        <tbody className="divide-y border-t">
          {days.map((day) => (
            <tr key={day.date} className="[&>td]:py-2 [&>td]:pl-4">
              <th scope="row" className="py-2 text-left font-normal">
                {dayText(day.date)}
                {day.date === today && <span className="text-muted-foreground"> (sürüyor)</span>}
              </th>
              <td>{spentText(day)}</td>
              <td>{tokenCountText(day.request_count)}</td>
              <td>{shareText(day.failed_count, day.request_count)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
