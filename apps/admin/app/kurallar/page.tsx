// Yönlendirme kuralları: hangi soruyu hangi modelin cevaplayacağı.
import type { AdminModel, RoutingRule } from "@codit/api-client";

import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { RuleCard } from "@/components/rule-card";
import { loadAdmin } from "@/lib/admin";
import type { LoadFailure } from "@/lib/load-failure";
import { loadModels } from "@/lib/models";
import { loadRules } from "@/lib/rules";

const TITLE = "Kurallar";

export default async function Page() {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const [loadedRules, loadedModels] = await Promise.all([
    loadRules(admin.client),
    loadModels(admin.client),
  ]);
  if (loadedRules.status !== "ready") return <Failed status={loadedRules.status} />;
  if (loadedModels.status !== "ready") return <Failed status={loadedModels.status} />;
  return (
    <Panel
      current="/kurallar"
      title={TITLE}
      description="Kullanıcı modeli kendisi seçmediğinde soruyu hangi modelin cevaplayacağına bu kurallar karar verir."
    >
      <div className="flex max-w-3xl flex-col gap-4">
        {loadedRules.rules.map((rule) => (
          <RuleCard
            key={rule.task_type}
            rule={rule}
            models={choicesFor(rule, loadedModels.models)}
          />
        ))}
      </div>
    </Panel>
  );
}

function Failed({ status }: { status: LoadFailure }) {
  return <LoadFailed current="/kurallar" status={status} title={TITLE} retryHref="/kurallar" />;
}

// Kurala yalnızca aktif ve aynı türde modeller yazılabilir.
function choicesFor(rule: RoutingRule, models: AdminModel[]) {
  const kind = models.find(({ id }) => id === rule.primary_model_id)?.kind;
  return models.filter((model) => model.status === "active" && model.kind === kind);
}
