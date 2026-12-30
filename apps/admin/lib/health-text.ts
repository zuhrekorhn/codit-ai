// Sistem sağlığı sayfasının sözleri: parçaların adları ve sorunların cümleleri.
import type {
  DependencyHealth,
  HealthStatus,
  QueueHealth,
  ServiceHealth,
  SystemHealth,
} from "@codit/api-client";

const NUMBER = new Intl.NumberFormat("tr");
// usage servisindeki sınırla aynı: olay bu kadar gecikince servis sorunlu sayılır.
const DELAY_LIMIT_SECONDS = 300;

export const HEALTH_TEXT: Record<HealthStatus, string> = {
  ok: "Çalışıyor",
  degraded: "Sorunlu",
  unreachable: "Ulaşılamıyor",
  unknown: "Bilinmiyor",
};

export const SERVICE_NAME: Record<ServiceHealth["name"], string> = {
  account: "Üyelik",
  chat: "Sohbet",
  model: "Modeller",
  billing: "Kredi ve abonelik",
  usage: "Kullanım kayıtları",
  "media-jobs": "Görseller",
};

export const DEPENDENCY: Record<DependencyHealth["name"], { name: string; job: string }> = {
  postgresql: { name: "PostgreSQL", job: "Bütün servislerin veritabanı" },
  redis: { name: "Redis", job: "Hız sınırları ve kısa süreli kayıtlar" },
  rabbitmq: { name: "RabbitMQ", job: "Servisler arasındaki olaylar" },
  litellm: { name: "LiteLLM", job: "Yapay zekâ modellerine giden yol" },
  keycloak: { name: "Keycloak", job: "Giriş ve üyelik" },
};

// Worker'ın adı servisinin adıyla başlar.
export const workerOf = (health: SystemHealth, service: ServiceHealth["name"]) =>
  health.workers.find((worker) => worker.name === `${service}-worker`)?.status ?? "unknown";

export const countText = (count: number | null) =>
  count === null ? "Bilinmiyor" : NUMBER.format(count);

export function outboxText({ publishes_events, outbox }: ServiceHealth) {
  if (!publishes_events) return "Yok";
  return countText(outbox && outbox.waiting);
}

// Düzeltilmesi gereken her şey için bir cümle. Durumu bilinmeyenler burada değil, tablolarda yazar.
export function problemsOf(health: SystemHealth): string[] {
  return [
    ...health.dependencies.flatMap(dependencyProblem),
    ...health.services.flatMap(serviceProblem),
    ...health.services
      .filter(({ name }) => workerOf(health, name) === "unreachable")
      .map(({ name }) => `${SERVICE_NAME[name]}: arka plan süreci (${name}-worker) kapalı.`),
    ...health.queues.flatMap(queueProblem),
  ];
}

export const hasUnknown = ({ services, workers, dependencies, queues }: SystemHealth) =>
  [...services, ...workers, ...dependencies, ...queues].some(({ status }) => status === "unknown");

function dependencyProblem({ name, status }: DependencyHealth): string[] {
  const title = DEPENDENCY[name].name;
  if (status === "unreachable") return [`${title}: ulaşılamıyor.`];
  if (status !== "degraded") return [];
  const isShared = name === "postgresql" || name === "redis";
  return [
    isShared
      ? `${title}: bazı servisler ulaşamıyor.`
      : `${title}: cevap veriyor ama hazır olmadığını söylüyor.`,
  ];
}

function serviceProblem(service: ServiceHealth): string[] {
  const title = SERVICE_NAME[service.name];
  if (service.status === "unreachable") return [`${title}: servis cevap vermiyor.`];
  if (service.status !== "degraded") return [];
  const { database, redis, publishes_events, outbox } = service;
  const reasons = [
    database === "unreachable" && "veritabanına ulaşamıyor",
    redis === "unreachable" && "Redis'e ulaşamıyor",
    database === "ok" && publishes_events && !outbox && "bekleyen olaylarını okuyamıyor",
    outbox &&
      outbox.oldest_delay_seconds >= DELAY_LIMIT_SECONDS &&
      `olaylarını ${NUMBER.format(Math.floor(outbox.oldest_delay_seconds / 60))} dakikadır gönderemiyor`,
  ].filter(Boolean);
  return [`${title}: servis ${reasons.join(", ") || "beklenmeyen bir cevap verdi"}.`];
}

function queueProblem({ service, dead_lettered }: QueueHealth): string[] {
  if (!dead_lettered) return [];
  return [`${SERVICE_NAME[service]}: işlenemeyen ${NUMBER.format(dead_lettered)} olay var.`];
}
