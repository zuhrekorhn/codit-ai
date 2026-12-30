"use client";
// Misafir ayarlarının "Değiştir" düğmesi ve penceresi.
import { useRef, useState } from "react";

import type { TrialSettings } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { rangeOf } from "@/lib/count-form";
import {
  readTrialForm,
  readTrialSettings,
  saveTrialSettings,
  TRIAL_FIELDS,
} from "@/lib/trial-settings";

import { type FieldErrors, OperationDialog } from "./operation-dialog";
import { TextField } from "./text-field";

export function EditTrialSettings() {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isReading, setIsReading] = useState(false);
  const [hasFailed, setHasFailed] = useState(false);
  // Doluysa pencere açıktır.
  const [current, setCurrent] = useState<TrialSettings | null>(null);

  // Dört değer birlikte gönderilir. Sayfa uzun süredir açıksa eski bir değer geri yazılmasın diye
  // ayar pencere açılırken yeniden okunur.
  async function open() {
    if (isReading) return;
    setIsReading(true);
    const settings = await readTrialSettings();
    setIsReading(false);
    setHasFailed(settings === null);
    setCurrent(settings);
  }

  return (
    <>
      <div className="flex flex-col items-end gap-1">
        <Button
          ref={openerRef}
          variant="outline"
          aria-disabled={isReading}
          onClick={() => void open()}
        >
          {isReading ? "Okunuyor…" : "Misafir ayarını değiştir"}
        </Button>
        <p role="alert" className="text-destructive empty:hidden">
          {hasFailed && "Ayar okunamadı. Yeniden dene."}
        </p>
      </div>
      {current && (
        <OperationDialog
          title="Misafir ayarını değiştir"
          description="Yeni değerler hemen geçerli olur, başlamış cevap yarıda kesilmez."
          submitText="Kaydet"
          read={readTrialForm}
          send={saveTrialSettings}
          onClose={() => setCurrent(null)}
          returnFocus={() => openerRef.current}
        >
          {(errors) => <Fields current={current} errors={errors} />}
        </OperationDialog>
      )}
    </>
  );
}

function Fields({ current, errors }: { current: TrialSettings; errors: FieldErrors }) {
  const [isOpen, setIsOpen] = useState(current.is_open);
  return (
    <>
      <div className="flex flex-col gap-1.5 text-sm">
        <label className="flex items-center gap-2 font-medium">
          <input
            type="checkbox"
            name="is_open"
            checked={isOpen}
            onChange={(event) => setIsOpen(event.currentTarget.checked)}
            aria-describedby="is_open-aciklama"
            className="size-4 accent-primary"
          />
          Üye olmadan mesaj yazılabilsin
        </label>
        <p id="is_open-aciklama" className="text-muted-foreground">
          Sitede bot denetiminin (Turnstile) anahtarı yoksa açık olsa da ziyaretçi giriş sayfasını
          görür.
        </p>
      </div>
      {TRIAL_FIELDS.map(({ name, label, max }) => (
        <TextField
          key={name}
          name={name}
          label={label}
          hint={`${rangeOf(1, max)}.`}
          inputMode="numeric"
          // Kapalıyken de gönderilir, yeniden açılınca aynı sınırlarla sürer.
          readOnly={!isOpen}
          defaultValue={current[name].toLocaleString("tr")}
          error={errors[name]}
        />
      ))}
      <div role="status" className="text-sm text-warning empty:hidden">
        {current.is_open && !isOpen && (
          <p>
            O sırada yazan misafir sonraki mesajında üyelik penceresini görür. Üye olursa sohbeti
            hesabına geçer.
          </p>
        )}
      </div>
    </>
  );
}
