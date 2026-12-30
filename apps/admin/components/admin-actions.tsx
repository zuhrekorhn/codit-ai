"use client";
// Yönetici satırındaki işlem menüsü ve onay pencereleri.
import { Ellipsis } from "lucide-react";
import { useRef, useState } from "react";

import type { AdminAccount } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@codit/ui/components/dropdown-menu";

import { NEXT_STEPS, removeAdmin, resetPhone } from "@/lib/change-admin";

import { OperationDialog } from "./operation-dialog";

type Props = {
  admin: AdminAccount;
  userId: string;
  // Yetkisi kaldırılan kişinin satırı kalkar, klavye o zaman bu kimlikteki öğeye gider.
  listId: string;
};

export function AdminActions({ admin, userId, listId }: Props) {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [asking, setAsking] = useState<"remove" | "reset" | null>(null);
  const name = admin.display_name;
  const shared = { read: () => ({ request: userId }), onClose: () => setAsking(null) };
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button ref={openerRef} variant="ghost" size="icon" aria-label={`${name} işlemleri`}>
            <Ellipsis />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          {admin.has_phone && (
            <DropdownMenuItem onSelect={() => setAsking("reset")}>
              Telefonu sıfırla
            </DropdownMenuItem>
          )}
          <DropdownMenuItem
            className="text-destructive data-[highlighted]:text-destructive"
            onSelect={() => setAsking("remove")}
          >
            Yetkiyi kaldır
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      {asking === "reset" && (
        <OperationDialog
          {...shared}
          title={`${name}: telefonu sıfırlansın mı?`}
          description={`Telefonu ve parolası silinir, açık oturumları kapanır. Yönetici kalır. ${NEXT_STEPS}`}
          submitText="Telefonu sıfırla"
          isDestructive
          send={(id) => resetPhone(id, name)}
          returnFocus={() => openerRef.current}
        >
          {() => (
            <>
              <Person admin={admin} />
              <p className="text-sm">
                Bunu isteyenin gerçekten bu kişi olduğundan emin ol, örneğin onu arayıp sor.
              </p>
            </>
          )}
        </OperationDialog>
      )}
      {asking === "remove" && (
        <OperationDialog
          {...shared}
          title={`${name}: yönetici yetkisi kaldırılsın mı?`}
          description="Panele giremez, açık oturumları en geç 5 dakika içinde kapanır. Site üyeliği, sohbetleri ve kredisi durur."
          submitText="Yetkiyi kaldır"
          isDestructive
          send={(id) => removeAdmin(id, name)}
          returnFocus={(isDone) => (isDone ? document.getElementById(listId) : openerRef.current)}
        >
          {() => <Person admin={admin} />}
        </OperationDialog>
      )}
    </>
  );
}

// Aynı adı taşıyan iki yönetici e-postasından ayrılır.
const Person = ({ admin }: { admin: AdminAccount }) => (
  <p className="rounded-md bg-muted px-3 py-2 text-sm wrap-anywhere">
    {admin.email ?? "E-postası yok."}
  </p>
);
