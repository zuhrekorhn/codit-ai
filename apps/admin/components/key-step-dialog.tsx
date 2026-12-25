// Anahtarı kapatma, açma ve silme penceresi. Kapanacak model varsa önce onları yazar, bir daha sorar.
import { useState } from "react";

import type { AdminModel, SavedProviderKey } from "@codit/api-client";

import type { KeyProvider } from "@/lib/provider-key";
import { changeKey, type KeyStep } from "@/lib/saved-keys";

import { OperationDialog, type Outcome } from "./operation-dialog";

const TEXT: Record<KeyStep, { title: string; description: string; button: string }> = {
  close: {
    title: "kapatılsın mı?",
    description: "Anahtar silinmez, yalnızca kullanılmaz. Sonra yeniden açabilirsin.",
    button: "Kapat",
  },
  open: {
    title: "açılsın mı?",
    description: "Anahtar sonraki mesajlarda yeniden kullanılır.",
    button: "Aç",
  },
  remove: {
    title: "silinsin mi?",
    description:
      "Silinen anahtar geri alınamaz, yeniden eklemek için baştan girmen gerekir. Harcama kayıtları silinmez.",
    button: "Sil",
  },
};

type Props = {
  provider: KeyProvider;
  saved: SavedProviderKey;
  step: KeyStep;
  models: AdminModel[];
  onClose: () => void;
  returnFocus: (isDone: boolean) => HTMLElement | null;
};

export function KeyStepDialog({ provider, saved, step, models, ...shared }: Props) {
  // Başka açık anahtarı olmayan modeller. Servis bunları işlemi yapmadan önce söyler.
  const [closing, setClosing] = useState<string[]>([]);
  const { title, description, button } = TEXT[step];

  async function send(closeModels: boolean): Promise<Outcome> {
    const result = await changeKey(provider, saved, step, closeModels, models);
    if (!("closing" in result)) return result;
    setClosing(result.closing);
    return { errors: {} };
  }

  return (
    <OperationDialog
      {...shared}
      title={`${saved.name} ${title}`}
      description={description}
      submitText={
        closing.length > 0 ? `Modelleri kapat ve ${button.toLocaleLowerCase("tr")}` : button
      }
      isDestructive={step !== "open"}
      read={() => ({ request: closing.length > 0 })}
      send={send}
    >
      {() => (
        <div role="alert" className="text-sm empty:hidden">
          {closing.length > 0 && (
            <>
              <p>Bu modelleri açan başka anahtar yok. Devam edersen kullanıcılara kapanırlar:</p>
              <ul className="list-disc pl-5">
                {closing.map((id) => (
                  <li key={id}>{models.find((model) => model.id === id)?.display_name ?? id}</li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </OperationDialog>
  );
}
