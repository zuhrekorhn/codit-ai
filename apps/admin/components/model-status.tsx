// Modeli açma düğmesi, kapatmanın durduğu "⋯" menüsü ve onay penceresi.
import { Ellipsis } from "lucide-react";
import { useRouter } from "next/navigation";
import { type RefObject, useRef, useState } from "react";

import type { AdminModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";
import { Dialog, DialogClose, DialogContent } from "@codit/ui/components/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@codit/ui/components/dropdown-menu";

import { changeStatus, type StatusChange } from "@/lib/change-status";
import type { Failure } from "@/lib/failure";
import { priceText } from "@/lib/price-text";

import { FailureText } from "./failure";
import { Field } from "./field";

const TEXT = {
  activate: { opener: "Modeli aç", button: "Aç", done: "Model açıldı." },
  deactivate: { opener: "Modeli kapat", button: "Kapat", done: "Model kapatıldı." },
};

type Props = {
  model: AdminModel;
  lastTry: string;
  onDone: (text: string) => void;
  // Sonucun yazıldığı kutu.
  noticeRef: RefObject<HTMLElement | null>;
};

export function ModelStatus({ model, lastTry, onDone, noticeRef }: Props) {
  const router = useRouter();
  const activateRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLButtonElement>(null);
  // Pencere kapanınca klavyenin gideceği yer.
  const returnTo = useRef<HTMLElement>(null);
  const [asking, setAsking] = useState<StatusChange | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  const canActivate = model.status !== "active";
  // Yeni eklenmiş bir model hiç açılmadan da kapatılabilir. Kuralda kullanılan model kapatılamaz.
  const canDeactivate = model.status !== "inactive" && model.used_in_rules.length === 0;

  function ask(change: StatusChange) {
    setFailure(null);
    onDone("");
    returnTo.current = change === "activate" ? activateRef.current : menuRef.current;
    setAsking(change);
  }

  async function confirm(change: StatusChange) {
    if (isSaving) return;
    setIsSaving(true);
    setFailure(null);
    const failed = await changeStatus(model.id, change);
    setIsSaving(false);
    if (failed) return setFailure(failed);
    setAsking(null);
    // Basılan düğme sayfa yenilenince kaybolur, klavye onun yerine sonuca geçer.
    returnTo.current = noticeRef.current;
    onDone(TEXT[change].done);
    // Sayfadaki durum ve tarihler servisten yeniden okunur.
    router.refresh();
  }

  return (
    <>
      {canActivate && (
        <Button ref={activateRef} onClick={() => ask("activate")}>
          {TEXT.activate.opener}
        </Button>
      )}
      {canDeactivate && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button ref={menuRef} variant="outline" size="icon" aria-label="Diğer işlemler">
              <Ellipsis />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem
              className="text-destructive data-[highlighted]:text-destructive"
              onSelect={() => ask("deactivate")}
            >
              {TEXT.deactivate.opener}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      )}
      <Dialog open={asking !== null} onOpenChange={() => !isSaving && setAsking(null)}>
        {asking && (
          <DialogContent
            role="alertdialog"
            title={asking === "activate" ? "Model açılsın mı?" : "Model kapatılsın mı?"}
            description={
              asking === "activate"
                ? `"${model.display_name}" kullanıcılara hemen açılır.`
                : `"${model.display_name}" artık seçilemez. O an yazılan cevaplar yarıda kesilmez. Modeli sonra yeniden açabilirsin.`
            }
            onCloseAutoFocus={(event) => {
              event.preventDefault();
              returnTo.current?.focus();
            }}
          >
            {asking === "activate" && (
              <dl className="grid gap-3 text-sm">
                <Field name="Fiyat">{priceText(model.current_price)}</Field>
                <Field name="Son deneme">{lastTry}</Field>
              </dl>
            )}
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
                variant={asking === "deactivate" ? "destructive" : "default"}
                aria-disabled={isSaving}
                className="aria-disabled:opacity-50"
                onClick={() => void confirm(asking)}
              >
                {TEXT[asking].button}
              </Button>
            </div>
          </DialogContent>
        )}
      </Dialog>
    </>
  );
}
