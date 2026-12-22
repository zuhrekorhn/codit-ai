"use client";
// "Yayına al" düğmesi ve onay penceresi. Pencerede yayındakiyle fark, not ve uzunluk görünür.
import type { SystemPrompt } from "@codit/api-client";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { Button } from "@codit/ui/components/button";

import { budgetText, NO_IMAGE, NO_SEARCH } from "@/lib/prompt-text";
import { publishPrompt } from "@/lib/save-prompt";

import { ConfirmDialog } from "./confirm-dialog";
import { VersionDiff } from "./prompt-diff";

type Props = { prompt: SystemPrompt; live: SystemPrompt | undefined; maxTokens: number };

// Hiç yayına girmemiş sürümün soru seti sonucu yoksa pencere açılmaz, nedeni düğmenin altında yazar.
export function PublishPrompt({ prompt, live, maxTokens }: Props) {
  const router = useRouter();
  const openerRef = useRef<HTMLButtonElement>(null);
  const [isOpen, setIsOpen] = useState(false);
  const [isBlocked, setIsBlocked] = useState(false);
  const needsEval = !prompt.was_live && !prompt.eval_note;

  function open() {
    if (needsEval) return setIsBlocked(true);
    setIsOpen(true);
  }

  return (
    <div className="flex flex-col items-end gap-1">
      <Button ref={openerRef} onClick={open}>
        {prompt.was_live ? "Yeniden yayına al" : "Yayına al"}
      </Button>
      <p role="alert" className="max-w-64 text-right text-sm text-destructive empty:hidden">
        {isBlocked && "Önce aşağıya soru setinin sonucunu yaz."}
      </p>
      {isOpen && (
        <ConfirmDialog
          title={`${prompt.version} yayına alınsın mı?`}
          description={`Yeni cevaplar hemen bu sürümle yazılır, süren cevaplar ${live ? live.version : "eski sürüm"} ile biter. Geri dönmek için eski sürümü yeniden yayına alabilirsin.`}
          confirmText="Yayına al"
          action={() => publishPrompt(prompt.version)}
          onDone={() => {
            setIsOpen(false);
            router.refresh();
          }}
          onClose={() => setIsOpen(false)}
          returnFocus={() => openerRef.current}
        >
          <dl className="flex flex-col gap-2 text-sm">
            <div>
              <dt className="text-muted-foreground">Not</dt>
              <dd>{prompt.note}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Uzunluk</dt>
              <dd>{budgetText(prompt.tokens, maxTokens)}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">İnternette arama</dt>
              <dd>{prompt.search_text === null ? NO_SEARCH : "Arama bölümü var."}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Yazıyla görsel isteme</dt>
              <dd>{prompt.image_text === null ? NO_IMAGE : "Görsel bölümü var."}</dd>
            </div>
          </dl>
          {live && (
            <div className="max-h-64 overflow-y-auto">
              <VersionDiff before={live} after={prompt} />
            </div>
          )}
        </ConfirmDialog>
      )}
    </div>
  );
}
