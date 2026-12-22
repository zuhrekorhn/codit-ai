// Soru seti sınavlarının listesinin testleri.
import { act, cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { EvalRun } from "@codit/api-client";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model } from "@/test/models";

import Page from "./page";

const router = vi.hoisted(() => ({ refresh: vi.fn() }));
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
  vi.useRealTimers();
});

const COUNTS = { asking: 0, correct: 127, wrong: 28, unknown: 1, review: 4, blind: 40, failed: 0 };

const run = (changes: Partial<EvalRun> = {}): EvalRun => ({
  id: "r1",
  eval_set: "tr-general-v1",
  model_id: "m1",
  reasoning_effort: "low",
  system_prompt_version: "v6",
  status: "completed",
  max_cost: 100_000_000,
  cost: 2_682_130,
  question_count: 200,
  counts: COUNTS,
  scored: { question_count: 160, invented: 9 },
  median_first_text_ms: 1_200,
  created_by: "u1",
  created_at: "2026-12-22T09:00:00Z",
  started_at: "2026-12-22T09:00:01Z",
  finished_at: "2026-12-22T09:01:00Z",
  ...changes,
});

const BUDGET = {
  spent_this_month: 150_000_000,
  reserved: 50_000_000,
  monthly_limit: 1_000_000_000,
  run_limit: 200_000_000,
};

type Answers = { runs?: () => Response; models?: () => Response; imlec?: string };

async function open(items: EvalRun[], { runs, models, imlec }: Answers = {}) {
  const asked: string[] = [];
  servers.service = (request: Request) => {
    const { pathname, search } = new URL(request.url);
    asked.push(pathname + search);
    if (pathname === "/v1/admin/eval-runs") {
      return runs?.() ?? Response.json({ items, next_cursor: "c&d" });
    }
    if (pathname === "/v1/admin/eval-sets") return Response.json({ items: [], budget: BUDGET });
    const real = model({ id: "m1", display_name: "Luna", gateway_model_name: "gpt-6-luna" });
    return models?.() ?? Response.json({ items: [real, model({ id: "m2" })] });
  };
  const query = imlec === undefined ? {} : { imlec };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));
  return asked;
}

const plain = (text: string | null) => text!.replaceAll("\u00a0", " ");
const cells = (row: number) =>
  within(screen.getAllByRole("row")[row]!)
    .getAllByRole("cell")
    .map((cell) => plain(cell.textContent));

test("sınavın modeli, ayarı, sonucu, hızı ve tutarı görünür", async () => {
  await open([run(), run({ id: "r2", model_id: "m2" })]);

  const [exam, score, speed, cost, status] = cells(1);
  expect(exam).toMatch(/^Lunatr-general-v1, prompt v6, düşünme: Kısa22 Aralık 2026 12:00/);
  expect(score).toBe("127/160 doğru9 uydurma, 1 bilmiyorum4 cevaba bakılacak40 cevap okunacak");
  expect([speed, cost, status]).toEqual(["1,2 sn", "0,0268 $", "Bitti"]);
  expect(cells(2)[3]).toBe("0,0268 $sahte model, gerçek para değil");
});

test("bu ayın harcaması ve sınırdan kalan yazar", async () => {
  await open([]);

  const text = plain(document.body.textContent);
  expect(text).toMatch(/Harcanan1,50 \$, süren sınavlara ayrılan 0,50 \$/);
  expect(text).toMatch(/Aylık sınırdan kalan8,00 \$ \/ 10,00 \$/);
  expect(screen.getByText("Henüz sınav yok.")).toBeDefined();
});

test("yarım kalan sınavda oran değil, kaç sorunun sorulduğu yazar", async () => {
  const counts = { ...COUNTS, correct: 12, wrong: 3, unknown: 0, review: 0, blind: 0 };
  await open([
    run({ status: "budget_reached", counts }),
    run({ id: "r2", counts: { ...COUNTS, blind: 38, failed: 2 } }),
  ]);

  expect(cells(1)[1]).toMatch(/^12 doğru/);
  expect(cells(1)[4]).toBe("Tutar sınırı doldu15/200 soru");
  expect(cells(2)[4]).toBe("Bitti2 soru cevapsız");
});

test("okunarak puanlanan sette ve dosyası değişen sette sıfır puan yazmaz", async () => {
  const counts = { ...COUNTS, correct: 0, wrong: 0, unknown: 0, review: 0, blind: 60 };
  await open([
    run({ counts, scored: { question_count: 0, invented: 0 } }),
    run({ id: "r2", scored: null }),
  ]);

  expect(cells(1)[1]).toBe("Okunarak puanlanır60 cevap okunacak");
  expect(cells(2)[1]).toBe("127 doğruSetin dosyası sonradan değişti");
});

test("yalnızca süren sınav varken sayfa yenilenir", async () => {
  vi.useFakeTimers();
  await open([run()]);
  act(() => void vi.advanceTimersByTime(20_000));
  expect(router.refresh).not.toHaveBeenCalled();
  cleanup();

  await open([run({ status: "running", finished_at: null })]);
  act(() => void vi.advanceTimersByTime(10_000));
  expect(router.refresh).toHaveBeenCalledTimes(2);
});

test("sınavlar sayfa sayfa gezilir, bozuk imleç başa döner", async () => {
  const asked = await open([run()], { imlec: "a+b" });

  expect(asked).toContain("/v1/admin/eval-runs?limit=20&cursor=a%2Bb");
  const older = screen.getByRole("link", { name: "Daha eski sınavlar" });
  expect(older.getAttribute("href")).toBe("/soru-setleri?imlec=c%26d");
  const bad = open([], { runs: () => problem(422, "validation_failed"), imlec: "bozuk" });
  await expect(bad).rejects.toMatchObject({ digest: expect.stringContaining("/soru-setleri;") });
});

test("sınavlar okunamazsa hata, model adları okunamazsa kimlik görünür", async () => {
  await open([run()], { models: () => problem(500, "internal_error") });
  expect(cells(1)[0]).toMatch(/^m1/);
  cleanup();

  await open([], { runs: () => problem(500, "internal_error") });
  expect(screen.queryByText("Henüz sınav yok.")).toBeNull();
  expect(screen.getByRole("link", { name: "Tekrar dene" })).toBeDefined();
});
