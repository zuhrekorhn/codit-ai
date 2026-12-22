// Yeni sınav formunun testleri.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { evalRun } from "@/test/evals";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { imageModel, knownModel, model, systemPrompt } from "@/test/models";

import Page from "./page";

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));
vi.mock("next/navigation", async (original) => ({
  ...(await original<typeof import("next/navigation")>()),
  useRouter: () => router,
}));

type Reply = () => Response | Promise<Response>;
let estimated: unknown[];
let started: { key: string | null; body: Record<string, unknown> }[];
let onEstimate: Reply;
let onStart: Reply;

beforeEach(() => {
  vi.clearAllMocks();
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
  estimated = [];
  started = [];
  onEstimate = () =>
    Response.json({ basis: "rough", estimated_cost: 12_000_000, suggested_max_cost: 40_300_000 });
  onStart = () => Response.json(evalRun({ status: "queued" }), { status: 201 });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const BUDGET = {
  spent_this_month: 900_000_000,
  reserved: 0,
  monthly_limit: 1_000_000_000,
  run_limit: 200_000_000,
};
const SETS = ["tr-general-v1", "tr-tasks-v1"].map((name) => ({
  name,
  question_count: 200,
  blind_count: 40,
  task_types: ["math"],
}));

async function open() {
  servers.service = (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === "/v1/admin/eval-sets") return Response.json({ items: SETS, budget: BUDGET });
    if (pathname === "/v1/admin/system-prompts") {
      const items = [systemPrompt({ version: "v2" }), systemPrompt({ is_live: true })];
      return Response.json({
        items,
        max_tokens: 500,
        max_search_tokens: 500,
        max_image_tokens: 1000,
      });
    }
    if (pathname === "/v1/admin/known-models") {
      const gateway_model_name = "openai/luna";
      return Response.json({
        items: [
          knownModel({
            provider: "openai",
            gateway_model_name,
            reasoning_efforts: ["low", "medium"],
          }),
        ],
      });
    }
    return Response.json({
      items: [
        model({
          id: "m1",
          display_name: "Luna",
          provider: "openai",
          gateway_model_name: "luna",
          reasoning_effort: "low",
        }),
        model({
          id: "m2",
          display_name: "Terra",
          provider: "openai",
          gateway_model_name: "terra",
          status: "test",
        }),
        model({ id: "m3", display_name: "Eski", status: "inactive" }),
        imageModel({ display_name: "Görsel" }),
      ],
    });
  };
  render(await Page());
  vi.stubGlobal("fetch", async (request: Request) => {
    const body = (await request.json()) as Record<string, unknown>;
    if (request.url.endsWith("/estimate")) {
      estimated.push(body);
      return onEstimate();
    }
    started.push({ key: request.headers.get("Idempotency-Key"), body });
    return onStart();
  });
}

const click = (element: HTMLElement) => act(async () => void fireEvent.click(element));
const choose = (name: RegExp) => click(screen.getByRole("checkbox", { name }));
const start = () => click(screen.getByRole("button", { name: "Başlat" }));
const limits = () => screen.getAllByLabelText<HTMLInputElement>("Üst sınır ($)");
const text = () => document.body.textContent!.replaceAll("\u00a0", " ");

test("yalnızca kullanılabilen metin modelleri seçilir, tahmin ve sınır görünür", async () => {
  await open();
  expect(screen.getAllByRole("checkbox")).toHaveLength(2);

  await choose(/Luna/);

  expect(estimated).toEqual([
    { eval_set: "tr-general-v1", model_id: "m1", reasoning_effort: "low" },
  ]);
  expect(text()).toContain("Tahmini tutar 0,12 $. Bu ayarla biten sınav olmadığı için kaba");
  expect(limits()[0]!.value).toBe("0,41");
  expect(text()).toContain("En fazla 0,41 $ harcanır, bu ay 1,00 $ kaldı.");
});

test("her model ayrı istekle başlar, sonra liste açılır", async () => {
  await open();
  await choose(/Luna/);
  await choose(/Terra/);
  fireEvent.change(limits()[1]!, { target: { value: "1,5" } });
  await start();

  expect(started.map(({ body }) => body)).toEqual([
    {
      eval_set: "tr-general-v1",
      model_id: "m1",
      reasoning_effort: "low",
      system_prompt_version: "v1",
      max_cost: 41_000_000,
    },
    expect.objectContaining({ model_id: "m2", reasoning_effort: null, max_cost: 150_000_000 }),
  ]);
  expect(started[0]!.key).not.toBe(started[1]!.key);
  expect(router.push).toHaveBeenCalledWith("/soru-setleri");
});

test("bağlantı koparsa aynı anahtarla yeniden denenir, başlayan sınav ikinci kez gitmez", async () => {
  await open();
  await choose(/Luna/);
  await choose(/Terra/);
  onStart = () => {
    if (started.length === 2) throw new TypeError("koptu");
    return Response.json(evalRun(), { status: 201 });
  };
  await start();
  expect(router.push).not.toHaveBeenCalled();
  expect(screen.getByRole("link", { name: "Sınavı aç" })).toBeDefined();
  expect(text()).toContain("Yeniden denersen ikinci sınav başlamaz.");

  await start();
  expect(started.map(({ body }) => body.model_id)).toEqual(["m1", "m2", "m2"]);
  expect(started[2]!.key).toBe(started[1]!.key);
  expect(router.push).toHaveBeenCalledTimes(1);
});

test("aylık sınır yetmezse nedeni yazar, sınır değişince yeni anahtar gider", async () => {
  await open();
  await choose(/Luna/);
  onStart = () => problem(422, "eval_budget_exceeded");
  await start();
  expect(text()).toContain("Bu ayın harcama sınırı yetmiyor.");

  fireEvent.change(limits()[0]!, { target: { value: "0,10" } });
  expect(text()).toContain("bütün soruları sormadan durabilir");
  await start();
  expect(started[1]!.key).not.toBe(started[0]!.key);
});

test("geç gelen tahmin eski ayarın yerine yazılmaz", async () => {
  await open();
  let answer!: (response: Response) => void;
  onEstimate = () => new Promise((resolve) => (answer = resolve));
  await choose(/Luna/);
  onEstimate = () =>
    Response.json({
      basis: "previous_run",
      estimated_cost: 5_000_000,
      suggested_max_cost: 9_000_000,
    });
  await act(async () => {
    fireEvent.change(screen.getByLabelText("Düşünme ayarı"), { target: { value: "medium" } });
  });
  await act(async () =>
    answer(Response.json({ basis: "rough", estimated_cost: 99_000_000, suggested_max_cost: 1 })),
  );

  expect(text()).toContain("Tahmini tutar 0,05 $. Aynı ayarla biten son sınavdan hesaplandı.");
});

test("model seçilmeden ya da yanlış sınırla istek gitmez", async () => {
  await open();
  await start();
  expect(text()).toContain("En az bir model seç.");

  onEstimate = () => problem(500, "internal_error");
  await choose(/Luna/);
  expect(text()).toContain("Tahmini tutar alınamadı.");
  fireEvent.change(limits()[0]!, { target: { value: "2,01" } });
  expect(text()).toContain("Bir sınav en fazla 2,00 $ harcayabilir.");
  await start();
  expect(started).toEqual([]);
});

test("modelin kabul etmediği düşünme ayarı seçilemez, bilinmeyen modelde hepsi görünür", async () => {
  await open();
  await choose(/Luna/);
  await choose(/Terra/);
  const [luna, terra] = screen
    .getAllByLabelText<HTMLSelectElement>("Düşünme ayarı")
    .map((field) => [...field.options].map((option) => option.text));
  expect(luna).toEqual(["Belirtilmedi", "Kısa", "Orta"]);
  expect(terra).toEqual(["Belirtilmedi", "Düşünmesin", "Kısa", "Orta"]);
});
