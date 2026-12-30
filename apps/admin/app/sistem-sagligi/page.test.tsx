// Sistem sağlığı sayfasının testleri.
import type { SystemHealth } from "@codit/api-client";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { serviceHealth, systemHealth } from "@/test/system-health";

import Page from "./page";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  refresh.mockClear();
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

async function open(changes: Partial<SystemHealth> = {}) {
  servers.service = () => Response.json(systemHealth(changes));
  render(await Page());
}

const row = (table: string, name: RegExp) =>
  within(screen.getByRole("region", { name: table })).getByRole("row", { name });
const inSummary = () => within(screen.getByText(/^Son kontrol/).closest("section")!);

test("her şey çalışıyorsa bunu ve son kontrolün saatini Türkiye saatiyle yazar", async () => {
  await open();

  expect(inSummary().getByRole("heading", { name: "Her şey çalışıyor" })).toBeDefined();
  expect(screen.getByText("Son kontrol 15:00:05")).toBeDefined();
  expect(inSummary().queryByRole("listitem")).toBeNull();
});

test("kapanan servisi, worker'ı ve işlenemeyen olayı ayrı ayrı söyler", async () => {
  const { services, workers, queues } = systemHealth();
  await open({
    services: services.map((service) =>
      service.name === "billing"
        ? { ...service, status: "unreachable", database: "unknown" }
        : service,
    ),
    workers: workers.map((worker) =>
      worker.name === "account-worker" ? { ...worker, status: "unreachable" } : worker,
    ),
    queues: queues.map((queue) =>
      queue.service === "usage" ? { ...queue, status: "degraded", dead_lettered: 4 } : queue,
    ),
  });

  expect(inSummary().getByRole("heading", { name: "3 sorun var" })).toBeDefined();
  expect(
    inSummary()
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual([
    "Kredi ve abonelik: servis cevap vermiyor.",
    "Üyelik: arka plan süreci (account-worker) kapalı.",
    "Kullanım kayıtları: işlenemeyen 4 olay var.",
  ]);
  expect(row("Servisler", /^Kredi ve abonelik/).textContent).toContain("Ulaşılamıyor");
  expect(row("Servisler", /^Üyelik/).textContent).toContain("Kapalı");
});

test("servisin neden sorunlu olduğunu yazar", async () => {
  const outbox = { waiting: 7, held: 0, oldest_delay_seconds: 660 };
  await open({
    services: [serviceHealth("chat", { status: "degraded", redis: "unreachable", outbox })],
  });

  expect(
    screen.getByText("Sohbet: servis Redis'e ulaşamıyor, olaylarını 11 dakikadır gönderemiyor."),
  ).toBeDefined();
  expect(row("Servisler", /^Sohbet/).textContent).toMatch(/7$/);
});

test("okunamayan sayı 0 değil bilinmiyor, giden kutusu olmayan servis yok yazar", async () => {
  const { workers, queues } = systemHealth();
  await open({
    services: [
      serviceHealth("account", { outbox: null, status: "degraded" }),
      serviceHealth("usage"),
    ],
    workers: workers.map((worker) => ({ ...worker, status: "unknown" })),
    queues: queues.map((queue) => ({
      ...queue,
      status: "unknown",
      waiting: null,
      dead_lettered: null,
    })),
  });

  expect(row("Servisler", /^Üyelik/).textContent).toMatch(/BilinmiyorBilinmiyor$/);
  expect(row("Servisler", /^Kullanım/).textContent).toMatch(/Yok$/);
  expect(row("Olay kuyrukları", /^Sohbet/).textContent).toBe("SohbetBilinmiyorBilinmiyor");
  expect(screen.getByText(/durumu öğrenilemedi/)).toBeDefined();
});

test("yalnızca durumu bilinmeyen parça varsa her şey çalışıyor demez", async () => {
  const { workers } = systemHealth();
  await open({ workers: workers.map((worker) => ({ ...worker, status: "unknown" })) });

  expect(screen.getByRole("heading", { name: "Durum tam bilinmiyor" })).toBeDefined();
});

test("15 saniyede bir yenilenir", async () => {
  await open();

  vi.advanceTimersByTime(14_000);
  expect(refresh).not.toHaveBeenCalled();
  vi.advanceTimersByTime(1_000);
  expect(refresh).toHaveBeenCalledTimes(1);
});

test("usage cevap vermezse söyler ve yeniden denemeyi sürdürür", async () => {
  servers.service = () => problem(503, "service_unavailable");
  render(await Page());

  expect(screen.getByText(/Kullanım servisine şu an ulaşılamıyor/)).toBeDefined();
  vi.advanceTimersByTime(15_000);
  expect(refresh).toHaveBeenCalledTimes(1);
});
