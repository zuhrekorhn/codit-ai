// Raporların indirilmesi. Satırların kendisi page.test.tsx'te, dosyanın biçimi lib/csv.test.ts'te.
import { NextRequest } from "next/server";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model } from "@/test/models";
import { modelUsage, usageDay, usageSummary } from "@/test/usage";

import { GET, HEAD } from "./route";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-18T13:00:00Z") });
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(() => void vi.useRealTimers());

const RECORD = "/v1/admin/account/report-downloads";
const SPEED = { measured_count: 20, p50_ms: 4_700, p95_ms: 20_600 };
const FEW = { measured_count: 5, p50_ms: 7_500, p95_ms: 8_900 };
const ANSWERS: Record<string, () => Response> = {
  "/v1/admin/models": () =>
    Response.json({ items: [model({ id: "luna", display_name: "Luna", provider: "openai" })] }),
  "/v1/admin/usage/summary": () =>
    Response.json(
      usageSummary(
        {},
        {
          days: [usageDay("2026-12-18", { request_count: 3, failed_count: 1 })],
          models: [modelUsage("luna", { request_count: 3, failed_count: 1 })],
        },
      ),
    ),
  "/v1/admin/usage/performance": () =>
    Response.json({
      totals: { chat: SPEED, media: FEW },
      days: [{ date: "2026-12-18", chat: SPEED, media: FEW }],
      models: [{ model_id: "luna", ...SPEED }],
      failures: [],
      cancelled_count: 0,
    }),
  "/v1/admin/usage/workspaces": () =>
    Response.json({
      members: [
        { workspace_id: "w1", request_count: 2, failed_count: 0, total_cost: 12_345_600 },
        { workspace_id: "w2", request_count: 1, failed_count: 0, total_cost: 0 },
      ],
      other_members: { member_count: 0, request_count: 0, failed_count: 0, total_cost: 0 },
      trial: { request_count: 0, failed_count: 0, total_cost: 0 },
      deleted: { request_count: 0, failed_count: 0, total_cost: 0 },
    }),
  "/v1/admin/account/workspaces": () =>
    Response.json({
      items: [
        { id: "w1", owner: { user_id: "u1", display_name: "=Zeynep", is_deleted: false } },
        { id: "w2", owner: { user_id: "u2", display_name: "Can", is_deleted: true } },
      ],
    }),
  [RECORD]: () => new Response(null, { status: 204 }),
};

// records: yazılan indirme kayıtlarının gövdeleri.
function download(
  query: string,
  changes: Record<string, () => Response> = {},
  records: Promise<unknown>[] = [],
  headers: Record<string, string> = {},
) {
  servers.service = (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === RECORD) records.push(request.clone().json());
    return { ...ANSWERS, ...changes }[pathname]!();
  };
  return GET(new NextRequest(`http://panel/analitik/indir?${query}`, { headers }));
}

// text() baştaki işareti (BOM) atar.
const linesOf = async (response: Response) => (await response.text()).trimEnd().split("\r\n");

test("gün raporu seçilen aralığın adıyla iner ve saklanmaz", async () => {
  const response = await download("rapor=gun&baslangic=2026-12-17&bitis=2026-12-18");

  expect(response.headers.get("content-disposition")).toBe(
    'attachment; filename="analitik-gun-2026-12-17_2026-12-18.csv"',
  );
  expect(response.headers.get("cache-control")).toBe("no-store");
  // Beş ölçümlük görselin yavaş süresi boştur.
  expect((await linesOf(response))[1]).toBe("2026-12-18;3;1;33,33;4,7;20,6;20;7,5;;5");
});

test("model ve kullanıcı raporu, silinmiş hesabın adı ve formül olmadan iner", async () => {
  expect((await linesOf(await download("rapor=model")))[1]).toBe("Luna;3;1;33,33;4,7;20,6;20");
  expect(await linesOf(await download("rapor=kullanici"))).toEqual([
    "Kullanıcı;İstek;Hata;Hata oranı (%);Bize maliyeti (USD)",
    "'=Zeynep;2;0;0;0,123456",
    "Silinmiş hesaplar;1;0;0;0",
  ]);
});

test("veri tam okunamazsa dosya inmez, sayfa bunu söyler", async () => {
  const broken = () => problem(500, "internal_error");
  for (const [report, path] of [
    ["gun", "/v1/admin/usage/performance"],
    ["model", "/v1/admin/models"],
    ["kullanici", "/v1/admin/account/workspaces"],
  ]) {
    const response = await download(`rapor=${report}&aralik=7-gun`, { [path!]: broken });
    expect(response.status).toBe(303);
    expect(response.headers.get("location")).toBe("/analitik?aralik=7-gun&indirme=olmadi");
  }
});

test("kullanıcı raporu inmeden önce kimin indirdiği yazılır", async () => {
  const sent: Promise<unknown>[] = [];
  const response = await download(
    "rapor=kullanici&baslangic=2026-12-17&bitis=2026-12-18",
    {},
    sent,
  );

  expect(response.status).toBe(200);
  expect(await Promise.all(sent)).toEqual([{ from: "2026-12-17", to: "2026-12-18" }]);
});

test("kayıt yazılamazsa kullanıcı raporu inmez", async () => {
  const failures = [
    () => problem(500, "internal_error"),
    () => problem(403, "forbidden"),
    () => {
      throw new Error("bağlantı koptu");
    },
  ];
  for (const failure of failures) {
    const response = await download("rapor=kullanici&aralik=7-gun", { [RECORD]: failure });
    expect(response.status).toBe(303);
    expect(response.headers.get("location")).toBe("/analitik?aralik=7-gun&indirme=olmadi");
    expect(await response.text()).toBe("");
  }
});

test("veri okunamadıysa ve adsız raporlarda kayıt yazılmaz", async () => {
  const sent: Promise<unknown>[] = [];
  const broken = () => problem(500, "internal_error");
  await download("rapor=kullanici", { "/v1/admin/account/workspaces": broken }, sent);
  await download("rapor=gun", {}, sent);
  await download("rapor=model", {}, sent);

  expect(sent).toEqual([]);
});

test("başka siteden gelen bağlantı ve HEAD isteği dosya vermez, kayıt yazmaz", async () => {
  const sent: Promise<unknown>[] = [];
  for (const site of ["cross-site", "same-site"]) {
    const response = await download("rapor=kullanici", {}, sent, { "sec-fetch-site": site });
    expect(response.headers.get("location")).toBe("/analitik");
  }
  expect(HEAD().status).toBe(405);
  expect(sent).toEqual([]);

  const own = await download("rapor=kullanici", {}, sent, { "sec-fetch-site": "same-origin" });
  expect(own.status).toBe(200);
  expect(sent).toHaveLength(1);
});

test("admin olmayan ve tanınmayan rapor sayfaya döner", async () => {
  expect((await download("rapor=yok")).headers.get("location")).toBe("/analitik");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "forbidden" });
  expect((await download("rapor=kullanici")).headers.get("location")).toBe("/analitik");
});
