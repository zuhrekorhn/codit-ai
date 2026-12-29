"use client";
// Misafirin mesaj uzunluğunu değiştiren düğme ve penceresi.
import { useRef, useState } from "react";

import type { ChatLimits } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import {
  GUEST_FIELD,
  GUEST_RANGE,
  readChatLimits,
  readGuestLimit,
  saveGuestLimit,
} from "@/lib/chat-limits";

import { OperationDialog } from "./operation-dialog";
import { TextField } from "./text-field";

export function EditGuestLimit() {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isReading, setIsReading] = useState(false);
  const [hasFailed, setHasFailed] = useState(false);
  // Doluysa pencere açıktır.
  const [current, setCurrent] = useState<ChatLimits | null>(null);

  // Sayfa uzun süredir açıksa eski bir değer görünmesin diye pencere açılırken yeniden okunur.
  async function open() {
    if (isReading) return;
    setIsReading(true);
    const limits = await readChatLimits();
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
          aria-label="Misafirin mesaj uzunluğunu değiştir"
          onClick={() => void open()}
        >
          {isReading ? "Okunuyor…" : "Değiştir"}
        </Button>
        <p role="alert" className="text-destructive empty:hidden">
          {hasFailed && "Sınır okunamadı. Yeniden dene."}
        </p>
      </div>
      {current && (
        <OperationDialog
          title="Misafirin mesaj uzunluğunu değiştir"
          description="Uzun mesaj daha pahalıdır. Misafirin mesajlarını biz ödüyoruz."
          submitText="Sınırı değiştir"
          read={readGuestLimit}
          send={saveGuestLimit}
          onClose={() => setCurrent(null)}
          returnFocus={() => openerRef.current}
        >
          {(errors) => (
            <TextField
              name={GUEST_FIELD}
              label="Bir mesajda en fazla karakter"
              hint={`${GUEST_RANGE}.`}
              inputMode="numeric"
              defaultValue={current[GUEST_FIELD]}
              error={errors[GUEST_FIELD]}
            />
          )}
        </OperationDialog>
      )}
    </>
  );
}
