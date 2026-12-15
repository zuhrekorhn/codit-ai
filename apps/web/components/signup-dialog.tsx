// Ücretsiz hakkı biten misafire açılan pencere. Yazdığı mesaj girişten sonra gönderilir.
import { useRef } from "react";

import { Button } from "@codit/ui/components/button";
import { Dialog, DialogClose, DialogContent } from "@codit/ui/components/dialog";

import { saveDraft } from "@/lib/draft";

type Props = {
  isOpen: boolean;
  onClose: () => void;
  // Gönderilemeyen mesaj.
  draftId: string;
  text: string;
};

export function SignupDialog({ isOpen, onClose, draftId, text }: Props) {
  const signup = useRef<HTMLAnchorElement>(null);
  const save = () => saveDraft(draftId, text);
  return (
    <Dialog open={isOpen} onOpenChange={(open) => !open && onClose()}>
      <DialogContent
        title="Sohbete devam etmek için üye ol"
        description="Bugünkü ücretsiz mesajını kullandın. Üye olunca bu sohbet hesabına eklenir ve yazdığın mesaj gönderilir."
        // Pencere bağlantıları atlayıp "Şimdi değil"i seçerdi.
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          signup.current?.focus();
        }}
      >
        <div className="flex flex-col gap-2">
          <Button asChild size="lg">
            <a ref={signup} href={`/auth/login?yeni=1&taslak=${draftId}`} onClick={save}>
              Üye ol
            </a>
          </Button>
          <Button asChild size="lg" variant="outline">
            <a href={`/auth/login?taslak=${draftId}`} onClick={save}>
              Hesabım var, giriş yap
            </a>
          </Button>
          <DialogClose asChild>
            <Button size="lg" variant="ghost">
              Şimdi değil
            </Button>
          </DialogClose>
        </div>
        <p className="text-center text-xs text-muted-foreground">
          Üye olmadan yarın bir mesaj daha yazabilirsin.
        </p>
      </DialogContent>
    </Dialog>
  );
}
