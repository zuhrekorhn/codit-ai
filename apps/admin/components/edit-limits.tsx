"use client";
// "Sınırları değiştir" düğmesi ve penceresi.
import { useRef, useState } from "react";

import type { SpendingLimits } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { usdInput, usdText } from "@/lib/price-text";
import {
  currentLimits,
  LIMIT_FIELDS,
  limitCost,
  MEMBER_FIELDS,
  type NewLimits,
  readLimits,
  readSpendingLimits,
  saveLimits,
  warningsOf,
} from "@/lib/spending-limits";

import { type FieldErrors, OperationDialog } from "./operation-dialog";
import { TextField } from "./text-field";

export function EditLimits() {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isReading, setIsReading] = useState(false);
  const [hasFailed, setHasFailed] = useState(false);
  // Doluysa pencere açıktır.
  const [current, setCurrent] = useState<SpendingLimits | null>(null);

  // Sayfa uzun süredir açık olabilir. Pencere eski değerlerle başlamasın diye sınırlar açılırken
  // yeniden okunur.
  async function open() {
    if (isReading) return;
    setIsReading(true);
    const limits = await readSpendingLimits();
    setIsReading(false);
    setHasFailed(limits === null);
    setCurrent(limits);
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
          {isReading ? "Okunuyor…" : "Sınırları değiştir"}
        </Button>
        <p role="alert" className="text-destructive empty:hidden">
          {hasFailed && "Sınırlar okunamadı. Yeniden dene."}
        </p>
      </div>
      {current && (
        <OperationDialog
          title="Günlük sınırları değiştir"
          description="Yeni sınırlar hemen geçerli olur, süren cevaplar kesilmez."
          submitText="Sınırları değiştir"
          read={readLimits}
          send={(limits) => saveLimits(limits, current.updated_at, setCurrent)}
          onClose={() => setCurrent(null)}
          returnFocus={() => openerRef.current}
        >
          {(errors) => (
            // key: sınırlar o arada değiştiyse kutular yeni değerlerle baştan açılır. Yazılanlar
            // kalsaydı dokunulmayan kutulardaki eski değerler yenilerin üstüne yazılırdı.
            <LimitFields key={current.updated_at} current={current} errors={errors} />
          )}
        </OperationDialog>
      )}
    </>
  );
}

function LimitFields({ current, errors }: { current: SpendingLimits; errors: FieldErrors }) {
  const old = currentLimits(current);
  const [next, setNext] = useState<Partial<NewLimits>>(old);
  const warnings = warningsOf(current, next);
  return (
    <>
      {LIMIT_FIELDS.map(({ name, label }) => {
        const cost = next[name];
        const isChanged = cost !== undefined && cost !== old[name];
        return (
          <TextField
            key={name}
            name={name}
            label={`${label} ($)`}
            hint={
              isChanged
                ? `${usdText(old[name])} yerine ${usdText(cost)} olacak.`
                : `Şu an ${usdText(old[name])}.`
            }
            inputMode="decimal"
            defaultValue={usdInput(old[name])}
            onChange={(event) => {
              const typed = limitCost(event.target.value);
              setNext({ ...next, [name]: typeof typed === "number" ? typed : undefined });
            }}
            error={errors[name]}
          />
        );
      })}
      {MEMBER_FIELDS.map(({ name, label, note }) => (
        <TextField
          key={name}
          name={name}
          label={label}
          hint={`${note} Şu an ${current[name]}.`}
          inputMode="numeric"
          defaultValue={current[name]}
          error={errors[name]}
        />
      ))}
      <div role="status" className="text-sm text-warning empty:hidden">
        {warnings.map((text) => (
          <p key={text}>{text}</p>
        ))}
      </div>
    </>
  );
}
