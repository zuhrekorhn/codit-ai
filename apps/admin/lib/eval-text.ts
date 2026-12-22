// Soru seti sınavlarının ekrandaki yazıları.
import type { EvalRun } from "@codit/api-client";

export const EVALS_HREF = "/soru-setleri";

type Status = EvalRun["status"];
type Tone = "success" | "warning" | "muted" | "danger";

const STATUS: Record<Status, { tone: Tone; name: string }> = {
  queued: { tone: "warning", name: "Sırada" },
  running: { tone: "warning", name: "Sürüyor" },
  completed: { tone: "success", name: "Bitti" },
  budget_reached: { tone: "danger", name: "Tutar sınırı doldu" },
  cancelled: { tone: "muted", name: "Durduruldu" },
  failed: { tone: "danger", name: "Yarıda kaldı" },
};

export const isActive = ({ status }: Pick<EvalRun, "status">) =>
  status === "queued" || status === "running";

// detail: kaç sorunun sorulduğu ya da cevap alınamayan soru sayısı.
export function runStatus({ status, counts, question_count: total }: EvalRun) {
  const { asking, ...ended } = counts;
  const done = Object.values(ended).reduce((sum, count) => sum + count, 0);
  if (status !== "completed") {
    return {
      ...STATUS[status],
      detail: `${done}/${total} soru${asking ? ` (${asking} soruluyor)` : ""}`,
    };
  }
  return {
    ...STATUS[status],
    detail: counts.failed ? `${counts.failed} soru cevapsız` : undefined,
  };
}

// Tek bir yüzde yazılmaz. Uydurulan cevap ile bilmediğini söyleyen cevap aynı şey değildir.
export function scoreOf({ status, counts, scored }: EvalRun): { score: string; details: string[] } {
  const waiting = [
    counts.review > 0 && `${counts.review} cevaba bakılacak`,
    counts.blind > 0 && `${counts.blind} cevap okunacak`,
  ].filter((text) => text !== false);
  if (scored === null) {
    return { score: `${counts.correct} doğru`, details: ["Setin dosyası sonradan değişti"] };
  }
  if (scored.question_count === 0) return { score: "Okunarak puanlanır", details: waiting };
  const isWhole = status === "completed";
  return {
    score: isWhole ? `${counts.correct}/${scored.question_count} doğru` : `${counts.correct} doğru`,
    details: [`${scored.invented} uydurma, ${counts.unknown} bilmiyorum`, ...waiting],
  };
}
