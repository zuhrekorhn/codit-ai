"use client";
// "Sonucu yaz" düğmesi ve penceresi. Soru setinin sonucu sürüme not olarak yazılır.
import type { SystemPrompt } from "@codit/api-client";
import { useRef, useState } from "react";

import { Button } from "@codit/ui/components/button";

import { noteEval } from "@/lib/save-prompt";

import { type FieldErrors, OperationDialog } from "./operation-dialog";

const MAX_LENGTH = 2000;

function readEval(form: FormData): { request: string } | { errors: FieldErrors } {
  const text = String(form.get("eval_note") ?? "").trim();
  if (text === "") return { errors: { eval_note: "Sonucu yaz." } };
  return { request: text };
}

export function EditEval({ prompt }: { prompt: SystemPrompt }) {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isOpen, setIsOpen] = useState(false);
  return (
    <>
      <Button ref={openerRef} variant="outline" onClick={() => setIsOpen(true)}>
        {prompt.eval_note ? "Sonucu değiştir" : "Sonucu yaz"}
      </Button>
      {isOpen && (
        <OperationDialog
          title={`${prompt.version} için soru setinin sonucu`}
          description="Hangi modelle, kaç soruyla denediğini ve puanın öncekine göre nasıl değiştiğini yaz."
          submitText="Kaydet"
          read={readEval}
          send={(text) => noteEval(prompt.version, text)}
          onClose={() => setIsOpen(false)}
          returnFocus={() => openerRef.current}
        >
          {(errors) => (
            <div className="flex flex-col gap-1.5 text-sm">
              <label htmlFor="eval_note" className="font-medium">
                Sonuç
              </label>
              <textarea
                id="eval_note"
                name="eval_note"
                rows={6}
                maxLength={MAX_LENGTH}
                defaultValue={prompt.eval_note ?? ""}
                aria-invalid={errors.eval_note ? true : undefined}
                aria-describedby={errors.eval_note ? "eval_note-hata" : undefined}
                className="rounded-md border border-input bg-background p-3 outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive"
              />
              {errors.eval_note && (
                <p id="eval_note-hata" data-error className="text-destructive">
                  {errors.eval_note}
                </p>
              )}
            </div>
          )}
        </OperationDialog>
      )}
    </>
  );
}
