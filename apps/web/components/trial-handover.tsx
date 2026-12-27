// Misafirken yazılan sohbetin giriş yapan kişinin hesabına geçmesi (ADR 0014).
"use client";
import { type ReactNode, useEffect, useEffectEvent, useRef, useState } from "react";

import { Button } from "@codit/ui/components/button";
import { Dialog, DialogContent } from "@codit/ui/components/dialog";

import { confirmDraft, forgetDrafts } from "@/lib/draft";
import { claimTrial, forgetTrial } from "@/lib/start-trial";

import { pathOf } from "./sidebar";

type Props = {
  // Girişi başlatan yarım mesajın kimliği. Yoksa giriş yapan, sohbeti yazan kişi olmayabilir.
  draftId: string | undefined;
  // Üyenin sohbet ekranı.
  children: ReactNode;
};

export function TrialHandover({ draftId, children }: Props) {
  return draftId ? (
    <Claiming draftId={draftId}>{children}</Claiming>
  ) : (
    <AskOwner>{children}</AskOwner>
  );
}

// İki sekme aynı anda dönebilir. Kilit onları sıraya sokar, yoksa mesajı alan sekme sohbetin
// kimliğini öğrenememiş olan olabilirdi ve mesaj yeni bir sohbete giderdi.
async function claimAndOpen(draftId?: string) {
  if (!navigator.locks) return claimOnly(draftId);
  return await navigator.locks.request("codit_claim", () => claimOnly(draftId));
}

// Sohbet bağlanınca açılacak sayfa. Bağlanamadıysa false döner.
async function claimOnly(draftId?: string) {
  const claimed = await claimTrial();
  if (!claimed) return false;
  if (draftId) confirmDraft(draftId, claimed.conversation_id);
  // Çerezler değişti, sayfa sunucudan baştan açılır.
  window.location.replace(pathOf(claimed.conversation_id));
  return true;
}

function Claiming({ draftId, children }: { draftId: string; children: ReactNode }) {
  const [state, setState] = useState<"claiming" | "failed" | "skipped">("claiming");
  const isAsked = useRef(false);

  async function claim() {
    setState("claiming");
    if (!(await claimAndOpen(draftId))) setState("failed");
  }

  const claimOnce = useEffectEvent(() => {
    if (isAsked.current) return;
    isAsked.current = true;
    void claimAndOpen(draftId).then((isDone) => !isDone && setState("failed"));
  });
  useEffect(() => claimOnce(), []);

  if (state === "skipped") return children;
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-4 p-6 text-center">
      {state === "claiming" ? (
        <p role="status" className="animate-pulse text-sm text-muted-foreground">
          Sohbetin hesabına ekleniyor
        </p>
      ) : (
        <>
          <p role="alert">Sohbetin şu an hesabına eklenemedi. Yazdığın mesaj duruyor.</p>
          <Button onClick={() => void claim()}>Tekrar dene</Button>
          <Button variant="ghost" onClick={() => setState("skipped")}>
            Şimdilik geç
          </Button>
        </>
      )}
    </main>
  );
}

// Ortak bir bilgisayarda önceki sohbeti başka biri yazmış olabilir. Pencere kapatılırsa sayfa
// yeniden açılınca bir daha sorulur. Sohbet ekranı cevaptan sonra kurulur, yoksa önceki kişinin
// yarım kalan mesajını kutuya yazardı.
function AskOwner({ children }: { children: ReactNode }) {
  const [isOpen, setIsOpen] = useState(true);
  const [state, setState] = useState<"idle" | "working" | "failed">("idle");

  async function answer(isMine: boolean) {
    setState("working");
    if (isMine) {
      if (!(await claimAndOpen())) setState("failed");
      return;
    }
    forgetDrafts();
    if (await forgetTrial()) setIsOpen(false);
    else setState("failed");
  }

  if (!isOpen) return children;
  return (
    <Dialog open onOpenChange={setIsOpen}>
      <DialogContent
        title="Bu tarayıcıdaki sohbet senin mi?"
        description="Giriş yapılmadan önce burada bir sohbet yazılmış. Seninse hesabına ekleyebilirsin. Değilse bu tarayıcıdan kaldırılır."
      >
        {state === "failed" && (
          <p role="alert" className="text-sm text-destructive">
            İşlem tamamlanamadı. Yeniden dener misin?
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button
            variant="outline"
            disabled={state === "working"}
            onClick={() => void answer(false)}
          >
            Benim değil
          </Button>
          <Button disabled={state === "working"} onClick={() => void answer(true)}>
            Hesabıma ekle
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
