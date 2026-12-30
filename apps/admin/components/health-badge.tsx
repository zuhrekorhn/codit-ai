// Bir parçanın durum etiketi: çalışıyor, sorunlu, ulaşılamıyor ya da bilinmiyor. Worker'da
// ulaşılamıyor yerine kapalı yazar, çünkü worker'a istek gitmez, kuyruğunu dinleyip dinlemediğine bakılır.
import type { HealthStatus } from "@codit/api-client";

import { HEALTH_TEXT } from "@/lib/health-text";

import { Badge } from "./status-badge";

const TONE = {
  ok: "success",
  degraded: "warning",
  unreachable: "danger",
  unknown: "muted",
} as const;

export function HealthBadge({ status }: { status: HealthStatus }) {
  return <Badge tone={TONE[status]}>{HEALTH_TEXT[status]}</Badge>;
}

export function WorkerBadge({ status }: { status: HealthStatus }) {
  if (status !== "unreachable") return <HealthBadge status={status} />;
  return <Badge tone={TONE.unreachable}>Kapalı</Badge>;
}
