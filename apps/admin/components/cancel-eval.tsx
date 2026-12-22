"use client";
// "Durdur" düğmesi ve onay penceresi.
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { Button } from "@codit/ui/components/button";

import { cancelEvalRun } from "@/lib/cancel-eval";

import { ConfirmDialog } from "./confirm-dialog";

export function CancelEval({ id }: { id: string }) {
  const router = useRouter();
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isOpen, setIsOpen] = useState(false);
  return (
    <>
      <Button ref={openerRef} variant="outline" onClick={() => setIsOpen(true)}>
        Durdur
      </Button>
      {isOpen && (
        <ConfirmDialog
          title="Sınav durdurulsun mu?"
          description="Yeni soru sorulmaz. Sorulmuş sorular biter ve ücretleri ödenir. Durdurulan sınav sürdürülemez, yeniden başlatmak gerekir."
          confirmText="Durdur"
          isDestructive
          action={() => cancelEvalRun(id)}
          onDone={() => {
            setIsOpen(false);
            router.refresh();
          }}
          onClose={() => setIsOpen(false)}
          returnFocus={() => openerRef.current}
        />
      )}
    </>
  );
}
