// Kör okuma sayfasının testleri.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { EvalReading, EvalReadingItem } from "@codit/api-client";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";

import Page from "./page";

const router = vi.hoisted(() => ({ refresh: vi.fn() }));
vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("next/navigation", async (original) => ({
  ...(await original<typeof import("next/navigation")>()),
  useRouter: () => router,
}));

let sent: { path: string; body: unknown }[];
let onSend: () => Response;

beforeEach(() => {
  vi.clearAllMocks();
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  // jsdom kaydırmayı bilmez.
  Element.prototype.scrollIntoView = vi.fn();
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
  sent = [];
  onSend = () => new Response(null, { status: 204 });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const pair = (id: string, changes: Partial<EvalReadingItem> = {}): EvalReadingItem => ({
  id: `pair:${id}`,
  kind: "pair",
  prompt: `Soru ${id}`,
  expected: [],
  left: `**Sol** ${id}`,
  right: `Sağ ${id}`,
  decision: null,
  ...changes,
});
const FACT = pair("f", { id: "left:f", kind: "fact", expected: ["1923"], right: null });

async function open(items: EvalReadingItem[], reply?: () => Response) {
  const reading: EvalReading = {
    id: "o1",
    eval_set: "tr-tasks-v1",
    created_at: "2026-12-22T09:00:00Z",
    finished_at: null,
    compared_runs: null,
    items,
  };
  servers.service = () => reply?.() ?? Response.json(reading);
  render(await Page({ params: Promise.resolve({ id: "o1" }), searchParams: Promise.resolve({}) }));
  vi.stubGlobal("fetch", async (request: Request) => {
    const text = await request.text();
    sent.push({ path: new URL(request.url).pathname, body: text ? JSON.parse(text) : null });
    return onSend();
  });
}

const click = (name: RegExp) =>
  act(async () => void fireEvent.click(screen.getByRole("button", { name })));
const press = (key: string, more: KeyboardEventInit = {}) =>
  act(async () => void fireEvent.keyDown(window, { key, ...more }));
const question = () => screen.getByRole("region", { name: "Soru" }).textContent;

test("cevaplar biçimli ve model adı olmadan yan yana durur", async () => {
  await open([pair("1")]);

  expect(question()).toBe("Soru 1");
  expect(screen.getByRole("region", { name: "A" }).querySelector("strong")!.textContent).toBe(
    "Sol",
  );
  expect(screen.getByRole("region", { name: "B" }).textContent).toContain("Sağ 1");
});

test("okuma ilk kararsız cevaptan sürer, karar kaydedilince sonrakine geçer", async () => {
  await open([pair("1", { decision: "left" }), pair("2"), FACT]);
  expect(question()).toBe("Soru 2");

  await click(/B daha iyi/);

  expect(sent).toEqual([
    {
      path: "/api/v1/admin/eval-readings/o1/decisions/pair%3A2",
      body: { decision: "right" },
    },
  ]);
  expect(question()).toBe("Soru f");
  expect(screen.getByText("Beklenen cevap: 1923")).toBeDefined();
  expect(screen.queryByRole("region", { name: "B" })).toBeNull();
});

test("karar klavyeyle verilir, kısayol tuşları ve basılı tutma sayılmaz", async () => {
  await open([pair("1"), FACT]);
  await press("1", { ctrlKey: true });
  await press("1", { repeat: true });
  await press("9");
  expect(sent).toEqual([]);

  await press("2");
  await press("3");
  expect(sent.map(({ body }) => body)).toEqual([{ decision: "equal" }, { decision: "unknown" }]);
});

test("kaydedilemeyen kararda aynı soruda kalınır", async () => {
  await open([pair("1"), pair("2")]);
  onSend = () => problem(500, "internal_error");
  await click(/Eşit/);

  expect(screen.getByRole("alert").textContent).toBe("Karar kaydedilemedi. Yeniden dene.");
  expect(question()).toBe("Soru 1");
});

test("bitmeden önce geri dönülüp karar değiştirilir, sonra okuma bitirilir", async () => {
  await open([pair("1"), pair("2")]);
  await click(/A daha iyi/);
  await click(/A daha iyi/);
  expect(screen.getByText(/Bütün cevapları okudun/)).toBeDefined();

  await click(/Önceki/);
  expect(question()).toBe("Soru 2");
  expect(screen.getByRole("button", { name: /A daha iyi/ }).getAttribute("aria-pressed")).toBe(
    "true",
  );
  await click(/Eşit/);
  onSend = () => Response.json({});
  await click(/Okumayı bitir/);

  expect(sent.at(-1)!.path).toBe("/api/v1/admin/eval-readings/o1/finish");
  expect(router.refresh).toHaveBeenCalledTimes(1);
});

test("seti değişen okuma sürdürülemez", async () => {
  await open([], () => problem(409, "eval_set_changed"));
  expect(screen.getByRole("alert").textContent).toMatch(/okuma sürdürülemez/);
});

test("olmayan okumanın sayfası açılmaz", async () => {
  await expect(open([], () => problem(404, "not_found"))).rejects.toMatchObject({
    digest: expect.stringContaining("404"),
  });
});

test("bitmiş okumadan sonuca gidilir", async () => {
  const runs = { baseline_run_id: "r1", challenger_run_id: "r2" };
  await open([], () =>
    Response.json({
      id: "o1",
      finished_at: "2026-12-22T10:00:00Z",
      compared_runs: runs,
      items: [],
    }),
  );

  const link = screen.getByRole("link", { name: "Sonucu gör" });
  expect(link.getAttribute("href")).toBe("/soru-setleri/karsilastir?mevcut=r1&aday=r2");
});
