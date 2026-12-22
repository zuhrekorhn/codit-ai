"use client";

// Sağlayıcı ekleme, anahtarını değiştirme ve sağlayıcıyı kaldırma düğmeleri.
import { Plus } from "lucide-react";
import { useRef, useState } from "react";

import type { AdminModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { PROVIDER_TEXT } from "@/lib/model-text";
import { type KeyProvider, readKey, removeKey, saveKey } from "@/lib/provider-key";

import { OperationDialog } from "./operation-dialog";
import { SelectField, TextField } from "./text-field";

// providers: anahtarı olmayanlar.
export function AddProvider({ providers }: { providers: KeyProvider[] }) {
  const groupRef = useRef<HTMLDivElement>(null);
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isOpen, setIsOpen] = useState(false);
  return (
    // Son sağlayıcı da eklenince düğme kaybolur, klavye o zaman düğmenin yerine gider.
    <div ref={groupRef} tabIndex={-1} className="outline-none">
      {providers.length > 0 && (
        <Button ref={openerRef} onClick={() => setIsOpen(true)}>
          <Plus aria-hidden />
          Sağlayıcı ekle
        </Button>
      )}
      {isOpen && (
        <OperationDialog
          title="Sağlayıcı ekle"
          description="Anahtar kaydedilmeden önce sağlayıcıda ücretsiz bir istekle denenir. Şifreli saklanır ve bir daha gösterilmez."
          submitText="Dene ve kaydet"
          read={readKey}
          send={saveKey}
          onClose={() => setIsOpen(false)}
          returnFocus={(isDone) => (isDone ? groupRef.current : openerRef.current)}
        >
          {(errors) => (
            <>
              <SelectField name="provider" label="Sağlayıcı">
                {providers.map((provider) => (
                  <option key={provider} value={provider}>
                    {PROVIDER_TEXT[provider]}
                  </option>
                ))}
              </SelectField>
              <KeyField error={errors.api_key} />
            </>
          )}
        </OperationDialog>
      )}
    </div>
  );
}

type KeyProps = { provider: KeyProvider; isConnected: boolean; models: AdminModel[] };

export function ProviderKey({ provider, isConnected, models }: KeyProps) {
  const groupRef = useRef<HTMLDivElement>(null);
  const openerRef = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState<"key" | "remove" | null>(null);
  const name = PROVIDER_TEXT[provider];
  const active = models.filter(({ status }) => status === "active");
  const shared = {
    onClose: () => setOpen(null),
    returnFocus: (isDone: boolean) => (isDone ? groupRef.current : openerRef.current),
  };
  const opener = (text: string, target: "key" | "remove") => (
    <Button
      variant={isConnected ? "outline" : "default"}
      onClick={(event) => {
        openerRef.current = event.currentTarget;
        setOpen(target);
      }}
    >
      {text}
    </Button>
  );
  return (
    <div ref={groupRef} tabIndex={-1} className="flex flex-wrap gap-2 outline-none">
      {opener(isConnected ? "Anahtarı değiştir" : "Anahtar ekle", "key")}
      {isConnected && opener("Sağlayıcıyı kaldır", "remove")}
      {open === "key" && (
        <OperationDialog
          {...shared}
          title={`${name} anahtarı`}
          description={
            isConnected
              ? "Yeni anahtar önce ücretsiz bir istekle denenir. Kabul edilmezse bugünkü anahtar kullanılmaya devam eder."
              : "Anahtar önce ücretsiz bir istekle denenir. Şifreli saklanır ve bir daha gösterilmez."
          }
          submitText="Dene ve kaydet"
          read={readKey}
          send={saveKey}
        >
          {(errors) => (
            <>
              <input type="hidden" name="provider" value={provider} />
              <KeyField error={errors.api_key} />
            </>
          )}
        </OperationDialog>
      )}
      {open === "remove" && (
        <OperationDialog
          {...shared}
          title={`${name} kaldırılsın mı?`}
          description={`${name} anahtarı silinir ve modelleri çalışmaz. Modeller, fiyatlar ve kullanım kayıtları silinmez. Yeniden eklemek için anahtarı tekrar girmen gerekir.`}
          submitText="Kaldır"
          isDestructive
          read={() => ({ request: provider })}
          send={(target) => removeKey(target, models)}
        >
          {() =>
            active.length > 0 && (
              <div className="text-sm">
                <p>Şu modeller kullanıcılara kapanır:</p>
                <ul className="list-disc pl-5">
                  {active.map((model) => (
                    <li key={model.id}>{model.display_name}</li>
                  ))}
                </ul>
              </div>
            )
          }
        </OperationDialog>
      )}
    </div>
  );
}

const KeyField = ({ error }: { error?: string }) => (
  <TextField
    name="api_key"
    label="API anahtarı"
    type="password"
    spellCheck={false}
    data-1p-ignore
    hint="Sağlayıcının kendi panelinden alınır."
    error={error}
  />
);
