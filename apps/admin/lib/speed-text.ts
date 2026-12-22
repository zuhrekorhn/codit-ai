// Cevap sürelerinin ekrandaki hali.
import type { Speed } from "@codit/api-client";

const SECONDS = new Intl.NumberFormat("tr", { maximumFractionDigits: 1 });

export const secondsText = (ms: number) => `${SECONDS.format(ms / 1000)}\u00a0sn`;

// Daha az ölçümde "20 cevaptan 1'i" tek bir cevabın süresi olurdu.
export const ENOUGH = 20;

export const typicalText = ({ p50_ms: ms }: Speed) => (ms === null ? "—" : secondsText(ms));

export const slowText = ({ p95_ms: ms, measured_count: count }: Speed) =>
  ms === null || count < ENOUGH ? "—" : secondsText(ms);
