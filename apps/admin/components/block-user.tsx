"use client";
// "Engelle" ya da "Engeli kaldır" düğmesi ve penceresi.
import { useRef, useState } from "react";

import type { AdminUser } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import {
  BLOCK_REASONS,
  type BlockReason,
  blockUser,
  readReason,
  unblockUser,
} from "@/lib/block-user";

import { OperationDialog } from "./operation-dialog";

export function BlockUser({ user }: { user: AdminUser }) {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isOpen, setIsOpen] = useState(false);
  const common = {
    onClose: () => setIsOpen(false),
    returnFocus: () => openerRef.current,
  };
  const isBlocked = user.blocked_at !== null;
  return (
    <>
      <Button ref={openerRef} variant="outline" onClick={() => setIsOpen(true)}>
        {isBlocked ? "Engeli kaldır" : "Engelle"}
      </Button>
      {isOpen && isBlocked && (
        <OperationDialog
          {...common}
          title={`${user.display_name}: engel kaldırılsın mı?`}
          description="Üye yeniden giriş yapabilir. Sohbetleri ve kredisi bıraktığı gibi duruyor."
          submitText="Engeli kaldır"
          read={() => ({ request: user.user_id })}
          send={unblockUser}
        >
          {() => null}
        </OperationDialog>
      )}
      {isOpen && !isBlocked && (
        <OperationDialog<BlockReason>
          {...common}
          title={`${user.display_name}: üye engellensin mi?`}
          description="Üye giriş yapamaz, açık oturumları en geç 5 dakika içinde kapanır. Sohbetleri ve kredisi silinmez. Engeli sonra kaldırabilirsin."
          submitText="Engelle"
          isDestructive
          read={readReason}
          send={(reason) => blockUser(user.user_id, reason)}
        >
          {(errors) => <Reasons error={errors.reason} />}
        </OperationDialog>
      )}
    </>
  );
}

function Reasons({ error }: { error?: string }) {
  return (
    <fieldset
      aria-describedby={error ? "reason-error" : undefined}
      className="flex flex-col gap-2 text-sm"
    >
      <legend className="mb-2 font-medium">Neden</legend>
      {Object.entries(BLOCK_REASONS).map(([reason, name]) => (
        <label key={reason} className="flex items-center gap-2">
          <input type="radio" name="reason" value={reason} className="size-4 accent-primary" />
          {name}
        </label>
      ))}
      <p className="text-muted-foreground">Nedeni yalnızca yöneticiler görür.</p>
      {error && (
        <p id="reason-error" role="alert" className="text-destructive">
          {error}
        </p>
      )}
    </fieldset>
  );
}
