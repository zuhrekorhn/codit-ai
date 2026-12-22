"use client";
// Günlerin çubuk grafiği. Neyin çizildiğini bilmez, değeri ve kutuda yazacakları hazır alır.
import { type KeyboardEvent, useRef, useState } from "react";

import { axisTicks, labeledDays } from "@/lib/chart-scale";
import { shortDayText } from "@/lib/date-range";

// value null ise o gün ölçüm yok, çubuk çizilmez.
// lines: ilki gün, ikincisi kalın yazılan değer, gerisi ayrıntı.
export type DayPoint = { date: string; value: number | null; lines: string[] };

type Props = {
  days: DayPoint[];
  today: string;
  label: string;
  tickText: (value: number) => string;
};

export function DayColumns({ days, today, label, tickText }: Props) {
  // Üzerine gelinen ya da klavyeyle seçilen gün.
  const [active, setActive] = useState<number | null>(null);
  // Tab tuşu grafiğe bir kez uğrar, günler arasında ok tuşlarıyla gezilir.
  const [reachable, setReachable] = useState(days.length - 1);
  const columns = useRef<(HTMLButtonElement | null)[]>([]);
  const ticks = axisTicks(Math.max(...days.map(({ value }) => value ?? 0)));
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
        <span className="invisible">{longest(ticks.map(tickText))}</span>
        {ticks.map((tick) => (
          <span
            key={tick}
            className="absolute right-0 translate-y-1/2 whitespace-nowrap"
            style={{ bottom: `${(tick / top) * 100}%` }}
          >
            {tickText(tick)}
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
            aria-label={`${label}, günler arasında ok tuşlarıyla gezilir`}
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
                aria-label={day.lines.join(", ")}
                onPointerEnter={() => setActive(index)}
                onFocus={() => {
                  setActive(index);
                  setReachable(index);
                }}
                onBlur={() => setActive(null)}
                className="group flex min-w-0 flex-1 items-end justify-center rounded-sm px-px outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                {(day.value ?? 0) > 0 && (
                  <span
                    className={`min-h-0.5 w-full max-w-6 rounded-t-sm bg-primary group-hover:opacity-80 ${day.date === today ? "opacity-60" : ""}`}
                    style={{ height: `${((day.value ?? 0) / top) * 100}%` }}
                  />
                )}
              </button>
            ))}
          </div>
          {active !== null && days[active] && (
            <Readout lines={days[active].lines} place={((active + 0.5) / days.length) * 100} />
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
            Soluk çubuk bugün. Gün sürüyor, sayılar değişebilir.
          </p>
        )}
      </div>
    </div>
  );
}

// Kutu çubuğun hizasında durur. Kenarlara yaklaştıkça içeri kayar, grafiğin dışına taşmaz.
function Readout({ lines, place }: { lines: string[]; place: number }) {
  const [date, value, ...rest] = lines;
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute -top-2 z-10 rounded-md border bg-background px-3 py-2 whitespace-nowrap text-foreground shadow-md"
      style={{ left: `${place}%`, transform: `translateX(-${place}%)` }}
    >
      <p className="font-semibold">{value}</p>
      {[date, ...rest].map((line) => (
        <p key={line} className="text-xs text-muted-foreground">
          {line}
        </p>
      ))}
    </div>
  );
}

const longest = (texts: string[]) =>
  texts.reduce((long, text) => (text.length > long.length ? text : long));
