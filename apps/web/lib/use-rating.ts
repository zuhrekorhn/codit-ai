// Cevabın beğenilmesi. Seçim ekranda hemen görünür, sunucuya arkada kaydedilir.
import type { Rating } from "@codit/api-client";
import { useRef, useState } from "react";

import { browserClient } from "@codit/api-client/browser";
import { rateAnswer } from "./conversation";
import type { Answer } from "./turns";

// Misafir cevabı beğenemez, onda workspaceId null'dur.
export function useRating(workspaceId: string | null, answer: Answer) {
  // Bu ekranda yapılan seçimler, cevabın kimliğine göre. Her sürümün seçimi ayrıdır.
  const [chosen, setChosen] = useState<Record<string, Rating>>({});
  const [failed, setFailed] = useState<{ id: string; code: string } | null>(null);
  // Kaydedilmekte olan cevaplar ve kullanıcının onlar için son istediği seçim.
  const wanted = useRef(new Map<string, Rating>());
  const { id } = answer;
  // null bir seçimdir (geri alındı), undefined ise bu ekranda seçim yapılmadığını söyler.
  const choice = id ? chosen[id] : undefined;
  const rating = choice === undefined ? (answer.rating ?? null) : choice;

  async function rate(next: Rating) {
    if (!id || !workspaceId) return;
    setFailed(null);
    setChosen((all) => ({ ...all, [id]: next }));
    const isSaving = wanted.current.has(id);
    wanted.current.set(id, next);
    // Süren istek bitince son seçim gönderilir. İkisi birden gitseydi geç varan eski seçim kalırdı.
    if (isSaving) return;
    let saved = rating;
    while (wanted.current.get(id) !== saved) {
      const sending = wanted.current.get(id) ?? null;
      const code = await rateAnswer(browserClient(), workspaceId, id, sending);
      if (code) {
        const last = saved;
        setChosen((all) => ({ ...all, [id]: last }));
        setFailed({ id, code });
        break;
      }
      saved = sending;
    }
    wanted.current.delete(id);
  }

  return { rating, rate, failedCode: failed && failed.id === id ? failed.code : null };
}
