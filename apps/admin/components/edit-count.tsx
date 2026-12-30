"use client";
// Tek bir sayıdan oluşan ayarın "Değiştir" düğmesi ve penceresi.
import { useRef, useState } from "react";

import { Button } from "@codit/ui/components/button";

import { countIn, rangeOf } from "@/lib/count-form";

import { OperationDialog, type Outcome } from "./operation-dialog";
import { TextField } from "./text-field";

type Props = {
  // Pencerenin başlığı ve düğmenin ekran okuyucudaki adı.
  title: string;
  description: string;
  label: string;
  min: number;
  max: number;
  // Okunamazsa null.
  load: () => Promise<number | null>;
  save: (count: number) => Promise<Outcome>;
};

export function EditCount({ title, description, label, min, max, load, save }: Props) {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isReading, setIsReading] = useState(false);
  const [hasFailed, setHasFailed] = useState(false);
  // Doluysa pencere açıktır.
  const [current, setCurrent] = useState<number | null>(null);

  // Sayfa uzun süredir açıksa eski bir değer görünmesin diye pencere açılırken yeniden okunur.
  async function open() {
    if (isReading) return;
    setIsReading(true);
    const count = await load();
    setIsReading(false);
    setHasFailed(count === null);
    setCurrent(count);
  }

  function read(form: FormData) {
    const count = countIn(String(form.get("count") ?? ""), min, max);
    return count === null ? { errors: { count: `${rangeOf(min, max)} yaz.` } } : { request: count };
  }

  return (
    <>
      <div className="flex flex-col items-end gap-1">
        <Button
          ref={openerRef}
          variant="outline"
          aria-disabled={isReading}
          aria-label={title}
          onClick={() => void open()}
        >
          {isReading ? "Okunuyor…" : "Değiştir"}
        </Button>
        <p role="alert" className="text-destructive empty:hidden">
          {hasFailed && "Sınır okunamadı. Yeniden dene."}
        </p>
      </div>
      {current !== null && (
        <OperationDialog
          title={title}
          description={description}
          submitText="Sınırı değiştir"
          read={read}
          send={save}
          onClose={() => setCurrent(null)}
          returnFocus={() => openerRef.current}
        >
          {(errors) => (
            <TextField
              name="count"
              label={label}
              hint={`${rangeOf(min, max)}.`}
              inputMode="numeric"
              defaultValue={current}
              error={errors.count}
            />
          )}
        </OperationDialog>
      )}
    </>
  );
}
