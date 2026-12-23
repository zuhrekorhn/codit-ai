// Testlerin kullandığı modeller.
import type { ModelSummary } from "@codit/api-client";

import { META } from "./sse";

export function testModel(id: string, display_name: string): ModelSummary {
  return {
    id,
    display_name,
    code: id,
    provider: "openai",
    kind: "text",
    capabilities: [],
    context_window: 1000,
    can_see_images: false,
  };
}

// Sahte cevapları yazan model.
export const ANSWERING = testModel(META.model_id, "Cevaplayan model");
