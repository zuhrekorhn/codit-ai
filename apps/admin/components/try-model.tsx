// "Dene" düğmesi ve sonucu. Modele kısa, sabit bir mesaj gider.
import { Button } from "@codit/ui/components/button";

import { type Tried, tryModel } from "@/lib/try-model";

import { FailureText } from "./failure";

const SECONDS = new Intl.NumberFormat("tr", { maximumFractionDigits: 1 });

// null: bu sayfada henüz denenmedi.
export type Attempt = Tried | "running" | null;

type Props = { modelId: string; attempt: Attempt; onAttempt: (attempt: Attempt) => void };

export function TryModel({ modelId, attempt, onAttempt }: Props) {
  const isTrying = attempt === "running";

  async function start() {
    if (isTrying) return;
    onAttempt("running");
    onAttempt(await tryModel(modelId));
  }

  return (
    <section aria-labelledby="dene" className="flex flex-col items-start gap-3">
      <h2 id="dene" className="text-lg font-semibold">
        Modeli dene
      </h2>
      <p className="text-sm text-muted-foreground">
        Modele kısa bir mesaj gider ve en fazla 20 saniye beklenir. Gerçek modelde her deneme
        ücretlidir.
      </p>
      {/* disabled yazılsaydı klavyeyle basan kullanıcının odağı kaybolurdu. */}
      <Button
        aria-disabled={isTrying}
        className="aria-disabled:opacity-50"
        onClick={() => void start()}
      >
        {isTrying ? "Deneniyor…" : "Dene"}
      </Button>
      {/* Ekran okuyucu sonucu kendiliğinden okusun diye kutu baştan sayfada durur. */}
      <div role="status" className="text-sm wrap-anywhere">
        {attempt && !isTrying && <Result tried={attempt} />}
      </div>
    </section>
  );
}

function Result({ tried }: { tried: Tried }) {
  if (!tried.ok) return <FailureText failure={tried} />;
  const seconds = SECONDS.format(tried.latencyMs / 1000);
  if (!tried.answer.trim()) return <p>Model {seconds} saniyede bağlandı ama metin yazmadı.</p>;
  return (
    <>
      <p>Model {seconds} saniyede cevap verdi.</p>
      <blockquote className="mt-2 border-l-2 pl-3 whitespace-pre-wrap">{tried.answer}</blockquote>
    </>
  );
}
