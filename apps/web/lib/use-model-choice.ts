// Sohbette hangi modelin seçili olduğu. null: otomatik seçim.
import { browserClient } from "@codit/api-client/browser";
import { useRef, useState } from "react";

import { changeModel } from "./conversation";

export type ModelChoice = ReturnType<typeof useModelChoice>;

// conversationId null ise sohbet henüz açılmamıştır, seçim ilk soruyla birlikte gider.
export function useModelChoice(
  workspaceId: string | null,
  conversationId: string | null,
  first: string | null,
) {
  const [modelId, setModelId] = useState(first);
  const [failedCode, setFailedCode] = useState<string | null>(null);
  // Sunucudaki seçim. Kaydedilemeyen seçim buna geri döner.
  const savedId = useRef(first);
  const lastSave = useRef<Promise<unknown>>(Promise.resolve());

  async function choose(next: string | null) {
    setModelId(next);
    setFailedCode(null);
    if (!conversationId || !workspaceId) {
      savedId.current = next;
      return;
    }
    // Kayıtlar sırayla gider, yoksa arka arkaya yapılan iki seçimden ilki sonuncu olabilirdi.
    const save = lastSave.current.then(() =>
      changeModel(browserClient(), workspaceId, conversationId, next),
    );
    lastSave.current = save;
    const code = await save;
    if (!code) savedId.current = next;
    else if (lastSave.current === save) {
      setModelId(savedId.current);
      setFailedCode(code);
    }
  }

  // Soru, yeni seçim kaydedilmeden gitseydi eski modelle cevaplanırdı.
  function whenSaved() {
    return lastSave.current;
  }

  return { modelId, failedCode, choose, whenSaved };
}
