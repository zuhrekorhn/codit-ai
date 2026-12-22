"use client";
// Yeni sınav formu. Aynı set bir ya da birkaç modele sorulur, her model ayrı bir sınavdır.
import type { AdminModel, EvalBudget, EvalEstimate, EvalSet } from "@codit/api-client";
import { useRouter } from "next/navigation";
import { type SubmitEvent, useRef, useState } from "react";

import { Button } from "@codit/ui/components/button";

import { budgetLeft, EVALS_HREF } from "@/lib/eval-text";
import type { Failure } from "@/lib/failure";
import { usdInput } from "@/lib/price-text";
import {
  estimateEval,
  maxCost,
  type NewEval as Wanted,
  startEval,
  suggestedLimit,
  type WantedEval,
} from "@/lib/start-eval";
import { shortUsdText } from "@/lib/usage-text";

import { Card } from "./card";
import { NewEvalModel } from "./new-eval-model";
import { SelectField } from "./text-field";

type Effort = AdminModel["reasoning_effort"];
type Props = {
  sets: EvalSet[];
  models: AdminModel[];
  // Modellerin kimliğine göre kabul ettikleri düşünme ayarları. Bilinmeyen undefined.
  accepted: Record<string, string[] | undefined>;
  // En yenisi başta. live yayındaki sürüm.
  versions: string[];
  live: string;
  budget: EvalBudget;
};
type Asked = EvalEstimate | "loading" | "failed";
type Sent = { id: string } | Failure;

