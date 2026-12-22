// Tek sınav: ayarları, sonucu ve cevapları.
import { notFound } from "next/navigation";

import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { AutoRefresh } from "@/components/auto-refresh";
import { CancelEval } from "@/components/cancel-eval";
import { Card } from "@/components/card";
import { CompareWith } from "@/components/compare-with";
import { EvalAnswers } from "@/components/eval-answers";
import { Field } from "@/components/field";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { Badge } from "@/components/status-badge";
import { loadAdmin } from "@/lib/admin";
import { loadComparable, loadEvalAnswers, loadEvalRun, type LoadedAnswers } from "@/lib/eval-runs";
import { EVALS_HREF, isActive, RESULTS, runStatus, scoreOf } from "@/lib/eval-text";
import { chosenIn } from "@/lib/list-filters";
import { effortText, isFake } from "@/lib/model-text";
import { loadModels } from "@/lib/models";
import { durationText } from "@/lib/request-text";
import { timeText } from "@/lib/time-text";
import { roundedUsdText, shortUsdText } from "@/lib/usage-text";

const BACK = { href: EVALS_HREF, name: "Model test merkezi" };

export default async function Page({ params, searchParams }: PageProps<"/soru-setleri/[id]">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { id } = await params;
  const { sonuc } = await searchParams;
  const href = `${EVALS_HREF}/${encodeURIComponent(id)}`;
  const [loaded, loadedModels] = await Promise.all([
    loadEvalRun(admin.client, id),
    loadModels(admin.client),
  ]);
  if (loaded.status === "missing") notFound();
  if (loaded.status !== "ready") {
    return (
      <LoadFailed current={EVALS_HREF} status={loaded.status} title="Sınav" retryHref={href} />
    );
  }
  const { run } = loaded;
  const isRunning = isActive(run);
  // Sayfa sınav sürerken sık yenilenir. Bütün cevaplar her seferinde okunmasın diye beklenir.
  const answers = isRunning ? null : await loadEvalAnswers(admin.client, id);
  const others = run.status === "completed" ? await loadComparable(admin.client, run) : null;
  const models = loadedModels.status === "ready" ? loadedModels.models : [];
  const model = models.find((item) => item.id === run.model_id);
  const { tone, name, detail } = runStatus(run);
  const { score, details } = scoreOf(run);
  return (
    <Panel
      current={EVALS_HREF}
      back={BACK}
      title={model?.display_name ?? run.model_id}
      badge={<Badge tone={tone}>{name}</Badge>}
      actions={isRunning && <CancelEval id={run.id} />}
    >
      {isRunning && <AutoRefresh />}
      <Card title="Sonuç" note={detail}>
        <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field name="Puan">
            {score}
            {details.map((text) => (
              <span key={text} className="block text-muted-foreground">
                {text}
              </span>
            ))}
          </Field>
          <Field name="İlk metnin gelme süresi">{durationText(run.median_first_text_ms)}</Field>
          <Field name="Tutar">
            {roundedUsdText(run.cost, 4)}, sınırı {shortUsdText(run.max_cost)}
            {model && isFake(model) && " (sahte model, gerçek para değil)"}
          </Field>
          <Field name="Set">{run.eval_set}</Field>
          <Field name="Ayarlar">
            Sistem promptu {run.system_prompt_version}, düşünme:{" "}
            {effortText(run.reasoning_effort as Parameters<typeof effortText>[0])}
          </Field>
          <Field name="Başladığı an">{timeText(run.started_at ?? run.created_at)}</Field>
        </dl>
      </Card>
      {others && (
        <CompareWith
          run={run}
          others={others}
          names={new Map(models.map((item) => [item.id, item.display_name]))}
        />
      )}
      {answers === null ? (
        <p className="text-sm">Cevaplar sınav bitince burada görünür.</p>
      ) : (
        <Answers loaded={answers} href={href} chosen={chosenIn(RESULTS, sonuc)?.key} />
      )}
    </Panel>
  );
}

type AnswersProps = { loaded: LoadedAnswers; href: string; chosen: string | undefined };

function Answers({ loaded, href, chosen }: AnswersProps) {
  if (loaded.status === "ready") {
    return <EvalAnswers answers={loaded.answers} href={href} chosen={chosen} />;
  }
  return (
    <Alert>
      {loaded.status === "set-changed"
        ? "Setin dosyası bu sınavdan sonra değişti. Cevapların hangi soruya ait olduğu bilinmediği için gösterilmiyor."
        : "Cevaplar şu an okunamıyor. Biraz sonra sayfayı yenile."}
    </Alert>
  );
}
