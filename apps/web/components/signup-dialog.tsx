// Ücretsiz hakkı biten ya da görsel isteyen misafire açılan pencere. Ücretsiz hak bittiyse yazdığı
// mesaj girişten sonra gönderilir. Görsel isteğinde taslak saklanmaz, çünkü girişten sonra metin
// sorusu olarak gitmemeli.
import { useRef } from "react";

import { Button } from "@codit/ui/components/button";
import { Dialog, DialogClose, DialogContent } from "@codit/ui/components/dialog";

import { saveDraft } from "@/lib/draft";

type Props = {
  isOpen: boolean;
  onClose: () => void;
  // Gönderilemeyen mesaj. Görsel isteğinde yoktur.
  draft?: { id: string; text: string };
};

const TRIAL = {
  title: "Sohbete devam etmek için üye ol",
  description:
    "Bugünkü ücretsiz mesajını kullandın. Üye olunca bu sohbet hesabına eklenir ve yazdığın mesaj gönderilir.",
};
const IMAGE = {
  title: "Görsel oluşturmak için üye ol",
  description: "Görseller üyelere açık. Üye olunca bu sohbet hesabına eklenir.",
};

export function SignupDialog({ isOpen, onClose, draft }: Props) {
  const signup = useRef<HTMLAnchorElement>(null);
  const save = () => draft && saveDraft(draft.id, draft.text);
  const texts = draft ? TRIAL : IMAGE;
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
        {draft && (
          <p className="text-center text-xs text-muted-foreground">
            Üye olmadan yarın bir mesaj daha yazabilirsin.
          </p>
        )}
      </DialogContent>
    </Dialog>
  );
}
