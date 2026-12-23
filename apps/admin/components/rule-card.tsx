"use client";
// Tek bir yönlendirme kuralı: soruyu cevaplayacak model ve o cevap veremezse denenecek yedek.
import { useRouter } from "next/navigation";
import { type SubmitEvent, useState } from "react";

import type { AdminModel, RoutingRule } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { deleteRule } from "@/lib/delete-rule";
import type { Failure } from "@/lib/failure";
import { IMAGE_RULE, ROUTER_RULE, SUMMARY_RULE, TASK_RULES, ruleText } from "@/lib/rule-text";
import { saveRule } from "@/lib/save-rule";

import { Card } from "./card";
import { FailureText } from "./failure";
import { FieldGrid } from "./model-form";
import { SelectField } from "./text-field";

// Henüz açılmamış kuralın modeli null.
type Models = { primary_model_id: string | null; fallback_model_id: string | null };
// models: kurala yazılabilecek modeller.
type Props = { rule: Pick<RoutingRule, "task_type"> & Models; models: AdminModel[] };

export function RuleCard({ rule, models }: Props) {
  const router = useRouter();
  const { name, note } = ruleText(rule.task_type);
  const [chosen, setChosen] = useState<Models>(rule);
  const [result, setResult] = useState<"saving" | "saved" | "closing" | "closed" | Failure | null>(
    null,
  );
  const hasFallback = ![IMAGE_RULE, ROUTER_RULE, SUMMARY_RULE].includes(rule.task_type);

  const isTask = TASK_RULES.includes(rule.task_type);

  // Özet kapanınca sohbetler özetsiz sürer, türün kuralı kapanınca genel model cevaplar.
  const canClose = (isTask || rule.task_type === SUMMARY_RULE) && rule.primary_model_id !== null;
  const isSaving = result === "saving" || result === "closing";
  const isChanged =
    chosen.primary_model_id !== rule.primary_model_id ||
    chosen.fallback_model_id !== rule.fallback_model_id;

  function choose(change: Partial<Models>) {
    const next = { ...chosen, ...change };
    // Ana model kendisinin yedeği olamaz.
    if (next.fallback_model_id === next.primary_model_id) next.fallback_model_id = null;
    setChosen(next);
    setResult(null);
  }

  async function save(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const { primary_model_id, fallback_model_id } = chosen;
    if (isSaving || !isChanged || !primary_model_id) return;
    setResult("saving");
    const failure = await saveRule(rule.task_type, { primary_model_id, fallback_model_id });
    setResult(failure ?? "saved");
    // Kaydedilen kural sayfaya servisten yeniden gelir.
    if (!failure) router.refresh();
  }

  async function close() {
    if (isSaving) return;
    setResult("closing");
    const failure = await deleteRule(rule.task_type);
    setResult(failure ?? "closed");
    if (failure) return;
    setChosen({ primary_model_id: null, fallback_model_id: null });
    router.refresh();
  }

  if (models.length === 0 && !rule.primary_model_id) {
    return (
      <Card title={name} note={note}>
        <p className="text-muted-foreground">
          Seçilebilecek açık model yok. Önce Modeller sayfasından bir model ekle ve aç.
        </p>
      </Card>
    );
  }

  return (
    <Card title={name} note={note}>
      <form aria-label={name} onSubmit={(event) => void save(event)} className="grid gap-4">
        <FieldGrid>
          <SelectField
            name={`${rule.task_type}-model`}
            label="Model"
            value={chosen.primary_model_id ?? ""}
            disabled={isSaving}
            onChange={(event) => choose({ primary_model_id: event.target.value || null })}
          >
            {!rule.primary_model_id && (
              <option value="">{isTask ? "Otomatik seçimin modeli" : "Seç"}</option>
            )}
            <Options models={models} />
          </SelectField>
          {hasFallback && (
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
          )}
        </FieldGrid>
        <div className="flex flex-wrap items-center justify-end gap-x-4 gap-y-2">
          <div role="status" className="min-w-0 flex-1">
            {result === "saved" && "Kaydedildi. Yeni sorular bu seçime göre cevaplanır."}
            {result === "closed" &&
              (isTask
                ? "Kapatıldı. Bu soruları artık otomatik seçimin modeli cevaplar."
                : "Kapatıldı. Açmak için model seçip kaydet.")}
            {typeof result === "object" && result && <FailureText failure={result} />}
          </div>
          {canClose && (
            <Button
              type="button"
              variant="outline"
              aria-disabled={isSaving}
              className="aria-disabled:opacity-50"
              onClick={() => void close()}
            >
              {result === "closing" ? "Kapatılıyor…" : "Kapat"}
            </Button>
          )}
          <Button
            type="submit"
            aria-disabled={isSaving || !isChanged || !chosen.primary_model_id}
            className="aria-disabled:opacity-50"
          >
            {result === "saving" ? "Kaydediliyor…" : "Kaydet"}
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
