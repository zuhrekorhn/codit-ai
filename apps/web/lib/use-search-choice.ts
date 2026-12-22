// Sohbette web aramasının açık olup olmadığı. Açık olsa da ne zaman aranacağına model karar verir.
import { browserClient } from "@codit/api-client/browser";

import { changeSearch } from "./conversation";
import { useModels } from "./use-models";
import { useSavedChoice } from "./use-saved-choice";

const CAPABILITY = "web_search";

export function useSearchChoice(
  workspaceId: string | null,
  conversationId: string | null,
  first: boolean,
) {
  const { value: isOn, ...choice } = useSavedChoice(
    first,
    workspaceId && conversationId
      ? (next) => changeSearch(browserClient(), workspaceId, conversationId, next)
      : null,
  );
  return { isOn, ...choice };
}

// Menüde arama nasıl görünsün? "hidden": hiçbir model arayamıyor. "blocked": seçilen model arayamıyor.
export function useSearchSupport(modelId: string | null): "ready" | "blocked" | "hidden" {
  const { selectable } = useModels();
  if (!selectable) return "ready";
  const able = selectable.filter(({ capabilities }) => capabilities.includes(CAPABILITY));
  if (able.length === 0) return "hidden";
  return modelId === null || able.some(({ id }) => id === modelId) ? "ready" : "blocked";
}
