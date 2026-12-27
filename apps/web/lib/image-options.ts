// Görsel modunun ayarları, adları ve yaklaşık kredisi.
import { creditsOf, type ImageOptions, type MediaEstimate } from "@codit/api-client";
import { browserClient } from "@codit/api-client/browser";
import { useCallback, useEffect, useState } from "react";

export type Aspect = ImageOptions["aspect"];
export type Quality = ImageOptions["quality"];

export const DEFAULT_IMAGE: ImageOptions = { aspect: "square", quality: "medium" };
// Menüde seçilebilen oranlar. Geniş ve uzun yalnızca mesaja boyut yazılınca kullanılır.
export const ASPECTS: Aspect[] = ["square", "landscape", "portrait"];
export const QUALITIES: Quality[] = ["low", "medium"];

export const ASPECT_NAMES: Record<Aspect, string> = {
  square: "Kare",
  landscape: "Yatay",
  portrait: "Dikey",
  wide: "Geniş",
  tall: "Uzun",
};
export const QUALITY_NAMES: Record<Quality, string> = { low: "Düşük", medium: "Orta" };

export function optionsText({ aspect, quality }: ImageOptions) {
  return `${ASPECT_NAMES[aspect]} · ${QUALITY_NAMES[quality]}`;
}

// Yukarı, bir ondalığa yuvarlanır. 1 dolar 1.000 krediyken 351 milikredi "~0,4 kredi" olur.
const tenthsOf = (millicredits: number, rate: number) =>
  Math.ceil(creditsOf(millicredits * 10, rate)) / 10;

export function estimateText(millicredits: number, rate: number) {
  const tenths = tenthsOf(millicredits, rate);
  return `~${tenths.toLocaleString("tr-TR", { minimumFractionDigits: 1 })} kredi`;
}

// Biten görselin altındaki yazı. Kesin tutarı arayüz bilmiyor.
export function spentText({ estimated_millicredits }: MediaEstimate, rate: number) {
  return `Yaklaşık ${estimateText(estimated_millicredits, rate).slice(1)} harcandı.`;
}

export function estimateTip(estimate: MediaEstimate, rate: number) {
  const most = tenthsOf(estimate.max_reserved_millicredits, rate);
  const amount = most.toLocaleString("tr-TR", { maximumFractionDigits: 1 });
  return (
    `Yaklaşık tutar. Başlarken en fazla ${amount} kredi ayrılır, kalanı geri döner. ` +
    "Reddedilirse ya da oluşturulamazsa kredi düşmez."
  );
}

const ESTIMATE_TIMEOUT_MS = 10_000;

// Her oranın iki kalitedeki tutarını, görsel modu açılınca ya da sohbette biten bir
// görsel varken bir kez alır. Geniş ve uzun oran
// menüde yoktur ama biten görselin tutarı için gerekir. Tutar alınamazsa gösterilmez, gönderme
// yine açıktır.
export function useImageEstimates(workspaceId: string | null, isOn: boolean) {
  const [estimates, setEstimates] = useState<Map<string, MediaEstimate>>(new Map());
  useEffect(() => {
    if (!workspaceId || !isOn) return;
    let isLeft = false;
    const aspects = Object.keys(ASPECT_NAMES) as Aspect[];
    const all = aspects.flatMap((aspect) => QUALITIES.map((quality) => ({ aspect, quality })));
    void Promise.all(all.map((options) => fetchEstimate(workspaceId, options))).then((found) => {
      if (isLeft) return;
      const known = found.filter((estimate) => estimate !== null);
      setEstimates(new Map(known.map((estimate) => [keyOf(estimate.options), estimate])));
    });
    return () => void (isLeft = true);
  }, [workspaceId, isOn]);
  return useCallback((options: ImageOptions) => estimates.get(keyOf(options)) ?? null, [estimates]);
}

async function fetchEstimate(workspaceId: string, options: ImageOptions) {
  try {
    const { data } = await browserClient().GET("/v1/workspaces/{workspace_id}/media/estimate", {
      signal: AbortSignal.timeout(ESTIMATE_TIMEOUT_MS),
      params: { path: { workspace_id: workspaceId }, query: { kind: "image", ...options } },
    });
    return data ?? null;
  } catch {
    return null;
  }
}

function keyOf({ aspect, quality }: ImageOptions) {
  return `${aspect}/${quality}`;
}
