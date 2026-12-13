// Listedeki bir sohbetin menüsü, ad değiştirme penceresi ve silme onayı.
import { Ellipsis, Pencil, Trash2 } from "lucide-react";
import { type ReactNode, type RefObject, useRef, useState } from "react";

import type { Conversation } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";
import { Dialog, DialogClose, DialogContent } from "@codit/ui/components/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@codit/ui/components/dropdown-menu";

import { changeFailedText } from "@/lib/problem-text";

// Sözleşmedeki sınır.
const MAX_TITLE = 200;

export type Action = {
  kind: "rename" | "delete";
  conversation: Conversation;
  // Menüyü açan düğme. Pencere kapanınca klavye buraya döner.
  opener: HTMLElement | null;
};

// Başarılıysa null, değilse hata kodu döner.
type Change = Promise<string | null>;

type MenuProps = { conversation: Conversation; onPick: (action: Action) => void };

export function ConversationMenu({ conversation, onPick }: MenuProps) {
  const openerRef = useRef<HTMLButtonElement>(null);
  const pick = (kind: Action["kind"]) => onPick({ kind, conversation, opener: openerRef.current });

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          ref={openerRef}
          variant="ghost"
          size="icon-sm"
          // Fareyle satırın üstüne gelince ya da klavyeyle ulaşınca görünür. Dokunmatikte hep durur.
          className="absolute top-1/2 right-0.5 -translate-y-1/2 opacity-0 group-focus-within:opacity-100 group-hover:opacity-100 data-[state=open]:opacity-100 pointer-coarse:opacity-100"
          aria-label={`${conversation.title}: seçenekler`}
        >
          <Ellipsis />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem onSelect={() => pick("rename")}>
          <Pencil />
          Adını değiştir
        </DropdownMenuItem>
        <DropdownMenuItem
          className="text-destructive data-[highlighted]:text-destructive"
          onSelect={() => pick("delete")}
        >
          <Trash2 />
          Sil
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

type DialogProps = {
  action: Action;
  onRename: (id: string, title: string) => Change;
  onDelete: (id: string) => Change;
  onClose: () => void;
  // Sohbet silindiyse satırı da gitmiştir, klavye listeye döner.
  listRef: RefObject<HTMLElement | null>;
};

export function ConversationDialog({ action, onRename, onDelete, onClose, listRef }: DialogProps) {
  const { kind, conversation, opener } = action;

  function returnFocus(event: Event) {
    event.preventDefault();
    (opener?.isConnected ? opener : listRef.current)?.focus();
  }

  return (
    <Dialog open onOpenChange={onClose}>
      {kind === "rename" ? (
        <DialogContent title="Sohbetin adını değiştir" onCloseAutoFocus={returnFocus}>
          <RenameForm
            title={conversation.title}
            onSave={(title) => onRename(conversation.id, title)}
            onDone={onClose}
          />
        </DialogContent>
      ) : (
        <DialogContent
          role="alertdialog"
          onCloseAutoFocus={returnFocus}
          title="Sohbet silinsin mi?"
          description={`"${conversation.title}" silinecek. Bunu geri alamazsın.`}
        >
          <ChangeForm
            button="Sil"
            variant="destructive"
            onSubmit={() => onDelete(conversation.id)}
            onDone={onClose}
          />
        </DialogContent>
      )}
    </Dialog>
  );
}

type RenameProps = { title: string; onSave: (title: string) => Change; onDone: () => void };

function RenameForm({ title, onSave, onDone }: RenameProps) {
  const [draft, setDraft] = useState(title);
  const next = draft.trim();
  return (
    <ChangeForm
      button="Kaydet"
      canSubmit={next !== ""}
      // Ad aynı kaldıysa sunucuya gitmeye gerek yok.
      onSubmit={async () => (next === title ? null : onSave(next))}
      onDone={onDone}
    >
      <input
        aria-label="Sohbetin adı"
        maxLength={MAX_TITLE}
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onFocus={(event) => event.target.select()}
        className="h-10 rounded-md border border-input bg-background px-3 outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
      />
    </ChangeForm>
  );
}

type ChangeFormProps = {
  button: string;
  variant?: "default" | "destructive";
  canSubmit?: boolean;
  onSubmit: () => Change;
  onDone: () => void;
  children?: ReactNode;
};

// Değişiklik kaydedilene kadar pencere açık kalır. Hata olursa pencerede yazar.
function ChangeForm({
  button,
  variant,
  canSubmit = true,
  onSubmit,
  onDone,
  children,
}: ChangeFormProps) {
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setIsSaving(true);
    setError(null);
    const code = await onSubmit();
    setIsSaving(false);
    if (code) setError(code);
    else onDone();
  }

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
    >
      {children}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {changeFailedText(error)}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <DialogClose asChild>
          <Button type="button" variant="outline">
            Vazgeç
          </Button>
        </DialogClose>
        <Button type="submit" variant={variant} disabled={!canSubmit || isSaving}>
          {button}
        </Button>
      </div>
    </form>
  );
}
