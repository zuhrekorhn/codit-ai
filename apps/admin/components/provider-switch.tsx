"use client";

// Sağlayıcının modellerini birlikte kapatan ve birlikte kapatılanları açan düğmeler.
import { useRef, useState } from "react";

import type { AdminModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import type { StatusChange } from "@/lib/change-status";
import { PROVIDER_TEXT } from "@/lib/model-text";
import type { Provider } from "@/lib/providers";
import { switchProvider } from "@/lib/switch-provider";

import { OperationDialog } from "./operation-dialog";

const TEXT = {
  activate: { opener: "Birlikte kapatılanları aç", button: "Aç" },
  deactivate: { opener: "Bütün modelleri kapat", button: "Kapat" },
};

type Props = { provider: Provider; models: AdminModel[] };

export function ProviderSwitch({ provider, models }: Props) {
  // Basılan düğme işlemden sonra kaybolabilir, klavye o zaman düğmelerin yerine gider.
  const groupRef = useRef<HTMLDivElement>(null);
  const openerRef = useRef<HTMLButtonElement>(null);
  const [asking, setAsking] = useState<StatusChange | null>(null);

  const targets = {
    activate: models.filter((model) => model.closed_with_provider),
    deactivate: models.filter(({ status }) => status === "active"),
  };
  const descriptions = {
    activate: `${targets.activate.length} model kullanıcılara hemen açılır. Tek başına kapattığın modeller kapalı kalır.`,
    deactivate: `${targets.deactivate.length} aktif model artık seçilemez. O an yazılan cevaplar yarıda kesilmez. Model denemeleri ve soru setleri çalışmaya devam eder. Modelleri sonra birlikte açabilirsin.`,
  };

  return (
    <div ref={groupRef} tabIndex={-1} className="flex flex-wrap gap-2 outline-none">
      {(["activate", "deactivate"] as const).map(
        (change) =>
          targets[change].length > 0 && (
            <Button
              key={change}
              variant={change === "activate" ? "default" : "outline"}
              onClick={(event) => {
                openerRef.current = event.currentTarget;
                setAsking(change);
              }}
            >
              {TEXT[change].opener}
            </Button>
          ),
      )}
      {asking && (
        <OperationDialog
          title={`${PROVIDER_TEXT[provider]} modelleri ${asking === "activate" ? "açılsın" : "kapatılsın"} mı?`}
          description={descriptions[asking]}
          submitText={TEXT[asking].button}
          isDestructive={asking === "deactivate"}
          read={() => ({ request: asking })}
          send={(change) => switchProvider(provider, change, models)}
          onClose={() => setAsking(null)}
          returnFocus={(isDone) => (isDone ? groupRef.current : openerRef.current)}
        >
          {() => (
            <ul className="list-disc pl-5 text-sm">
              {targets[asking].map((model) => (
                <li key={model.id}>{model.display_name}</li>
              ))}
            </ul>
          )}
        </OperationDialog>
      )}
    </div>
  );
}
