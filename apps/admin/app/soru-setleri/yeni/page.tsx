// Yeni sınav başlatma sayfası.
import { Entrance } from "@/app/entrance";
import { LoadFailed } from "@/components/load-failed";
import { NewEval } from "@/components/new-eval";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadEvalSets } from "@/lib/eval-runs";
import { EVALS_HREF } from "@/lib/eval-text";
import { acceptedEfforts } from "@/lib/known-model-form";
import { loadKnownModelsQuickly } from "@/lib/known-models";
import type { LoadFailure } from "@/lib/load-failure";
import { loadModels } from "@/lib/models";
import { loadPrompts } from "@/lib/system-prompts";

const TITLE = "Yeni sınav";

export default async function Page() {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const [sets, models, prompts, known] = await Promise.all([
    loadEvalSets(admin.client),
    loadModels(admin.client),
    loadPrompts(admin.client),
    loadKnownModelsQuickly(admin.client),
  ]);
  const failed = (status: LoadFailure) => (
    <LoadFailed
      current={EVALS_HREF}
      status={status}
      title={TITLE}
      retryHref={`${EVALS_HREF}/yeni`}
    />
  );
  if (sets.status !== "ready") return failed(sets.status);
  if (models.status !== "ready") return failed(models.status);
  if (prompts.status !== "ready") return failed(prompts.status);
  const live = prompts.prompts.find(({ is_live: isLive }) => isLive);
  if (!live || sets.sets.length === 0) return failed("unavailable");
  const usable = models.models.filter(
    ({ kind, status }) => kind === "text" && status !== "inactive",
  );
  return (
    <Panel
      current={EVALS_HREF}
      back={{ href: EVALS_HREF, name: "Model test merkezi" }}
      title={TITLE}
      description="Sorular arka planda sorulur, sayfayı kapatabilirsin. Sınav gerçek modelde ücretlidir, kullanıcıların kredisine dokunmaz."
    >
      <NewEval
        sets={sets.sets}
        models={usable}
        accepted={Object.fromEntries(
          usable.map((model) => [model.id, acceptedEfforts(model, known)]),
        )}
        versions={prompts.prompts.map(({ version }) => version)}
        live={live.version}
        budget={sets.budget}
      />
    </Panel>
  );
}
