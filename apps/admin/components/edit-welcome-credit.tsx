"use client";
// Hoş geldin kredisinin "Değiştir" düğmesi ve penceresi.
import { useRef, useState } from "react";

import type { WelcomeCredit } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { costText, wholeCredits } from "@/lib/grant-credits";
import { CLOSED, readSetting, readWelcomeCredit, saveWelcomeCredit } from "@/lib/welcome-credit";

import { type FieldErrors, OperationDialog } from "./operation-dialog";
import { TextField } from "./text-field";

export function EditWelcomeCredit() {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isReading, setIsReading] = useState(false);
  const [hasFailed, setHasFailed] = useState(false);
  // Doluysa pencere açıktır.
  const [current, setCurrent] = useState<WelcomeCredit | null>(null);

  // Sayfa uzun süredir açıksa eski bir değer geri yazılmasın diye ayar yeniden okunur.
  async function open() {
    if (isReading) return;
    setIsReading(true);
    const setting = await readWelcomeCredit();
    setIsReading(false);
    setHasFailed(setting === null);
    setCurrent(setting);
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
          {isReading ? "Okunuyor…" : "Krediyi değiştir"}
        </Button>
        <p role="alert" className="text-destructive empty:hidden">
          {hasFailed && "Ayar okunamadı. Yeniden dene."}
        </p>
      </div>
      {current && (
        <OperationDialog
          title="Hoş geldin kredisini değiştir"
          description="Yalnızca bundan sonra gelen üyeleri etkiler. Verilmiş krediler geri alınmaz."
          submitText="Kaydet"
          read={readSetting}
          send={saveWelcomeCredit}
          onClose={() => setCurrent(null)}
          returnFocus={() => openerRef.current}
        >
          {(errors) => <Fields current={current} errors={errors} />}
        </OperationDialog>
      )}
    </>
  );
}

function Fields({ current, errors }: { current: WelcomeCredit; errors: FieldErrors }) {
  const [isEnabled, setIsEnabled] = useState(current.is_enabled);
  const [credits, setCredits] = useState<number | null>(current.amount_millicredits / 1000);
  return (
    <>
      <div className="flex flex-col gap-1.5 text-sm">
        <label className="flex items-center gap-2 font-medium">
          <input
            type="checkbox"
            name="is_enabled"
            checked={isEnabled}
            onChange={(event) => setIsEnabled(event.currentTarget.checked)}
            aria-describedby="is_enabled-aciklama"
            className="size-4 accent-primary"
          />
          Yeni üyeye hoş geldin kredisi ver
        </label>
        <p id="is_enabled-aciklama" className="text-muted-foreground">
          Kapalıyken gelen üyeye, sonradan açsan da kredi verilmez.
        </p>
      </div>
      <TextField
        name="credits"
        label="Kredi miktarı"
        hint={credits === null ? "1 ile 10.000 arasında bir tam sayı." : costText(credits)}
        inputMode="numeric"
        // Kapalıyken de gönderilir, yeniden açılınca aynı miktarla sürer.
        readOnly={!isEnabled}
        defaultValue={String(current.amount_millicredits / 1000)}
        onChange={(event) => setCredits(wholeCredits(event.target.value))}
        error={errors.credits}
      />
      <div role="status" className="text-sm text-warning empty:hidden">
        {!isEnabled && <p>{CLOSED}</p>}
      </div>
    </>
  );
}
