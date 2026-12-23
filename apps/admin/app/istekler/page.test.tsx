// İstek kayıtları sayfasının testleri. Yazıların kendisi lib/request-text.test.ts dosyasında.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { loadAdmin } from "@/lib/admin";
import { gatewayClient } from "@/lib/bff";
import { problem, servers, startFakeServers } from "@/test/fake-servers";
import { model } from "@/test/models";
import { usageRequest } from "@/test/usage";

import Page from "./page";

vi.mock("@/lib/admin", () => ({ loadAdmin: vi.fn() }));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-18T13:00:00Z") });
  startFakeServers();
  vi.spyOn(console, "error").mockImplementation(() => {});
  const client = gatewayClient("erisim");
  vi.mocked(loadAdmin).mockResolvedValue({ access: "ready", client, userId: "u1" });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const MODEL = "5e1d0000-0000-4000-8000-000000000001";
const answer =
  (items: object[], next_cursor: string | null = null) =>
  () =>
    Response.json({ items, next_cursor });

type Answers = {
  requests?: () => Response;
  models?: () => Response;
  query?: Record<string, string>;
};

let origins: string[] = [];
let excluded: string[] = [];

// Servise giden süzgeçleri döner.
async function open({ requests, models, query = {} }: Answers) {
  let asked = {};
  servers.service = (request: Request) => {
    const { pathname, searchParams } = new URL(request.url);
    if (pathname === "/v1/admin/models") {
      return (
        models?.() ??
        Response.json({
          items: [
            model({
              display_name: "Birinci",
              provider: "openai",
              gateway_model_name: "openai/birinci",
            }),
          ],
        })
      );
    }
    expect(pathname).toBe("/v1/admin/usage/requests");
    asked = Object.fromEntries(searchParams);
    origins = searchParams.getAll("origin");
    excluded = searchParams.getAll("exclude_model_id");
    return (requests ?? answer([usageRequest({ model_id: MODEL })]))();
  };
  render(await Page({ params: Promise.resolve({}), searchParams: Promise.resolve(query) }));
  return asked;
}

const cells = (row: number) =>
  within(screen.getAllByRole("row")[row]!)
    .getAllByRole("cell")
    .map((cell) => cell.textContent!.replaceAll("\u00a0", " "));
const hrefOf = (name: string) => screen.getByRole("link", { name }).getAttribute("href");

test("isteğin zamanı, sahibi, modeli, sonucu, süresi ve tutarı görünür", async () => {
  const failed = { status: "failed", finish_reason: null, error_code: "timeout" } as const;
  const requests = answer([
    usageRequest({ model_id: MODEL }),
    usageRequest({ id: "r2", ...failed, origin: "trial", model_id: null, latency_ms: null }),
  ]);
  const asked = await open({ requests });

  expect(asked).toEqual({ from: "2026-12-01", to: "2026-12-18", limit: "50" });
  expect(cells(1)[0]).toMatch(/^18 Aralık 2026 15:20/);
  expect(cells(1).slice(1)).toEqual(["Üye", "Birinci", "Cevaplandı", "2,4 sn", "0,0123 $"]);
  expect(cells(2).slice(1, 5)).toEqual([
    "Misafir",
    "Model seçilmedi",
    "HataCevap süre sınırını aştı",
    "—",
  ]);
});

test("sahte modelin tutarının gerçek para olmadığı yazar", async () => {
  const models = () => Response.json({ items: [model()] });
  await open({ models, requests: answer([usageRequest({ model_id: MODEL })]) });

  expect(cells(1).at(-1)).toBe("0,0123 $sahte model, gerçek para değil");
});

test("süzgeçler adresten okunur, tarih ve sayfa değişince kalır", async () => {
  const query = { aralik: "7-gun", sonuc: "hata", model: MODEL, imlec: "a+b" };
  const asked = await open({ query, requests: answer([usageRequest()], "c&d") });

  expect(asked).toEqual({
    from: "2026-12-12",
    to: "2026-12-18",
    status: "failed",
    model_id: MODEL,
    limit: "50",
    cursor: "a+b",
  });
  expect(screen.getByLabelText<HTMLSelectElement>("Sonuç").value).toBe("hata");
  expect(screen.getByLabelText<HTMLSelectElement>("Model").value).toBe(MODEL);
  expect(hrefOf("Bu ay")).toBe(`/istekler?aralik=bu-ay&sonuc=hata&model=${MODEL}`);
  const first = `/istekler?aralik=7-gun&sonuc=hata&model=${MODEL}`;
  expect(hrefOf("En yeni kayıtlar")).toBe(first);
  expect(hrefOf("Daha eski kayıtlar")).toBe(`${first}&imlec=c%26d`);
});

test("süzgeç formu tarihi taşır, imleci taşımaz", async () => {
  await open({ query: { baslangic: "2026-12-01", bitis: "2026-12-05", imlec: "a" } });

  const form = screen.getByRole("button", { name: "Uygula" }).closest("form")!;
  expect(Object.fromEntries(new FormData(form))).toEqual({
    baslangic: "2026-12-01",
    bitis: "2026-12-05",
    sonuc: "",
    model: "",
    kisi: "",
    not: "",
  });
});

