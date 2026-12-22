// Analitik sayfasının üstündeki sayılar.
import type { Speed, UsagePerformance, UsageTotals } from "@codit/api-client";

import { ENOUGH, secondsText } from "@/lib/speed-text";
import { tokenCountText } from "@/lib/token-count";
import { shareText } from "@/lib/usage-text";

import { Card } from "./card";

// performance null ise süreler okunamadı.
type Props = { totals: UsageTotals; performance: UsagePerformance | null };

export function AnalyticsSummary({ totals, performance }: Props) {
  const { request_count: requests, failed_count: failed } = totals;
  const cancelled = performance?.cancelled_count ?? 0;
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Figure
        title="İstek"
        value={tokenCountText(requests)}
        notes={["Yönetici denemeleri ve soru setleri sayılmaz."]}
      />
      <Figure
        title="Hata oranı"
        value={shareText(failed, requests)}
        notes={[`${tokenCountText(failed)} istek hata verdi.`]}
      />
      <SpeedFigure
        title="Metin cevabının süresi"
        speed={performance?.totals.chat}
        extra={
          cancelled > 0 ? `Durdurulan ${tokenCountText(cancelled)} cevap sayılmaz.` : undefined
        }
      />
      <SpeedFigure title="Görselin süresi" speed={performance?.totals.media} />
    </div>
  );
}

type SpeedProps = { title: string; speed?: Speed; extra?: string };

function SpeedFigure({ title, speed, extra }: SpeedProps) {
  if (!speed) return <Figure title={title} value="—" notes={["Süreler okunamadı."]} />;
  const { measured_count: count, p50_ms: typical, p95_ms: slow } = speed;
  if (typical === null || slow === null) {
    return <Figure title={title} value="—" notes={["Bu günlerde ölçüm yok."]} />;
  }
  return (
    <Figure
      title={title}
      value={secondsText(typical)}
      notes={[
        "Yarısı bundan kısa sürdü.",
        count < ENOUGH
          ? `Yalnızca ${tokenCountText(count)} ölçüm var, süre değişebilir.`
          : `20 cevaptan 1'i ${secondsText(slow)} üstünde. ${tokenCountText(count)} ölçüm.`,
        ...(extra ? [extra] : []),
      ]}
    />
  );
}

function Figure({ title, value, notes }: { title: string; value: string; notes: string[] }) {
  return (
    <Card title={title}>
      <p className="text-3xl font-semibold tracking-tight">{value}</p>
      <div className="text-muted-foreground">
        {notes.map((note) => (
          <p key={note}>{note}</p>
        ))}
      </div>
    </Card>
  );
}
