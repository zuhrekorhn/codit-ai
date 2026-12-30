// Ücretsiz hakkı biten, yazması kapatılan, görsel isteyen ya da görsel eklemek isteyen misafire
// açılan pencere. Yazıp gönderdiği mesaj girişten sonra gönderilir. Göndermediği metin yalnızca kutuya geri yazılır.
import { useRef } from "react";

import { Button } from "@codit/ui/components/button";
import { Dialog, DialogClose, DialogContent } from "@codit/ui/components/dialog";

import { saveDraft } from "@/lib/draft";

import { SignupRule } from "./signup-rule";

type Props = {
  reason: "trial" | "closed" | "image" | "attach";
  isOpen: boolean;
  onClose: () => void;
  // Gönderilemeyen mesaj. Yoksa misafir görseli "+" menüsünden istedi.
  draft?: { id: string; text: string };
  // Kutuda duran, gönderilmemiş metin.
  unsent?: string;
};

const TRIAL = {
  title: "Sohbete devam etmek için üye ol",
  description:
    "Bugünkü ücretsiz mesajını kullandın. Üye olunca bu sohbet hesabına eklenir, yazdığın mesaj kaybolmaz.",
};
const CLOSED = {
  title: "Sohbet etmek için üye ol",
  description: "Üye olmadan yazmak şu an kapalı. Üye olunca yazdığın mesaj kaybolmaz.",
};
const IMAGE = {
  title: "Görsel oluşturmak için üye ol",
  description: "Görseller üyelere açık. Üye olunca bu sohbet hesabına eklenir.",
};
const ATTACH = {
  title: "Fotoğraf eklemek için üye ol",
  description:
    "Fotoğraf ekleme üyelere açık. Üye olunca bu sohbet hesabına eklenir, yazdığın metin de kutuda kalır.",
};
const WRITTEN_IMAGE = {
  ...IMAGE,
  description:
    "Görseller üyelere açık. Üye olunca bu sohbet hesabına eklenir, yazdığın mesaj kaybolmaz.",
};

export function SignupDialog({ reason, isOpen, onClose, draft, unsent }: Props) {
  const signup = useRef<HTMLAnchorElement>(null);
  function save() {
    if (draft) saveDraft(draft.id, draft.text, { forLogin: true });
    else if (unsent) saveDraft(crypto.randomUUID(), unsent);
  }
  const image = draft ? WRITTEN_IMAGE : IMAGE;
  const texts = { trial: TRIAL, closed: CLOSED, attach: ATTACH, image }[reason];
  const taslak = draft ? `taslak=${draft.id}` : "";
  return (
    <Dialog open={isOpen} onOpenChange={(open) => !open && onClose()}>
      <DialogContent
        title={texts.title}
        description={texts.description}
        // Pencere bağlantıları atlayıp "Şimdi değil"i seçerdi.
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          signup.current?.focus();
        }}
      >
        <div className="flex flex-col gap-2">
          <Button asChild size="lg">
            <a ref={signup} href={`/auth/login?yeni=1${taslak && `&${taslak}`}`} onClick={save}>
              Üye ol
            </a>
          </Button>
          <Button asChild size="lg" variant="outline">
            <a href={`/auth/login${taslak && `?${taslak}`}`} onClick={save}>
              Hesabım var, giriş yap
            </a>
          </Button>
          <DialogClose asChild>
            <Button size="lg" variant="ghost">
              Şimdi değil
            </Button>
          </DialogClose>
        </div>
        <SignupRule />
        {reason === "trial" && (
          <p className="text-center text-xs text-muted-foreground">
            Üye olmadan yarın bir mesaj daha yazabilirsin.
          </p>
        )}
      </DialogContent>
    </Dialog>
  );
}
