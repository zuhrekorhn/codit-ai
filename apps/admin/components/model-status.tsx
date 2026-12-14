// Modeli açma düğmesi, kapatmanın durduğu "⋯" menüsü ve onay penceresi.
import { Ellipsis } from "lucide-react";
import { useRouter } from "next/navigation";
import { type RefObject, useRef, useState } from "react";

import type { AdminModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@codit/ui/components/dropdown-menu";

import { changeStatus, type StatusChange } from "@/lib/change-status";
import { priceText } from "@/lib/price-text";

import { ConfirmDialog } from "./confirm-dialog";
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

  const canActivate = model.status !== "active";
  // Yeni eklenmiş bir model hiç açılmadan da kapatılabilir. Kuralda kullanılan model kapatılamaz.
  const canDeactivate = model.status !== "inactive" && model.used_in_rules.length === 0;

  function ask(change: StatusChange) {
    onDone("");
    returnTo.current = change === "activate" ? activateRef.current : menuRef.current;
    setAsking(change);
  }

  function finish(change: StatusChange) {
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
      {asking && (
        <ConfirmDialog
          title={asking === "activate" ? "Model açılsın mı?" : "Model kapatılsın mı?"}
          description={
            asking === "activate"
              ? `"${model.display_name}" kullanıcılara hemen açılır.`
              : `"${model.display_name}" artık seçilemez. O an yazılan cevaplar yarıda kesilmez. Modeli sonra yeniden açabilirsin.`
          }
          confirmText={TEXT[asking].button}
          isDestructive={asking === "deactivate"}
          action={() => changeStatus(model.id, asking)}
          onDone={() => finish(asking)}
          onClose={() => setAsking(null)}
          returnFocus={() => returnTo.current}
        >
          {asking === "activate" && (
            <dl className="grid gap-3 text-sm">
              <Field name="Fiyat">{priceText(model.current_price)}</Field>
              <Field name="Son deneme">{lastTry}</Field>
            </dl>
          )}
        </ConfirmDialog>
      )}
    </>
  );
}
