// Soru setlerinin bu ayki harcaması. Süren sınavların ayrılan payı da sınırdan yer kaplar.
import type { EvalBudget as Budget } from "@codit/api-client";

import { shortUsdText } from "@/lib/usage-text";

import { Card } from "./card";
import { Field } from "./field";

export function EvalBudget({ budget }: { budget: Budget }) {
  const left = Math.max(0, budget.monthly_limit - budget.spent_this_month - budget.reserved);
  return (
    <Card title="Bu ayın harcaması">
      <dl className="grid gap-4 sm:grid-cols-3">
        <Field name="Harcanan">
          {shortUsdText(budget.spent_this_month)}
          {budget.reserved > 0 && `, süren sınavlara ayrılan ${shortUsdText(budget.reserved)}`}
        </Field>
        <Field name="Aylık sınırdan kalan">
          {shortUsdText(left)} / {shortUsdText(budget.monthly_limit)}
        </Field>
        <Field name="Bir sınavın sınırı">{shortUsdText(budget.run_limit)}</Field>
      </dl>
    </Card>
  );
}
