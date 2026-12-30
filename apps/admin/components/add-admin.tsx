"use client";
// "Yönetici ekle" düğmesi ve penceresi.
import { useRef, useState } from "react";

import { Button } from "@codit/ui/components/button";

import { addAdmin, EMAIL_MAX_LENGTH, readEmail } from "@/lib/change-admin";

import { OperationDialog } from "./operation-dialog";
import { TextField } from "./text-field";

export function AddAdmin() {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isOpen, setIsOpen] = useState(false);
  return (
    <>
      <Button ref={openerRef} onClick={() => setIsOpen(true)}>
        Yönetici ekle
      </Button>
      {isOpen && (
        <OperationDialog
          title="Yönetici ekle"
          description="Kişi panelde senin yaptığın her şeyi yapabilir. Güvenlik için bugünkü parolası ve telefonu silinir, açık oturumları kapanır. Yeni parolasını e-postasına gelen bağlantıyla koyar."
          submitText="Yönetici yap"
          read={readEmail}
          send={addAdmin}
          onClose={() => setIsOpen(false)}
          returnFocus={() => openerRef.current}
        >
          {(errors) => (
            <TextField
              name="email"
              label="E-posta"
              hint="Siteye bu e-postayla üye olmuş ve e-postasını doğrulamış olmalı."
              type="email"
              maxLength={EMAIL_MAX_LENGTH}
              error={errors.email}
            />
          )}
        </OperationDialog>
      )}
    </>
  );
}
