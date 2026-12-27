// Abonelik paketleri sayfasının testleri. Pencere components/edit-offer.test.tsx'te denenir.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { plan } from "@/test/offers";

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

const PLANS = "/v1/admin/billing/plans";
const PACKS = "/v1/admin/billing/credit-packs";
const menu = (items: unknown[], rate = 1000) => Response.json({ items, credits_per_usd: rate });

async function open(answers: { [path: string]: () => Response } = {}) {
  const pack = { ...plan({ id: "e1", name: "Ek paket" }), features: undefined };
  const all: typeof answers = {
    [PLANS]: () => menu([plan()]),
    [PACKS]: () => menu([pack]),
    ...answers,
  };
  servers.service = (request: Request) => all[new URL(request.url).pathname]!();
  render(await Page());
}

const table = (name: string) => within(screen.getByRole("region", { name }));
const cells = (list: string, name: RegExp) =>
  [...table(list).getByRole("rowheader", { name }).parentElement!.children].map((cell) =>
    cell.textContent!.replaceAll("\u00a0", " "),
  );

test("planın fiyatı, kredisi, maliyeti ve kalan para yazar", async () => {
  const pro = plan({ id: "p2", name: "Pro", features: ["image"], is_active: true });
  await open({ [PLANS]: () => menu([plan(), pro]) });

  expect(cells("Aylık planlar", /Temel/)).toEqual([
    "TemelSatışa kapalı",
    "10,00 $",
    "6.000 kredi",
    "6,00 $",
    "1,80 $",
    "Düzenle",
  ]);
  expect(cells("Aylık planlar", /Pro/)[0]).toBe("ProGörsel dahilSatışa açık");
  expect(cells("Ek kredi paketleri", /Ek paket/)[0]).toBe("Ek paketSatışa kapalı");
});

test("kredi bugünkü oranla yazılır, maliyeti aynı kalır", async () => {
  await open({ [PLANS]: () => menu([plan()], 2000) });
  expect(cells("Aylık planlar", /Temel/).slice(2, 5)).toEqual(["12.000 kredi", "6,00 $", "1,80 $"]);
});

test("vergi ve komisyondan sonra zarar ettiren fiyat belli olur", async () => {
  await open({ [PLANS]: () => menu([plan({ millicredits: 9_000_000 })]) });
  expect(cells("Aylık planlar", /Temel/)[4]).toBe("−1,20 $ (zarar)");
});

test("liste boşsa yine eklenebilir", async () => {
  await open({ [PLANS]: () => menu([]) });
  expect(screen.getByText("Plan yok.")).toBeDefined();
  expect(screen.getByRole("button", { name: "Plan ekle" })).toBeDefined();
});

test("planlar okunamazsa ek paketler yine görünür", async () => {
  await open({ [PLANS]: () => problem(503, "service_unavailable") });
  expect(screen.getByText(/Planlar şu an okunamıyor/).role).toBe("alert");
  expect(cells("Ek kredi paketleri", /Ek paket/)).toHaveLength(6);
});
