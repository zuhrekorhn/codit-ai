// "Dene" düğmesi ve sonucu. Modele kısa, sabit bir mesaj gider.
import { Button } from "@codit/ui/components/button";

import { type Tried, tryModel } from "@/lib/try-model";

import { FailureText } from "./failure";

const SECONDS = new Intl.NumberFormat("tr", { maximumFractionDigits: 1 });

// null: bu sayfada henüz denenmedi.
export type Attempt = Tried | "running" | null;

type ButtonProps = { modelId: string; attempt: Attempt; onAttempt: (attempt: Attempt) => void };

export function TryButton({ modelId, attempt, onAttempt }: ButtonProps) {
  const isTrying = attempt === "running";

  async function start() {
    if (isTrying) return;
    onAttempt("running");
    onAttempt(await tryModel(modelId));
  }

  return (
    // disabled yazılsaydı klavyeyle basan kullanıcının odağı kaybolurdu.
    <Button
      variant="outline"
      title="Modele kısa bir mesaj gider. Gerçek modelde her deneme ücretlidir."
      aria-disabled={isTrying}
      className="min-w-26 aria-disabled:opacity-50"
      onClick={() => void start()}
    >
      {isTrying ? "Deneniyor…" : "Dene"}
    </Button>
  );
}

export function TryResult({ attempt: tried }: { attempt: Tried | "running" }) {
  if (tried === "running") {
    return <p>Modele kısa bir mesaj gitti, cevabı bekleniyor. En fazla 20 saniye sürer.</p>;
  }
  return (
    <>
      {tried.ok ? <Answer {...tried} /> : <FailureText failure={tried} />}
      {tried.spending && <p className="mt-2 text-muted-foreground">{tried.spending}</p>}
    </>
  );
}

function Answer({ answer, latencyMs }: { answer: string; latencyMs: number }) {
  const seconds = SECONDS.format(latencyMs / 1000);
  if (!answer.trim()) return <p>Model {seconds} saniyede bağlandı ama metin yazmadı.</p>;
  return (
    <>
      <p>Model {seconds} saniyede cevap verdi.</p>
      <blockquote className="mt-2 border-l-2 pl-3 whitespace-pre-wrap">{answer}</blockquote>
    </>
  );
}
