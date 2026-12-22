// Soru seti sınavları: hangi model, hangi ayarla, kaç soruyu doğru yaptı ve ne tuttu.
import { Plus } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";

import { Button } from "@codit/ui/components/button";

import { Entrance } from "@/app/entrance";
import { AutoRefresh } from "@/components/auto-refresh";
import { EvalBudget } from "@/components/eval-budget";
import { EvalRunList } from "@/components/eval-run-list";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { addressOf } from "@/lib/address";
import { loadAdmin } from "@/lib/admin";
import { loadEvalRuns } from "@/lib/eval-runs";
import { EVALS_HREF, isActive } from "@/lib/eval-text";
import { isFake } from "@/lib/model-text";
import { loadModels } from "@/lib/models";

const TITLE = "Model test merkezi";

export default async function Page({ searchParams }: PageProps<"/soru-setleri">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { imlec } = await searchParams;
  const cursor = typeof imlec === "string" ? imlec : undefined;
  const [loaded, loadedModels] = await Promise.all([
    loadEvalRuns(admin.client, cursor),
    loadModels(admin.client),
  ]);
  if (loaded.status === "bad-cursor") redirect(EVALS_HREF);
  if (loaded.status !== "ready") {
    return (
      <LoadFailed
        current={EVALS_HREF}
        status={loaded.status}
        title={TITLE}
        retryHref={EVALS_HREF}
      />
    );
  }
  // Model adları okunamazsa sınavlar yine görünür, adın yerinde kimlik yazar.
  const models = loadedModels.status === "ready" ? loadedModels.models : [];
  const { runs, budget, nextCursor } = loaded;
  return (
    <Panel
      current={EVALS_HREF}
      title={TITLE}
      description="Aynı sorular farklı modellere ya da ayarlara sorulur, sonuçları burada durur."
      actions={
        <Button asChild>
          <Link href={`${EVALS_HREF}/yeni`}>
            <Plus aria-hidden />
            Yeni sınav
          </Link>
        </Button>
      }
    >
      {runs.some(isActive) && <AutoRefresh />}
      <EvalBudget budget={budget} />
      {runs.length > 0 ? (
        <EvalRunList
          runs={runs}
          names={new Map(models.map(({ id, display_name: name }) => [id, name]))}
          fakes={new Set(models.filter(isFake).map(({ id }) => id))}
        />
      ) : (
        <p>Henüz sınav yok.</p>
      )}
      <nav aria-label="Sayfalar" className="flex gap-2 empty:hidden">
        {cursor && (
          <Button asChild variant="outline">
            <Link href={EVALS_HREF}>En yeni sınavlar</Link>
          </Button>
        )}
        {nextCursor && (
          <Button asChild variant="outline">
            <Link href={addressOf(EVALS_HREF, { imlec: nextCursor })}>Daha eski sınavlar</Link>
          </Button>
        )}
      </nav>
    </Panel>
  );
}
