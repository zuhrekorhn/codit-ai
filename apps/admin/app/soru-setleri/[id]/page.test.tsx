// Tek sınavın sayfasının testleri.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { COUNTS, evalAnswer, evalRun } from "@/test/evals";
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
  vi.unstubAllGlobals();
});

const RUN = "/v1/admin/eval-runs/r1";
type Answers = { run?: () => Response; answers?: () => Response; sonuc?: string };

async function open({ run, answers, sonuc }: Answers = {}) {
  const asked: string[] = [];
  servers.service = (request: Request) => {
    const { pathname } = new URL(request.url);
    asked.push(pathname);
    if (pathname === RUN) return run?.() ?? Response.json(evalRun());
    if (pathname === `${RUN}/answers`) {
      return answers?.() ?? Response.json({ items: [evalAnswer()] });
    }
    if (pathname === "/v1/admin/eval-runs") {
      const items = [
        evalRun(),
        evalRun({ id: "r2", reasoning_effort: "none" }),
        evalRun({ id: "r3", eval_set: "tr-tasks-v1" }),
        evalRun({ id: "r4", status: "cancelled" }),
      ];
      return Response.json({ items, next_cursor: null });
    }
    return Response.json({ items: [model({ id: "m1", display_name: "Luna" })] });
  };
  const params = Promise.resolve({ id: "r1" });
  render(await Page({ params, searchParams: Promise.resolve(sonuc ? { sonuc } : {}) }));
  return asked;
}

const items = () =>
  within(screen.getByRole("main"))
    .queryAllByRole("listitem")
    .map((item) => item.textContent!);
const fieldOf = (name: string) =>
  screen.getByText(name).nextElementSibling!.textContent!.replaceAll("\u00a0", " ");

const MIXED = () =>
  Response.json({
    items: [
      evalAnswer(),
      evalAnswer({ question_id: "fact-1", scoring: "fact", outcome: "wrong", answer: "1950" }),
      evalAnswer({ question_id: "math-2", outcome: "wrong" }),
      evalAnswer({ question_id: "own-1", scoring: "blind", outcome: null, expected: [] }),
      evalAnswer({
        question_id: "own-2",
        status: "failed",
        answer: null,
        outcome: null,
        error_code: "timeout",
      }),
    ],
  });

test("sınavın sonucu, ayarları ve tutarı görünür", async () => {
  await open();

  expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("Luna");
  expect(fieldOf("Puan")).toMatch(/^127\/160 doğru9 uydurma/);
  expect(fieldOf("Tutar")).toBe("0,0268 $, sınırı 1,00 $ (sahte model, gerçek para değil)");
  expect(fieldOf("Ayarlar")).toBe("Sistem promptu v6, düşünme: Kısa");
  expect(screen.queryByRole("button", { name: "Durdur" })).toBeNull();
});

test("uydurma, yanlış, okunacak ve cevapsız sorular ayrı yazar", async () => {
  await open({ answers: MIXED });

  const found = items();
  expect(found[0]).toMatch(/^Doğrumath-1.*Beklenen: 144/);
  expect(found[1]).toMatch(/^Uydurmafact-1/);
  expect(found[2]).toMatch(/^Yanlışmath-2/);
  expect(found[3]).toMatch(/^Okunacakown-1.*model adı gizliyken okunacak/);
  expect(found[4]).toMatch(/^Cevapsızown-2.*Cevap alınamadı: timeout/);
  // Cevaplar kapalı gelir, okunacak cevap yanlışlıkla görülmez.
  for (const part of screen.getAllByRole("group")) {
    expect((part as HTMLDetailsElement).open).toBe(false);
  }
});

test("sorular sonuca göre süzülür, olmayan sonuç yok sayılır", async () => {
  await open({ answers: MIXED, sonuc: "uydurma" });
  expect(items()).toHaveLength(1);
  const link = screen.getByRole("link", { name: "Uydurma 1" });
  expect(link.getAttribute("href")).toBe("/soru-setleri/r1?sonuc=uydurma#cevaplar");
  expect(link.getAttribute("aria-current")).toBe("true");
  expect(screen.queryByRole("link", { name: /Bilmiyorum/ })).toBeNull();
  cleanup();

  await open({ answers: MIXED, sonuc: "belki" });
  expect(items()).toHaveLength(5);
});

test("süren sınav durdurulur, cevapları bitmeden okunmaz", async () => {
  const send = vi.fn<(request: Request) => Promise<Response>>();
  const running = evalRun({ status: "running", counts: { ...COUNTS, asking: 0, blind: 0 } });
  const asked = await open({ run: () => Response.json(running) });
  expect(asked).not.toContain(`${RUN}/answers`);
  expect(screen.getByText("Cevaplar sınav bitince burada görünür.")).toBeDefined();

  vi.stubGlobal("fetch", send);
  send.mockResolvedValue(problem(500, "internal_error"));
  fireEvent.click(screen.getByRole("button", { name: "Durdur" }));
  const confirm = () => screen.getAllByRole("button", { name: "Durdur" }).at(-1)!;
  await act(async () => fireEvent.click(confirm()));
  expect(screen.getByRole("alert").textContent).toMatch(/sınav durmuş olabilir/);
  expect(router.refresh).not.toHaveBeenCalled();

  send.mockResolvedValue(Response.json(evalRun({ status: "cancelled" })));
  await act(async () => fireEvent.click(confirm()));
  const { method, url } = send.mock.calls[1]![0];
  expect([method, new URL(url).pathname]).toEqual(["POST", "/api/v1/admin/eval-runs/r1/cancel"]);
  expect(router.refresh).toHaveBeenCalledTimes(1);
});

test("seti değişen ya da okunamayan cevapların nedeni yazar, özet kalır", async () => {
  await open({ answers: () => problem(409, "eval_set_changed") });
  expect(screen.getByRole("alert").textContent).toMatch(/Setin dosyası bu sınavdan sonra değişti/);
  expect(fieldOf("Set")).toBe("tr-general-v1");
  cleanup();

  await open({ answers: () => problem(500, "internal_error") });
  expect(screen.getByRole("alert").textContent).toMatch(/Cevaplar şu an okunamıyor/);
});

test("olmayan sınavın sayfası açılmaz", async () => {
  await expect(open({ run: () => problem(404, "not_found") })).rejects.toMatchObject({
    digest: expect.stringContaining("404"),
  });
});

test("yalnızca aynı setin bitmiş sınavlarıyla karşılaştırılır", async () => {
  await open();

  const choices = screen.getAllByRole<HTMLOptionElement>("option");
  expect(choices.map(({ value }) => value)).toEqual(["r2"]);
  expect(choices[0]!.textContent).toMatch(/^Luna, prompt v6, düşünme: Düşünmesin/);
  const form = screen.getByRole("button", { name: "Karşılaştır" }).closest("form")!;
  expect(form.getAttribute("action")).toBe("/soru-setleri/karsilastir");
  expect(new FormData(form).get("aday")).toBe("r1");
});
