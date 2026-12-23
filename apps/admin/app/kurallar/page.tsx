// Yönlendirme kuralları: hangi soruyu hangi modelin cevaplayacağı.
import type { AdminModel, RoutingRule } from "@codit/api-client";

import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { RuleCard } from "@/components/rule-card";
import { loadAdmin } from "@/lib/admin";
import type { LoadFailure } from "@/lib/load-failure";
import { loadModels } from "@/lib/models";
import { IMAGE_RULE, RULE_ORDER } from "@/lib/rule-text";
import { loadRules } from "@/lib/rules";

const TITLE = "Yönlendirme kuralları";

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
      description="Kullanıcı modeli kendisi seçmediğinde soruyu hangi modelin cevaplayacağına bu kurallar karar verir. Tür kuralları üyelerin sorularında geçerlidir, sohbet bir türün modeline geçince o modelde kalır."
    >
      <div className="flex max-w-3xl flex-col gap-4">
        {inOrder(loadedRules.rules).map((rule) => (
          <RuleCard
            key={rule.task_type}
            rule={rule}
            models={choicesFor(rule.task_type, loadedModels.models)}
          />
        ))}
      </div>
    </Panel>
  );
}

function Failed({ status }: { status: LoadFailure }) {
  return <LoadFailed current="/kurallar" status={status} title={TITLE} retryHref="/kurallar" />;
}

// Açılmamış kuralların da kartları görünür, yönetici ilk modeli oradan seçer. Panelin tanımadığı
// türler en sonda durur.
function inOrder(rules: RoutingRule[]) {
  const known = RULE_ORDER.map(
    (task_type) =>
      rules.find((rule) => rule.task_type === task_type) ?? {
        task_type,
        primary_model_id: null,
        fallback_model_id: null,
      },
  );
  return [...known, ...rules.filter(({ task_type }) => !RULE_ORDER.includes(task_type))];
}

// Kurala yalnızca aktif modeller yazılabilir. Görselin kuralında görsel, öbür kurallarda metin modeli.
function choicesFor(taskType: string, models: AdminModel[]) {
  const kind = taskType === IMAGE_RULE ? "image" : "text";
  return models.filter((model) => model.status === "active" && model.kind === kind);
}
