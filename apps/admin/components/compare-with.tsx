// Sınavın sayfasından başka bir sınavla karşılaştırmaya giden form.
import type { EvalRun } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { COMPARE_HREF, runLabel } from "@/lib/eval-text";
import { timeText } from "@/lib/time-text";

import { Card } from "./card";
import { SelectField } from "./text-field";

type Props = { run: EvalRun; others: EvalRun[]; names: Map<string, string> };

export function CompareWith({ run, others, names }: Props) {
  return (
    <Card
      title="Karşılaştır"
      note="Bu sınav aday, seçtiğin sınav bugünkü seçenek sayılır. Aday yeterince önde değilse bugünkü seçenek kalır."
    >
      {others.length === 0 ? (
        <p>Aynı setle biten başka sınav yok.</p>
      ) : (
        <form action={COMPARE_HREF} className="flex flex-wrap items-end gap-3">
          <input type="hidden" name="aday" value={run.id} />
          <div className="min-w-0 flex-1 basis-64">
            <SelectField name="mevcut" label="Bugünkü seçenek">
              {others.map((other) => (
                <option key={other.id} value={other.id}>
                  {runLabel(other, names.get(other.model_id))} ({timeText(other.created_at)})
                </option>
              ))}
            </SelectField>
          </div>
          <Button type="submit" variant="outline">
            Karşılaştır
          </Button>
        </form>
      )}
    </Card>
  );
}
