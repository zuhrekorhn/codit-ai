// Sohbette hangi modelin seçili olduğu. null: otomatik seçim.
import { browserClient } from "@codit/api-client/browser";

import { changeModel } from "./conversation";
import { useSavedChoice } from "./use-saved-choice";

export function useModelChoice(
  workspaceId: string | null,
  conversationId: string | null,
  first: string | null,
) {
  const { value: modelId, ...choice } = useSavedChoice(
    first,
    workspaceId && conversationId
      ? (next) => changeModel(browserClient(), workspaceId, conversationId, next)
      : null,
  );
  return { modelId, ...choice };
}
