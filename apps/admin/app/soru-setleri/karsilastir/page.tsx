// İki sınavın karşılaştırması ve kuralın kararı.
import Link from "next/link";
import { redirect } from "next/navigation";

import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { EvalDifferences } from "@/components/eval-differences";
import { EvalStandings } from "@/components/eval-standings";
import { EvalVerdict } from "@/components/eval-verdict";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadComparison, loadEvalAnswers } from "@/lib/eval-runs";
import { compareHref, EVALS_HREF, runLabel } from "@/lib/eval-text";
import { loadModels } from "@/lib/models";

const TITLE = "Karşılaştırma";
const BACK = { href: EVALS_HREF, name: "Model test merkezi" };

export default async function Page({ searchParams }: PageProps<"/soru-setleri/karsilastir">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { mevcut, aday } = await searchParams;
  if (typeof mevcut !== "string" || typeof aday !== "string") redirect(EVALS_HREF);
  const [loaded, loadedModels, first, second] = await Promise.all([
    loadComparison(admin.client, mevcut, aday),
    loadModels(admin.client),
    loadEvalAnswers(admin.client, mevcut),
    loadEvalAnswers(admin.client, aday),
  ]);
  if (loaded.status === "forbidden" || loaded.status === "unavailable") {
    return (
      <LoadFailed
        current={EVALS_HREF}
        status={loaded.status}
        title={TITLE}
        retryHref={compareHref(mevcut, aday)}
      />
    );
  }
  if (!("comparison" in loaded)) {
    return (
      <Panel current={EVALS_HREF} back={BACK} title={TITLE}>
        {loaded.status === "reversed" ? (
          <p className="text-sm">
            Bu iki sınavın okuması ters rollerle açılmış.{" "}
            <Link href={compareHref(aday, mevcut)} className="underline underline-offset-2">
              O karşılaştırmayı aç
            </Link>
          </p>
        ) : (
          <Alert>
            {loaded.status === "set-changed"
              ? "Setin dosyası bu sınavlardan sonra değişti, ikisi karşılaştırılamaz."
              : "Bu iki sınav karşılaştırılamaz. Aynı setin iki farklı sınavını seç."}
          </Alert>
        )}
      </Panel>
    );
  }
  const { comparison } = loaded;
  const models = loadedModels.status === "ready" ? loadedModels.models : [];
  const nameOf = ({ run }: typeof comparison.baseline) =>
    runLabel(run, models.find(({ id }) => id === run.model_id)?.display_name);
  const shared = {
    comparison,
    baselineName: nameOf(comparison.baseline),
    challengerName: nameOf(comparison.challenger),
  };
  // Bütün cevapları okunan sette sonucu farklı soru çıkmaz.
  const hasScored = (comparison.baseline.run.scored?.question_count ?? 0) > 0;
  const areAnswersReady = first.status === "ready" && second.status === "ready";
  return (
    <Panel
      current={EVALS_HREF}
      back={BACK}
      title={TITLE}
      description={`${comparison.eval_set} setinin iki sınavı.`}
    >
      <EvalVerdict {...shared} />
      <EvalStandings {...shared} />
      {hasScored && areAnswersReady && (
        <EvalDifferences baseline={first.answers} challenger={second.answers} />
      )}
      {hasScored && !areAnswersReady && (
        <Alert>Cevaplar şu an okunamıyor. Biraz sonra sayfayı yenile.</Alert>
      )}
    </Panel>
  );
}
