"use client";
// Günlük harcamanın çubuk grafiği. Aynı sayılar tablo olarak da görülebilir.
import { type KeyboardEvent, useRef, useState } from "react";

import type { UsageDay } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { axisTicks, labeledDays } from "@/lib/chart-scale";
import { dayText, shortDayText } from "@/lib/date-range";
import { usdText } from "@/lib/price-text";
import { tokenCountText } from "@/lib/token-count";
import { shareText, spentText } from "@/lib/usage-text";

import { Card } from "./card";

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
        <Columns days={days} today={today} highest={highest.total_cost} />
      )}
    </Card>
  );
}

function Columns({ days, today, highest }: Props & { highest: number }) {
  // Üzerine gelinen ya da klavyeyle seçilen gün.
  const [active, setActive] = useState<number | null>(null);
  // Tab tuşu grafiğe bir kez uğrar, günler arasında ok tuşlarıyla gezilir.
  const [reachable, setReachable] = useState(days.length - 1);
  const columns = useRef<(HTMLButtonElement | null)[]>([]);
  const ticks = axisTicks(highest);
  const top = ticks.at(-1) || 1;

  function move(event: KeyboardEvent) {
    const last = days.length - 1;
    const target = {
      ArrowLeft: Math.max(0, reachable - 1),
      ArrowRight: Math.min(last, reachable + 1),
      Home: 0,
      End: last,
    }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    columns.current[target]?.focus();
  }

  return (
    <div className="flex gap-2">
      {/* Görünmeyen en uzun yazı sütunun genişliğini belirler, tutarlar çizgilerin hizasında durur. */}
      <div aria-hidden className="relative h-52 text-xs text-muted-foreground tabular-nums">
        <span className="invisible">{longest(ticks.map(usdText))}</span>
        {ticks.map((tick) => (
          <span
            key={tick}
            className="absolute right-0 translate-y-1/2 whitespace-nowrap"
            style={{ bottom: `${(tick / top) * 100}%` }}
          >
            {usdText(tick)}
          </span>
        ))}
      </div>
      <div className="min-w-0 flex-1">
        <div className="relative h-52">
          {ticks.map((tick) => (
            <div
              key={tick}
              aria-hidden
              className="absolute inset-x-0 border-t"
              style={{ bottom: `${(tick / top) * 100}%` }}
            />
          ))}
          <div
            role="group"
            aria-label="Günlük harcama grafiği, günler arasında ok tuşlarıyla gezilir"
            onKeyDown={move}
            onPointerLeave={() => setActive(null)}
            className="absolute inset-0 flex"
          >
            {days.map((day, index) => (
              <button
                key={day.date}
                ref={(element) => {
                  columns.current[index] = element;
                }}
                type="button"
                tabIndex={index === reachable ? 0 : -1}
                aria-label={dayLines(day, today).join(", ")}
                onPointerEnter={() => setActive(index)}
                onFocus={() => {
                  setActive(index);
                  setReachable(index);
                }}
                onBlur={() => setActive(null)}
                className="group flex min-w-0 flex-1 items-end justify-center rounded-sm px-px outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {day.total_cost > 0 && (
                  <span
                    className={`min-h-0.5 w-full max-w-6 rounded-t-sm bg-primary group-hover:opacity-80 ${day.date === today ? "opacity-60" : ""}`}
                    style={{ height: `${(day.total_cost / top) * 100}%` }}
                  />
                )}
              </button>
            ))}
          </div>
          {active !== null && days[active] && (
            <Readout
              lines={dayLines(days[active], today)}
              place={((active + 0.5) / days.length) * 100}
            />
          )}
        </div>
        <div aria-hidden className="relative mt-2 h-4 text-xs text-muted-foreground">
          {labeledDays(days.length).map((index) => {
            const place = ((index + 0.5) / days.length) * 100;
            // Uçtaki yazılar içeri kayar, yoksa grafiğin dışına taşarlardı.
            const shift = index === 0 || index === days.length - 1 ? place : 50;
            return (
              <span
                key={index}
                className="absolute whitespace-nowrap"
                style={{ left: `${place}%`, transform: `translateX(-${shift}%)` }}
              >
                {shortDayText(days[index]!.date)}
              </span>
            );
          })}
        </div>
        {days.at(-1)!.date === today && (
          <p className="mt-2 text-muted-foreground">
            Soluk çubuk bugün. Gün sürüyor, tutar artabilir.
          </p>
        )}
      </div>
    </div>
  );
}

// Kutu çubuğun hizasında durur. Kenarlara yaklaştıkça içeri kayar, grafiğin dışına taşmaz.
function Readout({ lines, place }: { lines: string[]; place: number }) {
  const [date, spent, ...rest] = lines;
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute -top-2 z-10 rounded-md border bg-background px-3 py-2 whitespace-nowrap text-foreground shadow-md"
      style={{ left: `${place}%`, transform: `translateX(-${place}%)` }}
    >
      <p className="font-semibold">{spent}</p>
      {[date, ...rest].map((line) => (
        <p key={line} className="text-xs text-muted-foreground">
          {line}
        </p>
      ))}
    </div>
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

const longest = (texts: string[]) =>
  texts.reduce((long, text) => (text.length > long.length ? text : long));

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
