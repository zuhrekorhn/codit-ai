// Bir sorunun cevapları arasında gezme. Diğer sürümler ancak istenince okunur.
import { useState } from "react";

import { browserClient } from "@codit/api-client/browser";
import { loadVersions } from "./conversation";
import type { Answer, Turn } from "./turns";

export function useVersions(workspaceId: string | null, conversationId: string | null, turn: Turn) {
  const [loaded, setLoaded] = useState<Answer[]>([]);
  // null: sohbetin devam ettiği cevap.
  const [viewed, setViewed] = useState<Answer | null>(null);
  const [state, setState] = useState<"idle" | "loading" | "failed">("idle");
  const answer = viewed ?? turn.answer;

  async function show(variant: number) {
    if (variant < 1 || variant > turn.variants || state === "loading") return;
    setState("idle");
    if (variant === turn.answer.variant) return setViewed(null);
    let version = loaded.find((item) => item.variant === variant);
    if (!version && workspaceId && conversationId && turn.seq) {
      setState("loading");
      const versions = await loadVersions(browserClient(), workspaceId, conversationId, turn.seq);
      version = versions?.find((item) => item.variant === variant);
      if (versions) setLoaded(versions);
      setState(version ? "idle" : "failed");
    }
    if (version) setViewed(version);
  }

  function showCurrent() {
    setViewed(null);
    setState("idle");
  }

  return { answer, isFailed: state === "failed", show, showCurrent };
}