export function NewEval({ sets, models, accepted, versions, live, budget }: Props) {
  const router = useRouter();
  const [setName, setSetName] = useState(sets[0]!.name);
  const [version, setVersion] = useState(live);
  // Seçilen modeller ve düşünme ayarları.
  const [efforts, setEfforts] = useState<Record<string, Effort>>({});
  // Tahminler ve yazılan sınırlar seçime göre saklanır. Geç gelen cevap başka seçime yazılmaz.
  const [estimates, setEstimates] = useState<Record<string, Asked>>({});
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [sent, setSent] = useState<Record<string, Sent>>({});
  const [isSending, setIsSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // İsteklerin anahtarları. Aynı istek yeniden denenince aynı anahtar gider.
  const keys = useRef(new Map<string, string>());

  const chosen = models.filter(({ id }) => id in efforts);
  const rows = chosen.map((model) => {
    const wanted = wantedOf(setName, model.id, efforts[model.id]!);
    const key = JSON.stringify(wanted);
    const estimate = estimates[key];
    const limit = typed[key] ?? limitText(estimate, budget.run_limit);
    return { model, wanted, key, estimate, limit, cost: maxCost(limit, budget.run_limit) };
  });
  const waiting = rows.filter(({ model }) => !isStarted(sent[model.id]));
  const total = waiting.reduce((sum, { cost }) => sum + (typeof cost === "number" ? cost : 0), 0);

  function ask(wanted: WantedEval) {
    const key = JSON.stringify(wanted);
    const known = estimates[key];
    if (known !== undefined && known !== "failed") return;
    setEstimates((all) => ({ ...all, [key]: "loading" }));
    void estimateEval(wanted).then((found) =>
      setEstimates((all) => ({ ...all, [key]: found ?? "failed" })),
    );
  }

  function choose(id: string, effort: Effort | undefined) {
    setEfforts(effort === undefined ? without(efforts, id) : { ...efforts, [id]: effort });
    setSent((all) => without(all, id));
    setError(null);
    if (effort !== undefined) ask(wantedOf(setName, id, effort));
  }

  function chooseSet(name: string) {
    setSetName(name);
    setSent({});
    for (const [id, effort] of Object.entries(efforts)) ask(wantedOf(name, id, effort));
  }

  async function start(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSending) return;
    if (waiting.length === 0) return setError("En az bir model seç.");
    if (waiting.some(({ cost }) => typeof cost === "string")) {
      return setError("Üst sınırı boş ya da yanlış yazılmış bir model var.");
    }
    setError(null);
    setIsSending(true);
    let hasFailed = false;
    // Sırayla gider. Aylık sınır hepsine yetmezse hangilerinin başladığı belli olur.
    for (const { model, wanted, cost } of waiting) {
      const body: Wanted = { ...wanted, system_prompt_version: version, max_cost: Number(cost) };
      const result = await startEval(keyOf(keys.current, body), body);
      hasFailed ||= !("id" in result);
      setSent((all) => ({ ...all, [model.id]: result }));
    }
    // Hepsi başladıysa düğme kapalı kalır, liste açılana kadar ikinci istek gitmez.
    if (!hasFailed) return router.push(EVALS_HREF);
    setIsSending(false);
    setError("Bazı sınavlar başlamadı. Nedeni modelin altında yazıyor.");
  }

  return (
    <form
      noValidate
      onSubmit={(event) => void start(event)}
      className="flex max-w-3xl flex-col gap-4"
    >
      <Card title="Sorular">
        <div className="grid items-start gap-4 sm:grid-cols-2">
          <SelectField
            name="eval_set"
            label="Set"
            value={setName}
            disabled={isSending}
            onChange={(event) => chooseSet(event.target.value)}
          >
            {sets.map(({ name, question_count: count, blind_count: blind }) => (
              <option key={name} value={name}>
                {name} ({count} soru{blind > 0 && `, ${blind} tanesi okunacak`})
              </option>
            ))}
          </SelectField>
          <SelectField
            name="system_prompt_version"
            label="Sistem promptu"
            value={version}
            disabled={isSending}
            onChange={(event) => {
              setVersion(event.target.value);
              setSent({});
            }}
          >
            {versions.map((name) => (
              <option key={name} value={name}>
                {name === live ? `${name} (yayında)` : name}
              </option>
            ))}
          </SelectField>
        </div>
      </Card>
      <Card title="Modeller" note="Her model için ayrı bir sınav başlar.">
        <ul className="divide-y">
          {models.map((model) => {
            const row = rows.find((item) => item.model.id === model.id);
            return (
              <NewEvalModel
                key={model.id}
                model={model}
                accepted={accepted[model.id]}
                chosen={
                  row && {
                    effort: efforts[model.id]!,
                    estimate: row.estimate,
                    limit: row.limit,
                    limitError: typeof row.cost === "string" && row.limit ? row.cost : undefined,
                    isShort: isShort(row.estimate, row.cost),
                  }
                }
                sent={sent[model.id]}
                disabled={isSending || isStarted(sent[model.id])}
                onChoose={(effort) => choose(model.id, effort)}
                onLimit={(text) => row && setTyped((all) => ({ ...all, [row.key]: text }))}
                onRetry={() => row && ask(row.wanted)}
              />
            );
          })}
        </ul>
      </Card>
      <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t bg-background py-3 text-sm">
        <div className="min-w-0 flex-1 basis-64">
          <p>
            En fazla {shortUsdText(total)} harcanır, bu ay {shortUsdText(budgetLeft(budget))} kaldı.
          </p>
          {total > budgetLeft(budget) && (
            <p className="text-warning">Aylık sınır seçtiklerinin hepsine yetmiyor.</p>
          )}
          <p role="alert" className="text-destructive empty:hidden">
            {error}
          </p>
        </div>
        <Button type="submit" aria-disabled={isSending} className="aria-disabled:opacity-50">
          {isSending ? "Başlatılıyor…" : "Başlat"}
        </Button>
      </div>
    </form>
  );
}

const wantedOf = (eval_set: string, model_id: string, reasoning_effort: Effort): WantedEval => ({
  eval_set,
  model_id,
  reasoning_effort,
});

const without = <T,>(all: Record<string, T>, id: string) =>
  Object.fromEntries(Object.entries(all).filter(([key]) => key !== id));

const isStarted = (sent: Sent | undefined) => sent !== undefined && "id" in sent;

const limitText = (estimate: Asked | undefined, runLimit: number) =>
  typeof estimate === "object" ? usdInput(suggestedLimit(estimate, runLimit)) : "";

// Yazılan sınır önerilenden düşükse sınav bitmeden durabilir.
const isShort = (estimate: Asked | undefined, cost: number | string) =>
  typeof estimate === "object" && typeof cost === "number" && cost < estimate.suggested_max_cost;

function keyOf(keys: Map<string, string>, body: Wanted) {
  const text = JSON.stringify(body);
  const key = keys.get(text) ?? crypto.randomUUID();
  keys.set(text, key);
  return key;
}
