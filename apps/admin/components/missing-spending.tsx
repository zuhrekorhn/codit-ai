// Dashboard'daki sayılara girmeyen harcamalar. Yönetici sayıya ne kadar güvenebileceğini bilmeli.
import type { DateRange } from "@/lib/date-range";
import { timeText } from "@/lib/time-text";

import { Card } from "./card";

// Paneldeki denemeler bu günden beri kayda giriyor (#407).
const TRIES_RECORDED_SINCE = "2026-12-18";

type Props = { range: DateRange; today: string; lastRecordAt: string | null };

export function MissingSpending({ range, today, lastRecordAt }: Props) {
  return (
    <Card title="Bu sayılarda olmayanlar">
      <ul className="flex list-disc flex-col gap-1 pl-5">
        <li>Bilgisayardaki betikle çalıştırılan soru setlerinin harcaması buraya kaydedilmiyor.</li>
        {range.from < TRIES_RECORDED_SINCE && (
          <li>18 Aralık 2026&apos;dan önceki yönetici denemeleri kayıtlı değil.</li>
        )}
        {range.to >= today && (
          <li>Son bir saatin harcaması henüz gelmemiş olabilir, sayılar sonradan artabilir.</li>
        )}
      </ul>
      <p className="text-muted-foreground">
        {lastRecordAt === null
          ? "Henüz hiç kullanım kaydı yok."
          : `Son kayıt: ${timeText(lastRecordAt)}`}
      </p>
    </Card>
  );
}
