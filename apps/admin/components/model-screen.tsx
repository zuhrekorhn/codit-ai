"use client";
// Model sayfası: başlıkta düğmeler, altında son işlemin sonucu ve modelin bilgileri.
// Son deneme burada durur, çünkü açma penceresi de onu gösterir.
import Link from "next/link";
import { type ReactNode, useEffect, useRef, useState } from "react";

import type { AdminModel } from "@codit/api-client";
import { Button } from "@codit/ui/components/button";

import { optionText } from "@/lib/image-options";
import { forgetTry, savedTry } from "@/lib/saved-try";

import { ModelStatus } from "./model-status";
import { Panel } from "./panel";
import { StatusBadge } from "./status-badge";
import { type Attempt, TryButton, TryResult } from "./try-model";

type Props = { model: AdminModel; children?: ReactNode };

export function ModelScreen({ model, children }: Props) {
  // Düzenleme formundan gelindiyse orada yapılan denemeyle başlar.
  const [attempt, setAttempt] = useState<Attempt>(() => savedTry(model.id));
  useEffect(() => forgetTry(model.id), [model.id]);
  // "Model açıldı." gibi bir yazı. Doluyken denemenin sonucu yerine o görünür.
  const [done, setDone] = useState("");
  const noticeRef = useRef<HTMLDivElement>(null);
  // Servis metin modelini ve LiteLLM'deki görsel modelini deniyor. fal henüz bağlı değil.
  const canTry = model.gateway === "litellm" && model.kind !== "video";

  function showAttempt(next: Attempt) {
    setDone("");
    setAttempt(next);
  }

  return (
    <Panel
      current="/modeller"
      back={{ href: "/modeller", name: "Modellere dön" }}
      title={model.display_name}
      badge={<StatusBadge status={model.status} />}
      description={model.code}
      actions={
        <>
          {canTry && <TryButton model={model} attempt={attempt} onAttempt={showAttempt} />}
          <Button asChild variant="outline">
            <Link href={`/modeller/${model.id}/duzenle`}>Düzenle</Link>
          </Button>
          <ModelStatus
            model={model}
            lastTry={canTry ? lastTryText(attempt) : "Bu tür denenemiyor."}
            onDone={setDone}
            noticeRef={noticeRef}
          />
        </>
      }
    >
      {/* Ekran okuyucu sonucu kendiliğinden okusun diye kutu baştan sayfada durur. */}
      <div
        ref={noticeRef}
        role="status"
        tabIndex={-1}
        className="rounded-xl border bg-card px-5 py-4 text-sm wrap-anywhere text-card-foreground outline-none empty:-mt-6 empty:border-0 empty:p-0"
      >
        {done ? <p>{done}</p> : attempt && <TryResult attempt={attempt} model={model} />}
      </div>
      {children}
    </Panel>
  );
}

function lastTryText(attempt: Attempt) {
  if (attempt === null) return "Bu sayfada denemedin.";
  if (attempt === "running") return "Sürüyor.";
  if (!attempt.ok) return attempt.text;
  if (attempt.image) return `Model görsel çizdi (${optionText(attempt.image.option)}).`;
  return attempt.answer.trim() ? "Model cevap verdi." : "Model bağlandı ama metin yazmadı.";
}
