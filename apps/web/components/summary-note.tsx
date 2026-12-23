// Mesajların arasındaki "Düşünceler toplandı" yazısı ve basınca açılan özet.
import { useEffect, useState } from "react";

import { Dialog, DialogContent } from "@codit/ui/components/dialog";
import { Markdown } from "@codit/markdown";

import { loadSummary } from "@/lib/use-conversation-context";

const LINE =
  "flex items-center gap-3 text-sm text-muted-foreground before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border";

export function Gathering() {
  return (
    <p role="status" className={LINE}>
      <span className="animate-pulse motion-reduce:animate-none">Düşünceler toplanıyor</span>
    </p>
  );
}

export function Gathered({ onOpen }: { onOpen: () => void }) {
  return (
    <div className={LINE}>
      <button
        type="button"
        className="rounded-sm underline-offset-4 hover:text-foreground hover:underline"
        title="Özeti göster"
        onClick={onOpen}
      >
        Düşünceler toplandı
      </button>
    </div>
  );
}

type Props = { workspaceId: string; conversationId: string; isOpen: boolean; onClose: () => void };

export function SummaryDialog({ isOpen, onClose, ...ids }: Props) {
  return (
    <Dialog open={isOpen} onOpenChange={(open) => !open && onClose()}>
      <DialogContent
        title="Düşünceler"
        description="Modele eski mesajların yerine bu özet gidiyor. Mesajların sohbette duruyor."
        className="max-h-[85dvh] max-w-2xl"
      >
        <Summary {...ids} />
      </DialogContent>
    </Dialog>
  );
}

// Pencere her açıldığında yeniden okunur, özet bu arada uzamış olabilir.
function Summary({ workspaceId, conversationId }: { workspaceId: string; conversationId: string }) {
  const [text, setText] = useState<string | null>();
  useEffect(() => {
    void loadSummary(workspaceId, conversationId).then(setText);
  }, [workspaceId, conversationId]);

  if (text === undefined) {
    return (
      <p role="status" className="animate-pulse text-sm text-muted-foreground">
        Özet açılıyor
      </p>
    );
  }
  if (text === null) {
    return (
      <p role="alert" className="text-sm text-destructive">
        Özet açılamadı. Biraz sonra yeniden dene.
      </p>
    );
  }
  return (
    <div tabIndex={0} className="min-h-0 overflow-y-auto text-sm leading-6 outline-none">
      <Markdown text={text} isStreaming={false} />
    </div>
  );
}
