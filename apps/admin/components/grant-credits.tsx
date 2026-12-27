"use client";
// "Kredi ver" düğmesi ve penceresi.
import { useRef, useState } from "react";

import type { AdminUserDetail, CreditsPerUsd } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import {
  costText,
  grantCredits,
  maxCredits,
  NOTE_MAX_LENGTH,
  readGrant,
  wholeCredits,
} from "@/lib/grant-credits";
import { dayText } from "@/lib/time-text";

import { OperationDialog } from "./operation-dialog";
import { TextField } from "./text-field";

type Props = { user: AdminUserDetail; rate: CreditsPerUsd };

export function GrantCredits({ user, rate }: Props) {
  const openerRef = useRef<HTMLButtonElement>(null);
  // Doluysa pencere açıktır. Her açılışta yeni bir işlem başlar.
  const [key, setKey] = useState<string | null>(null);
  return (
    <>
      <Button ref={openerRef} onClick={() => setKey(crypto.randomUUID())}>
        Kredi ver
      </Button>
      {key && (
        <OperationDialog
          title="Kredi ver"
          submitText="Krediyi ver"
          read={(form) => readGrant(form, rate)}
          send={(grant) => grantCredits(user.personal_workspace_id, key, grant)}
          onClose={() => setKey(null)}
          returnFocus={() => openerRef.current}
        >
          {(errors) => (
            <>
              <Receiver user={user} />
              <Amount rate={rate} error={errors.credits} />
              <TextField
                name="note"
                label="Neden"
                hint="E-posta ya da telefon gibi kişisel bilgi yazma."
                maxLength={NOTE_MAX_LENGTH}
                error={errors.note}
              />
              <TextField
                name="last_day"
                label="Son kullanma günü (isteğe bağlı)"
                hint="Boş bırakırsan kredinin süresi dolmaz."
                type="date"
                max="2099-12-31"
                error={errors.last_day}
              />
            </>
          )}
        </OperationDialog>
      )}
    </>
  );
}

// Aynı adı taşıyan üyeler olabilir. Kredinin kime gideceği e-postasından anlaşılır.
function Receiver({ user }: Pick<Props, "user">) {
  return (
    <div className="rounded-md bg-muted px-3 py-2 text-sm wrap-anywhere">
      <p className="font-medium">{user.display_name}</p>
      {user.email && <p>{user.email}</p>}
      <p className="text-muted-foreground">{dayText(user.created_at)} tarihinde üye oldu</p>
      {!user.email_available && (
        <p className="text-destructive">
          E-posta şu an okunamıyor. Doğru üyeyi seçtiğinden emin ol.
        </p>
      )}
    </div>
  );
}

function Amount({ rate, error }: { rate: number; error?: string }) {
  const [text, setText] = useState("");
  const credits = wholeCredits(text, rate);
  const limit = maxCredits(rate).toLocaleString("tr");
  return (
    <TextField
      name="credits"
      label="Miktar (kredi)"
      hint={credits === null ? `En fazla ${limit} kredi.` : costText(credits, rate)}
      inputMode="numeric"
      value={text}
      onChange={(event) => setText(event.target.value)}
      error={error}
    />
  );
}
