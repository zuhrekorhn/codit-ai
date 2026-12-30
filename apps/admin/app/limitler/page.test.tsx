// Kota ve limitler sayfasının testleri.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { spendingLimits } from "@/test/limits";
import { user } from "@/test/users";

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
const WELCOME = "/v1/admin/billing/welcome-credit";
const TRIAL = "/v1/admin/account/trial-settings";
const SIGNUP = "/v1/admin/account/signup-settings";
const CHAT = "/v1/admin/chat/limits";
const UPLOAD = "/v1/admin/media-jobs/upload-settings";

async function open(answers: { [path: string]: () => Response } = {}) {
  const trial = { is_open: true, messages_per_device: 1, messages_per_ip: 10, daily_cap: 2_000 };
  const all: typeof answers = {
    [SPENDING]: () => Response.json(spendingLimits()),
    [WELCOME]: () =>
      Response.json({ is_enabled: true, amount_millicredits: 500_000, credits_per_usd: 1000 }),
    [TRIAL]: () => Response.json(trial),
    [SIGNUP]: () => Response.json({ open_to: "everyone", domains: [] }),
    [CHAT]: () => Response.json({ answers_per_minute: 20, guest_max_characters: 4_000 }),
    [UPLOAD]: () => Response.json({ images_per_hour: 60 }),
    "/v1/admin/users/u1": () => Response.json(user({ email: "zeynep@codit.com" })),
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

test("bir üyenin payı dolar olarak da yazar, yüzde 100 ise sınır yoktur", async () => {
  await open();
  expect(fieldOf("Bir üyenin aynı anda alabileceği cevap")).toBe("3");
  expect(fieldOf("Bir üyenin genel sınırdan günlük payı")).toBe("Sınır yok");
  cleanup();
  await open({ [SPENDING]: () => Response.json(spendingLimits({ workspace_share_percent: 25 })) });
  expect(fieldOf("Bir üyenin genel sınırdan günlük payı")).toBe("%25 (1,25 $)");
});

test("servislerin ayarındaki sınırlar görünür", async () => {
  await open();
  expect(fieldOf("Misafir sohbeti")).toBe("Açık");
  expect(fieldOf("Bir cihaz")).toBe("Günde 1 mesaj");
  expect(fieldOf("Bütün misafirler")).toBe("Günde 2.000 mesaj");
  expect(fieldOf("Bir üye")).toBe("Dakikada 20 cevap");
  expect(fieldOf("Misafirin bir mesajı")).toBe("En fazla 4.000 karakter");
  expect(fieldOf("Bir üyenin yüklemesi")).toBe("Saatte en fazla 60 görsel");
});

test("bir servis okunamazsa diğerlerinin değerleri yine görünür", async () => {
  await open({ [SPENDING]: down, [CHAT]: down });
  expect(screen.getByText(/Harcama sınırları şu an okunamıyor/).role).toBe("alert");
  expect(fieldOf("Yeni üyeye")).toBe("500 kredi veriliyor");
  expect(fieldOf("Bir IP adresi")).toBe("Günde 10 mesaj");
  expect(screen.getByText(/^Şu an okunamıyor/)).toBeDefined();
});

test("hoş geldin kredisinin miktarı ve kaç günde biteceği görünür", async () => {
  await open();
  expect(fieldOf("Yeni üyeye")).toBe("500 kredi veriliyor");
  expect(fieldOf("Üye başına en fazla maliyeti")).toBe("0,50 $");
  expect(screen.getByText(/günde en fazla 100 kredi/).textContent).toMatch(/en az 5 gün/);
});

test("kredi kapalıysa yeni üyenin yazamayacağı görünür", async () => {
  const closed = { is_enabled: false, amount_millicredits: 500_000, credits_per_usd: 1000 };
  await open({ [WELCOME]: () => Response.json(closed) });
  expect(fieldOf("Yeni üyeye")).toBe("Verilmiyor");
  expect(screen.getByText(/kredi vermeden mesaj yazamaz/)).toBeDefined();
});

test("üyenin günlük sınırı 0 ise kredinin kullanılamadığı yazar", async () => {
  const limits = spendingLimits({ free_workspace_limit_cost: 0 });
  await open({ [SPENDING]: () => Response.json(limits) });
  expect(screen.getByText(/bu kredi kullanılamıyor/)).toBeDefined();
});

test("oran değişince sayfadaki bütün krediler yeni orana göre yazılır", async () => {
  const setting = { is_enabled: true, amount_millicredits: 500_000, credits_per_usd: 2000 };
  await open({ [WELCOME]: () => Response.json(setting) });
  expect(fieldOf("1 dolarlık kullanım")).toBe("1 $ = 2.000 kredi");
  expect(fieldOf("Yeni üyeye")).toBe("1.000 kredi veriliyor");
  expect(fieldOf("Üye başına en fazla maliyeti")).toBe("0,50 $");
  expect(screen.getByText(/günde en fazla 200 kredi/).textContent).toMatch(/en az 5 gün/);
});

test("üyelik herkese açıksa öyle yazar", async () => {
  await open();
  expect(fieldOf("Kimler üye olabilir")).toBe("Herkes");
  expect(screen.queryByText("Alan adları")).toBeNull();
});

test("üyelik kısıtlıysa alan adları ve yöneticinin kendi alan adı uyarısı görünür", async () => {
  const limited = { open_to: "domains", domains: ["ortak.com", "ornek.com"] };
  await open({ [SIGNUP]: () => Response.json(limited) });
  expect(fieldOf("Alan adları")).toBe("ortak.com, ornek.com");
  expect(screen.getByText(/\(codit.com\) listede yok/)).toBeDefined();
});
