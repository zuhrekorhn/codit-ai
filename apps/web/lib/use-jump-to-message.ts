// Arama sonucundan seçilen mesaja gider. Mesaj ekranda değilse gelene kadar eskileri yükler.
import { useEffect, useEffectEvent, useState } from "react";

import type { Turn } from "./turns";
import type { OlderMessages } from "./use-older-messages";

// Gidilen mesajın arka planı bu kadar süre renkli kalır.
const MARK_MS = 2500;

// nonce: aynı sonuca yeniden basılınca değişir.
export type JumpTarget = { seq: number; nonce: number };

export function useJumpToMessage(
  target: JumpTarget | null,
  turns: Turn[],
  older: OlderMessages,
  showTurn: (key: string) => void,
) {
  // Gidilen ya da vazgeçilen son hedef.
  const [done, setDone] = useState<JumpTarget | null>(null);
  const [marked, setMarked] = useState<{ key: string } | null>(null);
  const isPending = target !== null && target !== done;
  const found = isPending ? turns.find((turn) => turn.seq === target.seq) : undefined;

  // Adreste olmayan bir sıra yazıyorsa sohbet olduğu gibi kalır.
  if (isPending && (found || !older.hasMore)) {
    setDone(target);
    if (found) setMarked({ key: found.key });
  }

  const loadOlder = useEffectEvent(() => void older.load());
  // Her yeni bölümden sonra mesaj hâlâ yoksa bir önceki bölüm yüklenir.
  useEffect(() => {
    if (isPending) loadOlder();
  }, [isPending, target, older.cursor]);

  const show = useEffectEvent(showTurn);
  useEffect(() => {
    if (!marked) return;
    show(marked.key);
    const timer = setTimeout(() => setMarked(null), MARK_MS);
    return () => clearTimeout(timer);
  }, [marked]);

  return {
    markedKey: marked?.key ?? null,
    isLoading: isPending && older.isLoading,
    hasFailed: isPending && older.error !== null,
    // Kullanıcı yeni bir şey yazdı, ekran artık başka yere kaymamalı.
    cancel: () => setDone(target),
  };
}
