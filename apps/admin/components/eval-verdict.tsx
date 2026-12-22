// Karşılaştırmanın kararı: hangi seçenek kazandı ya da karar için ne eksik.
import type { EvalComparison } from "@codit/api-client";

import { Card } from "./card";
import { StartReading } from "./start-reading";

type Props = { comparison: EvalComparison; baselineName: string; challengerName: string };

const BLOCKERS: Record<EvalComparison["blockers"][number], string> = {
  incomplete: "Sınavlardan biri bitmedi ya da cevapsız sorusu var. O sınavı yeniden başlat.",
  unread: "Okunarak puanlanan cevaplar henüz okunmadı ya da okuma bitirilmedi.",
  review: "Betiğin puanlayamadığı cevaplar var. Onları da okurken sen puanlarsın.",
};

export function EvalVerdict({ comparison, baselineName, challengerName }: Props) {
  const { winner, blockers, baseline, challenger, reading } = comparison;
  const { scored_margin: scored, read_margin: read } = comparison;
  const canRead = !blockers.includes("incomplete") && !reading?.finished_at;
  return (
    <Card title="Karar">
      {winner === "challenger" && (
        <p className="text-base font-medium">Aday kazandı: {challengerName}</p>
      )}
      {winner === "baseline" && (
        <div>
          <p className="text-base font-medium">Bugünkü seçenek kalıyor: {baselineName}</p>
          <p>Aday yeterince önde değil. Daha küçük fark şans olabilir.</p>
        </div>
      )}
      {winner === null && (
        <div>
          <p className="text-base font-medium">Henüz karar yok</p>
          <ul className="list-disc pl-5">
            {blockers.map((blocker) => (
              <li key={blocker}>{BLOCKERS[blocker]}</li>
            ))}
          </ul>
        </div>
      )}
      {canRead && (
        <StartReading
          baseline={baseline.run.id}
          challenger={challenger.run.id}
          text={
            reading
              ? `Okumaya devam et (${reading.decided_count}/${reading.item_count})`
              : "Cevapları okumaya başla"
          }
        />
      )}
      <p className="text-muted-foreground">
        {(baseline.run.scored?.question_count ?? 0) > 0
          ? `Adayın kazanması için puanlanan sorularda en az ${scored} ya da okunan sorularda en az ${read} soru önde olması gerekir. Öbür bölümde de o kadar geride kalmamalıdır.`
          : `Bu setin bütün cevapları okunarak puanlanır. Adayın kazanması için en az ${read} soru önde olması gerekir.`}
      </p>
    </Card>
  );
}
