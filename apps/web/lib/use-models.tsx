// Modellerin adları ve seçilebilenlerin listesi. Seçici de cevaplar da buradan okur.
import type { ModelSummary } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { loadModel, loadModels } from "./models";

type Models = {
  // Seçilebilen modeller. null ise okunamamıştır.
  selectable: ModelSummary[] | null;
  refresh: () => Promise<void>;
  nameOf: (id: string) => string | undefined;
  // Listede olmayan modelin adını okur.
  lookUp: (id: string) => Promise<void>;
};

const ModelsContext = createContext<Models | null>(null);

type Props = {
  // Sayfayla birlikte gelen liste.
  first: ModelSummary[] | null;
  children: ReactNode;
};

export function ModelsProvider({ first, children }: Props) {
  const [selectable, setSelectable] = useState(first);
  const [closedNames, setClosedNames] = useState<Record<string, string>>({});
  // Aynı modelle yazılmış on cevap tek istek gönderir.
  const asked = useRef(new Set<string>());

  // Okunamazsa eski liste kalır.
  const refresh = useCallback(async () => {
    const models = await loadModels(browserClient());
    if (models) setSelectable(models);
  }, []);

  const lookUp = useCallback(async (id: string) => {
    if (asked.current.has(id)) return;
    asked.current.add(id);
    const model = await loadModel(browserClient(), id);
    if (model) setClosedNames((names) => ({ ...names, [id]: model.display_name }));
    else asked.current.delete(id);
  }, []);

  const value = useMemo(() => {
    const nameOf = (id: string) =>
      selectable?.find((model) => model.id === id)?.display_name ?? closedNames[id];
    return { selectable, refresh, nameOf, lookUp };
  }, [selectable, closedNames, refresh, lookUp]);

  return <ModelsContext value={value}>{children}</ModelsContext>;
}

export function useModels() {
  const models = useContext(ModelsContext);
  if (!models) throw new Error("ModelsProvider yok");
  return models;
}

// Seçili model eklenen görseli okuyabilir mi? "none": hiçbir model okuyamıyor. Otomatik seçimde
// sunucu okuyabilen bir model bulur.
export function useImageSupport(modelId: string | null): "ready" | "blocked" | "none" {
  const { selectable } = useModels();
  if (!selectable) return "ready";
  const able = selectable.filter((model) => model.can_see_images);
  if (able.length === 0) return "none";
  return modelId === null || able.some(({ id }) => id === modelId) ? "ready" : "blocked";
}

// Modelin ekranda görünen adı. Henüz bilinmiyorsa undefined döner ve okunmaya başlar.
export function useModelName(id: string | null | undefined) {
  const { nameOf, lookUp } = useModels();
  const name = id ? nameOf(id) : undefined;
  useEffect(() => {
    if (id && name === undefined) void lookUp(id);
  }, [id, name, lookUp]);
  return name;
}
