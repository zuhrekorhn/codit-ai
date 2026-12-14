// Bir işlemden önce çıkan onay penceresi. İşlem sürerken pencere kapanmaz, yapılamazsa nedenini yazar.
import { type ReactNode, useState } from "react";

import { Button } from "@codit/ui/components/button";
import { Dialog, DialogClose, DialogContent } from "@codit/ui/components/dialog";

import type { Failure } from "@/lib/failure";

import { FailureText } from "./failure";

type Props = {
  title: string;
  description: string;
  confirmText: string;
  isDestructive?: boolean;
  // İşlemi yapar. Başarılıysa null, değilse nedenini döner.
  action: () => Promise<Failure | null>;
  onDone: () => void;
  onClose: () => void;
  // Pencere kapanınca klavyenin gideceği yer.
  returnFocus: () => HTMLElement | null | undefined;
  children?: ReactNode;
};

// Yalnızca sorulacağı zaman ekrana konur, böylece eski hata yeni soruda görünmez.
export function ConfirmDialog(props: Props) {
  const [isSaving, setIsSaving] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  async function confirm() {
    if (isSaving) return;
    setIsSaving(true);
    setFailure(null);
    const failed = await props.action();
    setIsSaving(false);
    if (failed) return setFailure(failed);
    props.onDone();
  }

  return (
    <Dialog open onOpenChange={() => !isSaving && props.onClose()}>
      <DialogContent
        role="alertdialog"
        title={props.title}
        description={props.description}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          props.returnFocus()?.focus();
        }}
      >
        {props.children}
        {failure && (
          <div role="alert" className="text-sm">
            <FailureText failure={failure} />
          </div>
        )}
        <div className="flex justify-end gap-2">
          <DialogClose asChild>
            <Button variant="outline">Vazgeç</Button>
          </DialogClose>
          <Button
            variant={props.isDestructive ? "destructive" : "default"}
            aria-disabled={isSaving}
            className="aria-disabled:opacity-50"
            onClick={() => void confirm()}
          >
            {props.confirmText}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
