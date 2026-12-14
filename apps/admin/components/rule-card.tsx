"use client";
// Tek bir yönlendirme kuralı: soruyu cevaplayacak model ve o cevap veremezse denenecek yedek.
import { useRouter } from "next/navigation";
import { type SubmitEvent, useState } from "react";

import type { AdminModel, RoutingRule } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import type { Failure } from "@/lib/failure";
import { ruleText } from "@/lib/rule-text";
import { type RuleModels, saveRule } from "@/lib/save-rule";

import { Card } from "./card";
import { FailureText } from "./failure";
import { FieldGrid } from "./model-form";
import { SelectField } from "./text-field";

// models: kurala yazılabilecek modeller.
type Props = { rule: RoutingRule; models: AdminModel[] };

export function RuleCard({ rule, models }: Props) {
  const router = useRouter();
  const { name, note } = ruleText(rule.task_type);
  const [chosen, setChosen] = useState<RuleModels>(rule);
  const [result, setResult] = useState<"saving" | "saved" | Failure | null>(null);

  const isSaving = result === "saving";
  const isChanged =
    chosen.primary_model_id !== rule.primary_model_id ||
    chosen.fallback_model_id !== rule.fallback_model_id;

  function choose(change: Partial<RuleModels>) {
    const next = { ...chosen, ...change };
    // Ana model kendisinin yedeği olamaz.
    if (next.fallback_model_id === next.primary_model_id) next.fallback_model_id = null;
    setChosen(next);
    setResult(null);
  }

  async function save(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSaving || !isChanged) return;
    setResult("saving");
    const { primary_model_id, fallback_model_id } = chosen;
    const failure = await saveRule(rule.task_type, { primary_model_id, fallback_model_id });
    setResult(failure ?? "saved");
    // Kaydedilen kural sayfaya servisten yeniden gelir.
    if (!failure) router.refresh();
  }

  return (
    <Card title={name} note={note}>
      <form aria-label={name} onSubmit={(event) => void save(event)} className="grid gap-4">
        <FieldGrid>
          <SelectField
            name={`${rule.task_type}-model`}
            label="Model"
            value={chosen.primary_model_id}
            disabled={isSaving}
            onChange={(event) => choose({ primary_model_id: event.target.value })}
          >
            <Options models={models} />
          </SelectField>
          <SelectField
            name={`${rule.task_type}-yedek`}
            label="Yedek model"
            hint="Model hiç cevap vermeye başlayamazsa denenir."
            value={chosen.fallback_model_id ?? ""}
            disabled={isSaving}
            onChange={(event) => choose({ fallback_model_id: event.target.value || null })}
          >
            <option value="">Yok</option>
            <Options models={models.filter(({ id }) => id !== chosen.primary_model_id)} />
          </SelectField>
        </FieldGrid>
        <div className="flex flex-wrap items-center justify-end gap-x-4 gap-y-2">
          <div role="status" className="min-w-0 flex-1">
            {result === "saved" && "Kaydedildi. Yeni sorular bu seçime göre cevaplanır."}
            {typeof result === "object" && result && <FailureText failure={result} />}
          </div>
          <Button
            type="submit"
            aria-disabled={isSaving || !isChanged}
            className="aria-disabled:opacity-50"
          >
            {isSaving ? "Kaydediliyor…" : "Kaydet"}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function Options({ models }: { models: AdminModel[] }) {
  return models.map(({ id, display_name }) => (
    <option key={id} value={id}>
      {display_name}
    </option>
  ));
}
