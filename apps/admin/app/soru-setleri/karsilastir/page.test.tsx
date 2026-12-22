// Karşılaştırma sayfasının testleri.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { EvalComparison } from "@codit/api-client";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { evalAnswer, evalRun } from "@/test/evals";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model } from "@/test/models";

import Page from "./page";

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("next/navigation", async (original) => ({
  ...(await original<typeof import("next/navigation")>()),
  useRouter: () => router,
}));

beforeEach(() => {
  vi.clearAllMocks();
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const comparison = (changes: Partial<EvalComparison> = {}): EvalComparison => ({
  eval_set: "tr-general-v1",
  baseline: {
    run: evalRun({ id: "r1", reasoning_effort: "none" }),
    correct: 120,
    invented: 9,
    unknown: 1,
    review: 0,
  },
  challenger: {
    run: evalRun({ id: "r2", model_id: "m2", cost: 30_000_000 }),
    correct: 134,
    invented: 4,
    unknown: 2,
    review: 0,
  },
  scored_margin: 11,
  read_margin: 12,
  reading: {
    id: "o1",
    item_count: 40,
    decided_count: 40,
    finished_at: "2026-12-22T10:00:00Z",
    votes: { baseline: 15, challenger: 18, equal: 7 },
  },
  blockers: [],
  winner: "challenger",
  ...changes,
});

async function open(reply: () => Response) {
  servers.service = (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === "/v1/admin/eval-comparisons") return reply();
    if (pathname === "/v1/admin/eval-runs/r1/answers") {
      const hidden = evalAnswer({ question_id: "own-1", scoring: "blind", prompt: "Kör soru" });
      const items = [
        evalAnswer({ prompt: "Aynı soru" }),
        evalAnswer({ question_id: "math-2" }),
        hidden,
      ];
      return Response.json({ items });
    }
    if (pathname === "/v1/admin/eval-runs/r2/answers") {
      const wrong = evalAnswer({ question_id: "math-2", outcome: "wrong", answer: "**145**" });
      const hidden = evalAnswer({ question_id: "own-1", scoring: "blind", outcome: null });
      return Response.json({ items: [evalAnswer(), wrong, hidden] });
    }
    const items = [
      model({ id: "m1", display_name: "Luna" }),
      model({ id: "m2", display_name: "Terra" }),
    ];
    return Response.json({ items });
  };
  const searchParams = Promise.resolve({ mevcut: "r1", aday: "r2" });
  render(await Page({ params: Promise.resolve({}), searchParams }));
}
const ready = (changes?: Partial<EvalComparison>) => open(() => Response.json(comparison(changes)));
const cells = (name: RegExp) =>
  within(screen.getByRole("row", { name }))
    .getAllByRole("cell")
    .map((cell) => cell.textContent!.replaceAll("\u00a0", " "));

test("aday kazanınca adı ve iki sınavın sayıları görünür", async () => {
  await ready();

  expect(screen.getByText("Aday kazandı: Terra, prompt v6, düşünme: Kısa")).toBeDefined();
  expect(cells(/^Doğru/)).toEqual(["120/160", "134/160"]);
  expect(cells(/^Uydurma/)).toEqual(["9", "4"]);
  expect(cells(/^Okumada seçilen \(7 soru eşit\)/)).toEqual(["15", "18"]);
  expect(cells(/^Sınavın tutarı/)).toEqual(["0,0268 $", "0,3000 $"]);
  expect(screen.queryByRole("button", { name: /oku/i })).toBeNull();
});

test("aday yeterince önde değilse bugünkü seçeneğin kaldığı yazar", async () => {
  await ready({ winner: "baseline" });

  expect(screen.getByText(/^Bugünkü seçenek kalıyor: Luna/)).toBeDefined();
  expect(screen.getByText(/fark şans olabilir/)).toBeDefined();
});

test("okuma bitmeden karar ve ara sonuç yoktur, okumaya devam edilir", async () => {
  const reading = { ...comparison().reading!, decided_count: 12, finished_at: null, votes: null };
  await ready({ winner: null, blockers: ["unread"], reading });
  expect(screen.getByText("Henüz karar yok")).toBeDefined();
  expect(cells(/^Okumada seçilen/)).toEqual(["Okuma bitmedi", "Okuma bitmedi"]);

  const send = vi.fn<(request: Request) => Promise<Response>>();
  vi.stubGlobal("fetch", send);
  send.mockResolvedValue(Response.json({ id: "o1" }, { status: 201 }));
  const button = screen.getByRole("button", { name: "Okumaya devam et (12/40)" });
  await act(async () => void fireEvent.click(button));

  expect(await send.mock.calls[0]![0].json()).toEqual({
    baseline_run_id: "r1",
    challenger_run_id: "r2",
  });
  expect(router.push).toHaveBeenCalledWith("/soru-setleri/okuma/o1");
});

test("cevapsız sorusu olan sınavda okuma önerilmez", async () => {
  await ready({ winner: null, blockers: ["incomplete", "unread"], reading: null });

  expect(screen.getByText(/O sınavı yeniden başlat/)).toBeDefined();
  expect(screen.queryByRole("button", { name: /oku/i })).toBeNull();
});

test("yalnızca sonucu farklı sorular görünür, okunacak cevaplar gizli kalır", async () => {
  await ready();

  const list = screen.getByRole("region", { name: "Sonucu farklı olan sorular (1)" });
  expect(list.textContent).toContain("Bugünkü: Doğru");
  expect(list.textContent).toContain("Aday: Yanlış");
  expect(list.querySelector("strong")!.textContent).toBe("145");
  expect(document.body.textContent).not.toContain("Kör soru");
});

test("karşılaştırılamayan sınavlarda nedeni yazar", async () => {
  await open(() => problem(409, "eval_reading_reversed"));
  const link = screen.getByRole("link", { name: "O karşılaştırmayı aç" });
  expect(link.getAttribute("href")).toBe("/soru-setleri/karsilastir?mevcut=r2&aday=r1");
  cleanup();

  await open(() => problem(409, "eval_set_changed"));
  expect(screen.getByRole("alert").textContent).toMatch(/Setin dosyası/);
  cleanup();

  await open(() => problem(422, "validation_failed"));
  expect(screen.getByRole("alert").textContent).toMatch(/karşılaştırılamaz/);
});

test("bütün cevapları okunan sette puan ve farklar yazmaz", async () => {
  const { baseline } = comparison();
  const run = evalRun({ id: "r1", scored: { ...baseline.run.scored!, question_count: 0 } });
  await ready({ baseline: { ...baseline, run } });

  expect(screen.getByText(/bütün cevapları okunarak puanlanır/)).toBeDefined();
  expect(screen.queryByRole("row", { name: /^Doğru/ })).toBeNull();
  expect(screen.queryByRole("region", { name: /Sonucu farklı/ })).toBeNull();
});