test("kişi türü ve tutar notu da süzülür, seçiliyken bölümleri açık gelir", async () => {
  const query = { kisi: "kullanici", not: "cost_unknown" };
  const asked = await open({ query });

  expect(asked).toMatchObject({ cost_note: "cost_unknown" });
  expect(origins).toEqual(["member", "trial", "deleted"]);
  expect(screen.getByLabelText<HTMLSelectElement>("İsteği yapan").value).toBe("kullanici");
  expect(screen.getByText("Diğer süzgeçler").closest("details")!.open).toBe(true);
  expect(hrefOf("Son 7 gün")).toBe("/istekler?aralik=7-gun&kisi=kullanici&not=cost_unknown");
  cleanup();

  await open({});
  expect(screen.getByText("Diğer süzgeçler").closest("details")!.open).toBe(false);
});

test("gerçek modeller seçilince sahte modellerin kayıtları istenmez", async () => {
  const items = [
    model({ id: MODEL, provider: "openai", gateway_model_name: "openai/m1" }),
    model({ id: "s1" }),
  ];
  const models = () => Response.json({ items });
  const asked = await open({ models, query: { model: "gercek" } });

  expect(excluded).toEqual(["s1"]);
  expect(asked).not.toHaveProperty("model_id");
  expect(screen.getByLabelText<HTMLSelectElement>("Model").value).toBe("gercek");
  cleanup();

  await open({ models });
  expect(excluded).toEqual([]);
});

test("modeller okunamazsa gerçek modeller süzgeci hata gösterir", async () => {
  const models = () => problem(500, "internal_error");
  const asked = await open({ models, query: { model: "gercek" } });

  expect(asked).toEqual({});
  expect(screen.getByRole("alert")).toBeDefined();
});

test("satıra basınca ayrıntısı ve tahminin nedeni açılır, yeniden basınca kapanır", async () => {
  const request = usageRequest({ fallback_from_model_id: MODEL, cost_notes: ["counted_text"] });
  await open({ requests: answer([request]) });
  const row = screen.getByRole("button", { name: /ayrıntısı$/ });
  expect(row.getAttribute("aria-expanded")).toBe("false");

  fireEvent.click(row);
  expect(row.getAttribute("aria-expanded")).toBe("true");
  expect(screen.getByText("Birinci hata verdi, yedeğe geçildi")).toBeDefined();
  expect(screen.getByText(/sayı metinden tahmin edildi/)).toBeDefined();

  fireEvent.click(row);
  expect(screen.queryByText("Yedeğe geçiş")).toBeNull();
});

test("tanınmayan süzgeç yok sayılır", async () => {
  const asked = await open({ query: { sonuc: "belki", model: "m1", kisi: "x", not: "x" } });
  expect(asked).toEqual({ from: "2026-12-01", to: "2026-12-18", limit: "50" });
});

test("boş liste nedenini söyler", async () => {
  await open({ requests: answer([]) });
  expect(screen.getByText("Bu tarihlerde istek kaydı yok.")).toBeDefined();
  cleanup();

  await open({ requests: answer([]), query: { sonuc: "hata" } });
  expect(screen.getByText(/seçtiğin süzgeçlere uyan kayıt yok/)).toBeDefined();
});

test("kayıtlar okunamazsa boş liste değil hata görünür", async () => {
  await open({ requests: () => problem(500, "internal_error"), query: { sonuc: "hata" } });

  expect(screen.getByText(/Kullanım servisine şu an ulaşılamıyor/)).toBeDefined();
  expect(screen.queryByText(/kayıt yok/)).toBeNull();
  expect(hrefOf("Tekrar dene")).toBe("/istekler?aralik=bu-ay&sonuc=hata");
});

test("bozuk imleç aynı süzgeçlerle listenin başına döner", async () => {
  const bad = () => problem(422, "validation_failed");
  const opened = open({ requests: bad, query: { sonuc: "hata", imlec: "bozuk" } });
  await expect(opened).rejects.toMatchObject({
    digest: expect.stringContaining("/istekler?aralik=bu-ay&sonuc=hata;"),
  });
});

test("model adları okunamazsa kimlikleri yazar, seçili model süzgeçte kalır", async () => {
  await open({ models: () => problem(500, "internal_error"), query: { model: MODEL } });

  expect(cells(1)[2]).toBe(MODEL);
  expect(screen.getByLabelText<HTMLSelectElement>("Model").value).toBe(MODEL);
});

test("uygun olmayan tarihte servise gidilmez", async () => {
  const asked = await open({ query: { baslangic: "2026-12-05", bitis: "2026-12-01" } });

  expect(asked).toEqual({});
  expect(screen.getByText("Başlangıç tarihi bitişten sonra olamaz.")).toBeDefined();
});

test("bir ölçümün istekleri açılır ve süzgeç kaldırılabilir", async () => {
  const asked = await open({ query: { kisi: "olcum", olcum: "Uzun sohbet" } });

  expect(asked).toMatchObject({ origin: "script", run_name: "Uzun sohbet" });
  expect(screen.getByRole("option", { name: "Bütün ölçümler" })).toBeDefined();
});
