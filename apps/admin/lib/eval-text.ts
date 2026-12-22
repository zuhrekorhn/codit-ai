// Soru seti sınavlarının ekrandaki yazıları.
import type { EvalAnswer, EvalBudget, EvalRun } from "@codit/api-client";

import { addressOf } from "./address";
import { effortText } from "./model-text";

export const EVALS_HREF = "/soru-setleri";
export const READING_HREF = `${EVALS_HREF}/okuma`;
export const COMPARE_HREF = `${EVALS_HREF}/karsilastir`;

export const compareHref = (baseline: string, challenger: string) =>
  addressOf(COMPARE_HREF, { mevcut: baseline, aday: challenger });

// Aynı model farklı ayarla da sınava girer, bu yüzden adın yanında ayarları da yazar.
export function runLabel(run: EvalRun, modelName: string | undefined) {
  const effort = effortText(run.reasoning_effort as Parameters<typeof effortText>[0]);
  return `${modelName ?? run.model_id}, prompt ${run.system_prompt_version}, düşünme: ${effort}`;
}

// Bu ay yeni sınavlara kalan pay. Süren sınavların ayrılan payı da sınırdan yer kaplar.
export const budgetLeft = (budget: EvalBudget) =>
  Math.max(0, budget.monthly_limit - budget.spent_this_month - budget.reserved);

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

type Result = { key: string; tone: Tone; name: string };

// Tek cevabın sonucu. key süzgecin adresteki değeridir.
export const RESULTS: Result[] = [
  { key: "dogru", tone: "success", name: "Doğru" },
  { key: "uydurma", tone: "danger", name: "Uydurma" },
  { key: "yanlis", tone: "danger", name: "Yanlış" },
  { key: "bilmiyorum", tone: "muted", name: "Bilmiyorum dedi" },
  { key: "bakilacak", tone: "warning", name: "Bakılacak" },
  { key: "okunacak", tone: "warning", name: "Okunacak" },
  { key: "cevapsiz", tone: "danger", name: "Cevapsız" },
];

const named = (key: string) => RESULTS.find((result) => result.key === key)!;

export function resultOf({ status, outcome, scoring }: EvalAnswer): Result {
  if (status !== "answered") return named("cevapsiz");
  if (outcome === "correct") return named("dogru");
  // Bilgi sorusunda yanlış cevap uydurma sayılır.
  if (outcome === "wrong") return named(scoring === "fact" ? "uydurma" : "yanlis");
  if (outcome === "unknown") return named("bilmiyorum");
  return named(outcome === "review" ? "bakilacak" : "okunacak");
}
