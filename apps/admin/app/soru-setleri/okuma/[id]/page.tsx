// İki sınavın cevaplarını model adı gizliyken okuma sayfası.
import Link from "next/link";
import { notFound } from "next/navigation";

import { Alert } from "@codit/ui/components/alert";

import { Entrance } from "@/app/entrance";
import { EvalReading } from "@/components/eval-reading";
import { LoadFailed } from "@/components/load-failed";
import { Panel } from "@/components/panel";
import { loadAdmin } from "@/lib/admin";
import { loadEvalReading } from "@/lib/eval-runs";
import { compareHref, EVALS_HREF, READING_HREF } from "@/lib/eval-text";

const TITLE = "Cevapları oku";

export default async function Page({ params }: PageProps<"/soru-setleri/okuma/[id]">) {
  const admin = await loadAdmin();
  if (admin.access !== "ready") return <Entrance access={admin.access} />;

  const { id } = await params;
  const loaded = await loadEvalReading(admin.client, id);
  if (loaded.status === "missing") notFound();
  if (loaded.status !== "ready" && loaded.status !== "set-changed") {
    return (
      <LoadFailed
        current={EVALS_HREF}
        status={loaded.status}
        title={TITLE}
        retryHref={`${READING_HREF}/${encodeURIComponent(id)}`}
      />
    );
  }
  // null: setin dosyası değişti.
  const reading = loaded.status === "ready" ? loaded.reading : null;
  return (
    <Panel
      current={EVALS_HREF}
      back={{ href: EVALS_HREF, name: "Model test merkezi" }}
      title={TITLE}
      description="Hangi cevabın hangi modelden geldiği okuma bitene kadar gizlidir. A ve B her soruda yer değiştirebilir."
    >
      {reading === null ? (
        <Alert>Setin dosyası bu sınavlardan sonra değişti, okuma sürdürülemez.</Alert>
      ) : reading.finished_at === null ? (
        <EvalReading reading={reading} />
      ) : (
        <p className="text-sm">
          Bu okuma bitti, kararlar artık değişmez.{" "}
          {reading.compared_runs && (
            <Link
              href={compareHref(
                reading.compared_runs.baseline_run_id,
                reading.compared_runs.challenger_run_id,
              )}
              className="underline underline-offset-2"
            >
              Sonucu gör
            </Link>
          )}
        </p>
      )}
    </Panel>
  );
}
