"use client";
// Üyelik ayarının "Değiştir" düğmesi ve penceresi.
import { useRef, useState } from "react";

import type { SignupSettings } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import {
  ownDomainWarning,
  readSignupForm,
  readSignupSettings,
  saveSignupSettings,
  typedDomains,
} from "@/lib/signup-settings";

import { type FieldErrors, OperationDialog } from "./operation-dialog";
import { CONTROL, controlProps, Frame } from "./text-field";

const CHOICES = [
  { value: "everyone", label: "Herkes üye olabilsin" },
  { value: "domains", label: "Yalnızca belirli e-posta alan adları" },
] as const;

export function EditSignupSettings({ ownDomain }: { ownDomain: string | null }) {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isReading, setIsReading] = useState(false);
  const [hasFailed, setHasFailed] = useState(false);
  // Doluysa pencere açıktır.
  const [current, setCurrent] = useState<SignupSettings | null>(null);

  // Sayfa uzun süredir açıksa eski bir liste geri yazılmasın diye ayar yeniden okunur.
  async function open() {
    if (isReading) return;
    setIsReading(true);
    const settings = await readSignupSettings();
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
          {isReading ? "Okunuyor…" : "Üyelik ayarını değiştir"}
        </Button>
        <p role="alert" className="text-destructive empty:hidden">
          {hasFailed && "Ayar okunamadı. Yeniden dene."}
        </p>
      </div>
      {current && (
        <OperationDialog
          title="Üyelik ayarını değiştir"
          description="Hemen geçerli olur ve yalnızca yeni üyeleri etkiler."
          submitText="Kaydet"
          read={readSignupForm}
          send={saveSignupSettings}
          onClose={() => setCurrent(null)}
          returnFocus={() => openerRef.current}
        >
          {(errors) => <Fields current={current} ownDomain={ownDomain} errors={errors} />}
        </OperationDialog>
      )}
    </>
  );
}

type FieldsProps = { current: SignupSettings; ownDomain: string | null; errors: FieldErrors };

function Fields({ current, ownDomain, errors }: FieldsProps) {
  const [openTo, setOpenTo] = useState(current.open_to);
  const [domains, setDomains] = useState(current.domains);
  const isRestricted = openTo === "domains";
  const warning = isRestricted && domains.length > 0 && ownDomainWarning(domains, ownDomain);
  const field = {
    name: "domains",
    hint: "Her satıra bir tane yaz, örneğin codit.com. Alt alan adlarını ayrıca yaz.",
    error: errors.domains,
  };
  return (
    <>
      <fieldset className="flex flex-col gap-2 text-sm">
        <legend className="mb-1.5 font-medium">Kimler üye olabilir?</legend>
        {CHOICES.map(({ value, label }) => (
          <label key={value} className="flex items-center gap-2">
            <input
              type="radio"
              name="open_to"
              value={value}
              checked={openTo === value}
              onChange={() => setOpenTo(value)}
              className="size-4 accent-primary"
            />
            {label}
          </label>
        ))}
      </fieldset>
      <Frame label="Alan adları" {...field}>
        <textarea
          {...controlProps(field)}
          rows={4}
          // Herkese açıkken de gönderilir, yeniden kısıtlanınca aynı listeyle sürer.
          readOnly={!isRestricted}
          defaultValue={current.domains.join("\n")}
          onChange={(event) => setDomains(typedDomains(event.target.value))}
          spellCheck={false}
          autoCapitalize="none"
          className={`${CONTROL} h-auto py-2 read-only:opacity-60`}
        />
      </Frame>
      <div role="status" className="flex flex-col gap-1 text-sm text-warning empty:hidden">
        {isRestricted && (
          <p>
            Listede olmayan kişi, kayıt formunu ve e-posta doğrulamasını bitirdikten sonra
            reddedilir. Kaydı 7 gün sonra silinir.
          </p>
        )}
        {warning && <p>{warning}</p>}
      </div>
    </>
  );
}
