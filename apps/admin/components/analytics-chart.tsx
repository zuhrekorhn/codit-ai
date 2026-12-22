"use client";
// Günlere göre istek sayısı, hata oranı ya da cevap süresi. Aynı sayılar tablo olarak da görülür.
import { useState } from "react";

import { Button } from "@codit/ui/components/button";

import type { DayRow } from "@/lib/analytics";
import { dayText } from "@/lib/date-range";
import { secondsText, slowText, typicalText } from "@/lib/speed-text";
import { tokenCountText } from "@/lib/token-count";
import { shareText } from "@/lib/usage-text";

import { Card } from "./card";
import { DayColumns } from "./day-columns";
import { DownloadReport } from "./download-report";
import { SimpleRow, SimpleTable } from "./simple-table";

type View = {
  name: string;
  valueOf: (day: DayRow) => number | null;
  tickText: (value: number) => string;
  linesOf: (day: DayRow) => string[];
};

const requestsText = ({ requests, failed }: DayRow) =>
  `${tokenCountText(requests)} istek, ${tokenCountText(failed)} hata`;

const VIEWS: View[] = [
  {
    name: "İstek",
    valueOf: ({ requests }) => requests,
    tickText: tokenCountText,
    linesOf: (day) => [
      `${tokenCountText(day.requests)} istek`,
      `${tokenCountText(day.failed)} hata`,
    ],
  },
  {
    name: "Hata oranı",
    // Yüzde olarak çizilir, eksen tam sayılara bölünür.
    valueOf: ({ requests, failed }) => (requests === 0 ? null : (failed / requests) * 100),
    tickText: (percent) => `%${percent}`,
    linesOf: (day) => [`Hata oranı ${shareText(day.failed, day.requests)}`, requestsText(day)],
  },
  speedView("Metin süresi", ({ chat }) => chat),
  speedView("Görsel süresi", ({ media }) => media),
];

function speedView(name: string, speedOf: (day: DayRow) => DayRow["chat"]): View {
  return {
    name,
    valueOf: (day) => speedOf(day).p50_ms,
    tickText: secondsText,
    linesOf: (day) => {
      const { measured_count: count, p50_ms: ms } = speedOf(day);
      if (ms === null) return ["Ölçüm yok"];
      return [`Tipik süre ${secondsText(ms)}`, `${tokenCountText(count)} ölçüm`];
    },
  };
}

type Props = { days: DayRow[]; today: string; rangeParams: Record<string, string> };

export function AnalyticsChart({ days, today, rangeParams }: Props) {
  const [view, setView] = useState(VIEWS[0]!);
  const [asTable, setAsTable] = useState(false);
  return (
    <Card
      title="Günlere göre"
      action={
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => setAsTable(!asTable)}>
            {asTable ? "Grafik olarak göster" : "Tablo olarak göster"}
          </Button>
          <DownloadReport report="gun" name="Gün" rangeParams={rangeParams} />
        </div>
      }
    >
      {asTable ? (
        <DayTable days={days} today={today} />
      ) : (
        <>
          <div role="group" aria-label="Grafikte görünen" className="flex flex-wrap gap-1">
            {VIEWS.map((one) => (
              <Button
                key={one.name}
                size="sm"
                variant={one === view ? "secondary" : "ghost"}
                aria-pressed={one === view}
                onClick={() => setView(one)}
              >
                {one.name}
              </Button>
            ))}
          </div>
          <DayColumns
            days={days.map((day) => ({
              date: day.date,
              value: view.valueOf(day),
              lines: [
                dayText(day.date),
                ...view.linesOf(day),
                ...(day.date === today ? ["Gün sürüyor"] : []),
              ],
            }))}
            today={today}
            label={`${view.name} grafiği`}
            tickText={view.tickText}
          />
        </>
      )}
    </Card>
  );
}

function DayTable({ days, today }: { days: DayRow[]; today: string }) {
  const heads = ["Gün", "İstek", "Hata oranı", "Metin süresi", "Yavaş metin", "Görsel süresi"];
  return (
    <SimpleTable label="Günlere göre tablo" heads={heads}>
      {days.map((day) => (
        <SimpleRow
          key={day.date}
          name={`${dayText(day.date)}${day.date === today ? " (sürüyor)" : ""}`}
          cells={[
            tokenCountText(day.requests),
            shareText(day.failed, day.requests),
            typicalText(day.chat),
            slowText(day.chat),
            typicalText(day.media),
          ]}
        />
      ))}
    </SimpleTable>
  );
}
