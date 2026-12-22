// Yeni sınav formunda bir modelin satırı: seçim, düşünme ayarı, tahmini tutar ve üst sınır.
import type { AdminModel, EvalEstimate } from "@codit/api-client";
import Link from "next/link";

import { Button } from "@codit/ui/components/button";

import { EVALS_HREF } from "@/lib/eval-text";
import type { Failure } from "@/lib/failure";
import { effortChoices, isFake, NO_EFFORT, STATUS_TEXT, UNSET_EFFORT } from "@/lib/model-text";
import { roundedUsdText } from "@/lib/usage-text";

import { FailureText } from "./failure";
import { SelectField, TextField } from "./text-field";

type Effort = AdminModel["reasoning_effort"];
type Chosen = {
  effort: Effort;
  estimate: EvalEstimate | "loading" | "failed" | undefined;
  limit: string;
  limitError: string | undefined;
  isShort: boolean;
};
type Props = {
  model: AdminModel;
  // Modelin kabul ettiği düşünme ayarları, bilinmiyorsa undefined.
  accepted: string[] | undefined;
  // Model seçilmediyse undefined.
  chosen: Chosen | undefined;
  sent: { id: string } | Failure | undefined;
  disabled: boolean;
  // undefined, modeli seçimden çıkarır.
  onChoose: (effort: Effort | undefined) => void;
  onLimit: (text: string) => void;
  onRetry: () => void;
};

export function NewEvalModel(props: Props) {
  const { model, accepted, chosen, sent, disabled, onChoose, onLimit, onRetry } = props;
  return (
    <li className="flex flex-col gap-3 py-3 first:pt-0 last:pb-0">
      <label className="flex items-center gap-2 font-medium">
        <input
          type="checkbox"
          checked={chosen !== undefined}
          disabled={disabled}
          onChange={(event) => onChoose(event.target.checked ? model.reasoning_effort : undefined)}
          className="size-4 accent-primary"
        />
        {model.display_name}
        {model.status !== "active" && (
          <span className="font-normal text-muted-foreground">({STATUS_TEXT[model.status]})</span>
        )}
      </label>
      {chosen && (
        <div className="grid items-start gap-4 pl-6 sm:grid-cols-2">
          <SelectField
            name={`effort-${model.id}`}
            label="Düşünme ayarı"
            value={chosen.effort ?? UNSET_EFFORT}
            disabled={disabled}
            onChange={({ target }) =>
              onChoose(target.value === UNSET_EFFORT ? null : (target.value as Effort))
            }
          >
            <option value={UNSET_EFFORT}>{NO_EFFORT}</option>
            {effortChoices(accepted, model.reasoning_effort).map(({ effort, text }) => (
              <option key={effort} value={effort}>
                {text}
              </option>
            ))}
          </SelectField>
          <TextField
            name={`limit-${model.id}`}
            label="Üst sınır ($)"
            hint={
              chosen.isShort
                ? "Bu sınırla sınav bütün soruları sormadan durabilir."
                : "Sınav bu tutarı aşmaz."
            }
            inputMode="decimal"
            value={chosen.limit}
            disabled={disabled}
            onChange={(event) => onLimit(event.target.value)}
            error={chosen.limitError}
          />
          <div aria-live="polite" className="sm:col-span-2">
            <Estimate estimate={chosen.estimate} isFake={isFake(model)} onRetry={onRetry} />
          </div>
        </div>
      )}
      {sent && (
        <div role="alert" className="pl-6">
          {"id" in sent ? (
            <p>
              Sınav başladı.{" "}
              <Link href={`${EVALS_HREF}/${sent.id}`} className="underline">
                Sınavı aç
              </Link>
            </p>
          ) : (
            <FailureText failure={sent} inNewTab />
          )}
        </div>
      )}
    </li>
  );
}

type EstimateProps = { estimate: Chosen["estimate"]; isFake: boolean; onRetry: () => void };

function Estimate({ estimate, isFake, onRetry }: EstimateProps) {
  if (estimate === "failed") {
    return (
      <p className="flex flex-wrap items-center gap-2">
        Tahmini tutar alınamadı. Üst sınırı kendin yazabilirsin.
        <Button type="button" variant="outline" size="sm" onClick={onRetry}>
          Yeniden dene
        </Button>
      </p>
    );
  }
  if (typeof estimate !== "object") return <p>Tahmini tutar hesaplanıyor…</p>;
  return (
    <p>
      Tahmini tutar {roundedUsdText(estimate.estimated_cost, 2)}
      {isFake && " (sahte model, gerçek para değil)"}.{" "}
      <span className="text-muted-foreground">
        {estimate.basis === "rough"
          ? "Bu ayarla biten sınav olmadığı için kaba bir tahmin."
          : "Aynı ayarla biten son sınavdan hesaplandı."}
      </span>
    </p>
  );
}
