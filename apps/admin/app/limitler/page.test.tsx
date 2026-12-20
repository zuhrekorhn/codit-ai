// Kota ve limitler sayfasının testleri.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { spendingLimits } from "@/test/limits";

import Page from "./page";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));
vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

beforeEach(() => {
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(cleanup);

const SPENDING = "/v1/admin/billing/spending-limits";
const TRIAL = "/v1/admin/account/trial-settings";
const CHAT = "/v1/admin/chat/limits";

async function open(answers: { [path: string]: () => Response } = {}) {
  const trial = { is_open: true, messages_per_device: 1, messages_per_ip: 10, daily_cap: 2_000 };
  const all: typeof answers = {
    [SPENDING]: () => Response.json(spendingLimits()),
    [TRIAL]: () => Response.json(trial),
    [CHAT]: () => Response.json({ answers_per_minute: 20 }),
    ...answers,
  };
  servers.service = (request: Request) => all[new URL(request.url).pathname]!();
  render(await Page());
}

const down = () => problem(503, "service_unavailable");
const fieldOf = (name: string) =>
  screen.getByText(name).nextElementSibling!.textContent!.replaceAll("\u00a0", " ");
const gauge = (name: string) => screen.getByRole("meter", { name: `${name} sınırın dolan kısmı` });

test("ayrılan tutar da dolan kısma sayılır", async () => {
  await open();

  expect(gauge("Genel").getAttribute("aria-valuenow")).toBe("50");
  expect(gauge("Ücretsiz kullanım").getAttribute("aria-valuenow")).toBe("10");
  expect(screen.getByText(/süren cevaplar için ayrıldı/).textContent).toMatch(/^0,50/);
  expect(screen.getByText(/sıfırlanır/).textContent).toMatch(/21 Aralık 2026 00:00/);
  expect(fieldOf("Ücretsiz harcamada misafirlerin payı")).toBe("0,05 $");
  expect(fieldOf("Bir üyenin hoş geldin kredisiyle günlük sınırı")).toBe("0,10 $");
});

test.each([
  ["sınırı aşan", { limit_cost: 100, spent_cost: 150, reserved_cost: 0 }],
  ["sıfır yapılan", { limit_cost: 0, spent_cost: 0, reserved_cost: 0 }],
])("%s kullanım dolu görünür", async (_, total) => {
  await open({ [SPENDING]: () => Response.json(spendingLimits({ total })) });
  expect(gauge("Genel").getAttribute("aria-valuenow")).toBe("100");
  expect(screen.getByText(/Sınır doldu/)).toBeDefined();
});

test("servislerin ayarındaki sınırlar görünür", async () => {
  await open();
  expect(fieldOf("Misafir sohbeti")).toBe("Açık");
  expect(fieldOf("Bir cihaz")).toBe("Günde 1 mesaj");
  expect(fieldOf("Bütün misafirler")).toBe("Günde 2.000 mesaj");
  expect(fieldOf("Bir üye")).toBe("Dakikada 20 cevap");
});

test("bir servis okunamazsa diğerlerinin değerleri yine görünür", async () => {
  await open({ [SPENDING]: down, [CHAT]: down });
  expect(screen.getByRole("alert").textContent).toMatch(/Harcama sınırları şu an okunamıyor/);
  expect(fieldOf("Bir IP adresi")).toBe("Günde 10 mesaj");
  expect(screen.getByText(/^Şu an okunamıyor/)).toBeDefined();
});
