// Değer yazılıp onaylanan işlemlerin penceresi. Sonucu da kendi içinde gösterir.
//
// Cevap gelmezse işlem yapılmış olabilir. O zaman alanlar kilitlenir ve yalnızca aynı istek
// yeniden gönderilir. Yazılanlar değişebilseydi aynı işlem iki ayrı istekle iki kez yapılabilirdi.
import { useRouter } from "next/navigation";
import { type ReactNode, type SyntheticEvent, useRef, useState } from "react";

import { Button } from "@codit/ui/components/button";
import { Dialog, DialogClose, DialogContent } from "@codit/ui/components/dialog";

import type { Failure } from "@/lib/failure";

import { FailureText } from "./failure";

export type FieldErrors = { [field: string]: string };
// done: yapıldı. errors: alanlar kabul edilmedi. failure: yapılmadı. unknown: yapılmış olabilir.
export type Outcome =
  { done: string } | { errors: FieldErrors } | { failure: Failure } | { unknown: string };

// Request boş olamaz, pencere isteğin gittiğini ondan anlar.
type Props<Request extends NonNullable<unknown>> = {
  title: string;
  description?: string;
  submitText: string;
  isDestructive?: boolean;
  read: (form: FormData) => { request: Request } | { errors: FieldErrors };
  send: (request: Request) => Promise<Outcome>;
  onClose: () => void;
  // Pencere kapanınca klavyenin gideceği yer.
  returnFocus: (isDone: boolean) => HTMLElement | null;
  children: (errors: FieldErrors) => ReactNode;
};

export function OperationDialog<Request extends NonNullable<unknown>>(props: Props<Request>) {
  const router = useRouter();
  const submitRef = useRef<HTMLButtonElement>(null);
  const [isSending, setIsSending] = useState(false);
  const [sent, setSent] = useState<Request | null>(null);
  const [outcome, setOutcome] = useState<Outcome | null>(null);

  const done = outcome && "done" in outcome ? outcome.done : null;
  const unknown = outcome && "unknown" in outcome ? outcome.unknown : null;
  const errors = outcome && "errors" in outcome ? outcome.errors : {};
  const failure = outcome && "failure" in outcome ? outcome.failure : null;

  async function submit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isSending) return;
    // Kilitli alanlar formdan okunmaz, gönderilmiş istek olduğu gibi yeniden gider.
    const read =
      unknown && sent ? { request: sent } : props.read(new FormData(event.currentTarget));
    if ("errors" in read) return setOutcome(read);
    setSent(read.request);
    // Alanlar kilitlenince klavye boşta kalmasın.
    submitRef.current?.focus();
    setIsSending(true);
    const result = await props.send(read.request);
    setIsSending(false);
    setOutcome(result);
  }

  // Sayfa pencere kapanınca yenilenir. Daha önce yenilenseydi pencereyi açan düğme sayfadan
  // kalkabilir, pencere de sonucu okunmadan kapanırdı.
  function close() {
    if (isSending) return;
    props.onClose();
    if (sent) router.refresh();
  }

  return (
    <Dialog open onOpenChange={close}>
      <DialogContent
        title={props.title}
        description={done ? undefined : props.description}
        className="max-h-[calc(100dvh-2rem)] overflow-y-auto"
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          props.returnFocus(done !== null)?.focus();
        }}
      >
        {done ? (
          <>
            <p role="status" className="text-sm">
              {done}
            </p>
            <DialogClose asChild>
              <Button autoFocus className="self-end">
                Tamam
              </Button>
            </DialogClose>
          </>
        ) : (
          <form noValidate onSubmit={(event) => void submit(event)} className="flex flex-col gap-4">
            <fieldset
              disabled={isSending || unknown !== null}
              className="flex flex-col gap-4 disabled:opacity-60"
            >
              {props.children(errors)}
            </fieldset>
            <div role="alert" className="text-sm empty:hidden">
              {failure && <FailureText failure={failure} inNewTab />}
              {unknown && <p className="text-destructive">{unknown}</p>}
            </div>
            <div className="flex justify-end gap-2">
              <DialogClose asChild>
                <Button type="button" variant="outline">
                  {unknown ? "Kapat" : "Vazgeç"}
                </Button>
              </DialogClose>
              <Button
                ref={submitRef}
                type="submit"
                variant={props.isDestructive ? "destructive" : "default"}
                aria-disabled={isSending}
                className="aria-disabled:opacity-50"
              >
                {isSending ? "Gönderiliyor…" : unknown ? "Tekrar dene" : props.submitText}
              </Button>
            </div>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
