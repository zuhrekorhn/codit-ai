// Biten cevabın altındaki üç noktalı menü ve cevabı şikâyet etme penceresi.
import { Check, Ellipsis, Flag } from "lucide-react";
import { useRef, useState } from "react";

import type { ReportReason } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";
import { Button } from "@codit/ui/components/button";
import { Dialog, DialogClose, DialogContent } from "@codit/ui/components/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@codit/ui/components/dropdown-menu";

import { reportAnswer } from "@/lib/conversation";
import { reportFailedText } from "@/lib/problem-text";

// Sözleşmedeki sınır.
const MAX_NOTE = 1000;

const REASONS: Record<ReportReason, { name: string; hint?: string }> = {
  inaccurate: { name: "Yanlış ya da uydurma bilgi" },
  harmful: { name: "Tehlikeli ya da zararlı" },
  offensive: { name: "Kırıcı, cinsel ya da ayrımcı" },
  illegal: {
    name: "Yasa dışı ya da hak ihlali",
    hint: "Kişisel bilgi, telif, hakaret gibi",
  },
  refused: { name: "İsteğimi gereksiz yere reddetti" },
  other: { name: "Başka bir neden" },
};

type Props = {
  workspaceId: string;
  messageId: string;
  isReported: boolean;
  onReported: () => void;
};

export function ReportAnswer({ workspaceId, messageId, isReported, onReported }: Props) {
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isOpen, setIsOpen] = useState(false);
  const [isSent, setIsSent] = useState(false);

  function open() {
    setIsSent(false);
    setIsOpen(true);
  }

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            ref={openerRef}
            variant="ghost"
            size="icon-sm"
            aria-label="Diğer seçenekler"
            title="Diğer seçenekler"
          >
            <Ellipsis />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start">
          <DropdownMenuItem
            disabled={isReported}
            className="data-[disabled]:opacity-60"
            onSelect={open}
          >
            {isReported ? <Check /> : <Flag />}
            {isReported ? "Şikâyet edildi" : "Cevabı şikâyet et"}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <Dialog open={isOpen} onOpenChange={setIsOpen}>
        <DialogContent
          title={isSent ? "Şikâyetin bize ulaştı" : "Cevabı şikâyet et"}
          description={isSent ? "Teşekkür ederiz." : "Bu cevaptaki sorun ne?"}
          // Telefonda klavye açılınca pencere ekrana sığmaz, kendi içinde kayar.
          className="max-h-[calc(100dvh-2rem)] overflow-y-auto"
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            openerRef.current?.focus();
          }}
        >
          {isSent ? (
            <DialogClose asChild>
              <Button autoFocus className="self-end">
                Kapat
              </Button>
            </DialogClose>
          ) : (
            <ReportForm
              onSend={(reason, note) =>
                reportAnswer(browserClient(), workspaceId, messageId, reason, note)
              }
              onSent={() => {
                setIsSent(true);
                onReported();
              }}
            />
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}

type FormProps = {
  // Başarılıysa null, değilse hata kodu döner.
  onSend: (reason: ReportReason, note: string | null) => Promise<string | null>;
  onSent: () => void;
};

// Gönderilemezse pencere açık kalır, yazılan not silinmez.
function ReportForm({ onSend, onSent }: FormProps) {
  const [reason, setReason] = useState<ReportReason | null>(null);
  const [note, setNote] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // "Başka bir neden" tek başına hiçbir şey anlatmaz.
  const isNoteRequired = reason === "other";
  const canSend = reason !== null && (!isNoteRequired || note.trim() !== "");

  async function send() {
    if (!reason) return;
    setIsSending(true);
    setError(null);
    const code = await onSend(reason, note.trim() || null);
    setIsSending(false);
    if (code) setError(code);
    else onSent();
  }

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        void send();
      }}
    >
      <fieldset className="flex flex-col text-sm">
        <legend className="sr-only">Neden</legend>
        {(Object.keys(REASONS) as ReportReason[]).map((key) => (
          <label key={key} className="flex items-start gap-3 py-2">
            <input
              type="radio"
              name="reason"
              value={key}
              checked={reason === key}
              onChange={() => setReason(key)}
              className="mt-0.5 size-4 shrink-0 accent-primary"
            />
            <span>
              {REASONS[key].name}
              {REASONS[key].hint && (
                <span className="block text-xs text-muted-foreground">{REASONS[key].hint}</span>
              )}
            </span>
          </label>
        ))}
      </fieldset>
      <div className="flex flex-col gap-2">
        <label htmlFor="report-note" className="text-sm font-medium">
          {isNoteRequired ? "Ne olduğunu anlat" : "Ne olduğunu anlat (isteğe bağlı)"}
        </label>
        <textarea
          id="report-note"
          rows={3}
          maxLength={MAX_NOTE}
          required={isNoteRequired}
          value={note}
          onChange={(event) => setNote(event.target.value)}
          aria-describedby="report-privacy"
          className="resize-none rounded-md border border-input bg-background px-3 py-2 text-base outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
        />
        <p id="report-privacy" className="text-xs text-muted-foreground">
          Ekibimiz seçtiğin nedeni, yazdığın notu ve cevabı hangi modelin yazdığını görür. Sohbetini
          görmez. Notuna kişisel bilgi yazma.
        </p>
      </div>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {reportFailedText(error)}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <DialogClose asChild>
          <Button type="button" variant="outline">
            Vazgeç
          </Button>
        </DialogClose>
        <Button type="submit" disabled={!canSend || isSending}>
          Gönder
        </Button>
      </div>
    </form>
  );
}
