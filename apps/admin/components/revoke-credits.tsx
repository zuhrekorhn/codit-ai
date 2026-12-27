"use client";
// Bir kredi girişinin "Geri al" düğmesi ve penceresi.
import { useRef, useState } from "react";

import type { CreditEntry } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { creditText, entryText } from "@/lib/credit-text";
import { NOTE_MAX_LENGTH } from "@/lib/grant-credits";
import { readRevoke, revokeCredits } from "@/lib/revoke-credits";
import { timeText } from "@/lib/time-text";

import { OperationDialog } from "./operation-dialog";
import { TextField } from "./text-field";

export function RevokeCredits({ entry, rate }: { entry: CreditEntry; rate: number }) {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isOpen, setIsOpen] = useState(false);
  const { title } = entryText(entry);
  const time = timeText(entry.created_at);
  return (
    <>
      <Button
        ref={openerRef}
        variant="outline"
        size="sm"
        aria-label={`${title}, ${time}: geri al`}
        onClick={() => setIsOpen(true)}
      >
        Geri al
      </Button>
      {isOpen && (
        <OperationDialog
          title="Kredi geri alınsın mı?"
          description={`${title}, ${time}. Harcanmamış ${creditText(entry.remaining_millicredits ?? 0, rate)} geri alınır. Süren bir cevaba ayrılan kısım üyede kalır.`}
          submitText="Geri al"
          isDestructive
          read={readRevoke}
          send={(note) => revokeCredits(entry.grant_id, note, rate)}
          onClose={() => setIsOpen(false)}
          // Kredi geri alınınca düğme kalkar, klavye hareketlerin başlığına geçer.
          returnFocus={(isDone) =>
            isDone ? document.getElementById("hareketler") : openerRef.current
          }
        >
          {(errors) => (
            <TextField
              name="note"
              label="Neden"
              hint="E-posta ya da telefon gibi kişisel bilgi yazma."
              maxLength={NOTE_MAX_LENGTH}
              error={errors.note}
            />
          )}
        </OperationDialog>
      )}
    </>
  );
}
