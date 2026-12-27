// Hangi modelin hangi nedenle kaç şikâyet aldığı. En çok şikâyet alan üstte.
import type { ReportCount, ReportReason } from "@codit/api-client";

import { REPORT_REASONS } from "@/lib/reports";

import { Card } from "./card";
import { SimpleRow, SimpleTable } from "./simple-table";

type Props = { counts: ReportCount[]; names: Map<string, string> };

export function ReportCounts({ counts, names }: Props) {
  // Hiç seçilmemiş neden boş sütun açmaz.
  const reasons = (Object.keys(REPORT_REASONS) as ReportReason[]).filter((reason) =>
    counts.some((count) => count.reason === reason),
  );
  const models = [...new Set(counts.map(({ model_id: id }) => id))].map((id) => {
    const own = counts.filter((count) => count.model_id === id);
    return { id, own, total: own.reduce((sum, { count }) => sum + count, 0) };
  });
  models.sort((one, other) => other.total - one.total);
  return (
    <Card
      title="Modellere göre"
      note="Bakılan şikâyetler de sayılır. Silinen sohbetlerin şikâyeti sayıdan düşer."
    >
      <SimpleTable
        label="Modellere göre şikâyetler"
        heads={["Model", "Toplam", ...reasons.map((reason) => REPORT_REASONS[reason])]}
      >
        {models.map(({ id, own, total }) => (
          <SimpleRow
            key={id}
            name={id === null ? "Model belli değil" : (names.get(id) ?? id)}
            cells={[
              total,
              ...reasons.map((reason) => own.find((count) => count.reason === reason)?.count ?? 0),
            ]}
          />
        ))}
      </SimpleTable>
    </Card>
  );
}
