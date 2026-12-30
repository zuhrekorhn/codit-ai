// Testlerin kullandığı örnek sistem durumu. Değişiklik verilmezse her şey çalışıyor.
import type { ServiceHealth, SystemHealth } from "@codit/api-client";

const SERVICES = ["account", "chat", "model", "billing", "usage", "media-jobs"] as const;

export function serviceHealth(
  name: ServiceHealth["name"],
  changes: Partial<ServiceHealth> = {},
): ServiceHealth {
  const publishes = name !== "billing" && name !== "usage";
  return {
    name,
    status: "ok",
    database: "ok",
    redis: name === "chat" || name === "model" ? "ok" : null,
    publishes_events: publishes,
    outbox: publishes ? { waiting: 0, held: 0, oldest_delay_seconds: 0 } : null,
    ...changes,
  };
}

export function systemHealth(changes: Partial<SystemHealth> = {}): SystemHealth {
  return {
    checked_at: "2026-12-30T12:00:05Z",
    services: SERVICES.map((name) => serviceHealth(name)),
    workers: SERVICES.map((name) => ({ name: `${name}-worker` as const, status: "ok" })),
    dependencies: (["postgresql", "redis", "rabbitmq", "litellm", "keycloak"] as const).map(
      (name) => ({ name, status: "ok" }),
    ),
    queues: (["chat", "billing", "usage", "media-jobs"] as const).map((service) => ({
      service,
      status: "ok",
      waiting: 0,
      dead_lettered: 0,
    })),
    ...changes,
  };
}
