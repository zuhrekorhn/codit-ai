// Modeli açma ve kapama düğmeleri, onay penceresi.
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import type { AdminModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";
import { Dialog, DialogClose, DialogContent } from "@codit/ui/components/dialog";

import { changeStatus, inUseText, type StatusChange } from "@/lib/change-status";
import type { Failure } from "@/lib/failure";
import { priceText } from "@/lib/price-text";

import { FailureText } from "./failure";
import { Field } from "./field";

const TEXT = {
  activate: { opener: "Modeli aç", button: "Aç", done: "Model açıldı." },
  deactivate: { opener: "Modeli kapat", button: "Kapat", done: "Model kapatıldı." },
};

// Yeni eklenmiş bir model hiç açılmadan da kapatılabilir.
const CHANGES: Record<AdminModel["status"], StatusChange[]> = {
  test: ["activate", "deactivate"],
  active: ["deactivate"],
  inactive: ["activate"],
};

type Props = { model: AdminModel; lastTry: string };

export function ModelStatus({ model, lastTry }: Props) {
  const router = useRouter();
  const firstButton = useRef<HTMLButtonElement>(null);
  const [asking, setAsking] = useState<StatusChange | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [done, setDone] = useState("");

  const isInUse = model.used_in_rules.length > 0;
  const changes = CHANGES[model.status].filter((change) => !isInUse || change === "activate");

  function ask(change: StatusChange) {
    setFailure(null);
    setDone("");
    setAsking(change);
  }

  async function confirm(change: StatusChange) {
    if (isSaving) return;
    setIsSaving(true);
    setFailure(null);
    const failed = await changeStatus(model.id, change);
    setIsSaving(false);
    if (failed) return setFailure(failed);
    setAsking(null);
    setDone(TEXT[change].done);
    // Sayfadaki durum ve tarihler servisten yeniden okunur.
    router.refresh();
  }

  return (
    <section aria-labelledby="durum" className="flex flex-col items-start gap-3">
      <h2 id="durum" className="text-lg font-semibold">
        Aç ya da kapat
      </h2>
      {isInUse && <p className="text-sm">{inUseText(model.used_in_rules)}</p>}
      <div className="flex flex-wrap gap-2">
        {/* key sıra numarası: model açılınca ilk düğme "kapat"a dönüşür, klavye onda kalır. */}
        {changes.map((change, index) => (
          <Button
            key={index}
            ref={index === 0 ? firstButton : undefined}
            variant="outline"
            onClick={() => ask(change)}
          >
            {TEXT[change].opener}
          </Button>
        ))}
      </div>
      <p role="status" className="text-sm">
        {done}
      </p>
      <Dialog open={asking !== null} onOpenChange={() => !isSaving && setAsking(null)}>
        {asking && (
          <DialogContent
            role="alertdialog"
            title={asking === "activate" ? "Model açılsın mı?" : "Model kapatılsın mı?"}
            description={
              asking === "activate"
                ? `"${model.display_name}" kullanıcılara hemen açılır.`
                : `"${model.display_name}" artık seçilemez. O an yazılan cevaplar yarıda kesilmez. Modeli sonra yeniden açabilirsin.`
            }
            onCloseAutoFocus={(event) => {
              event.preventDefault();
              firstButton.current?.focus();
            }}
          >
            {asking === "activate" && (
              <dl className="grid gap-3 text-sm">
                <Field name="Fiyat">{priceText(model.current_price)}</Field>
                <Field name="Son deneme">{lastTry}</Field>
              </dl>
            )}
            {failure && (
              <div role="alert" className="text-sm">
                <FailureText failure={failure} />
              </div>
            )}
            <div className="flex justify-end gap-2">
              <DialogClose asChild>
                <Button variant="outline">Vazgeç</Button>
              </DialogClose>
              <Button
                variant={asking === "deactivate" ? "destructive" : "default"}
                aria-disabled={isSaving}
                className="aria-disabled:opacity-50"
                onClick={() => void confirm(asking)}
              >
                {TEXT[asking].button}
              </Button>
            </div>
          </DialogContent>
        )}
      </Dialog>
    </section>
  );
}
