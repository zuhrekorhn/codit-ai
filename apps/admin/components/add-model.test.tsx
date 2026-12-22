// Model ekleme formunun testleri. Panelin sunucusuna giden istek taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { model } from "@/test/models";

import { AddModel } from "./add-model";

const router = vi.hoisted(() => ({ push: vi.fn(), refresh: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  vi.clearAllMocks();
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const VALID = {
  "Sistemdeki sabit adı": "yeni-model",
  "Kullanıcının göreceği ad": " Yeni model ",
  Sağlayıcı: "anthropic",
  "Sağlayıcıdaki model adı": "fake-new",
  "Bağlam penceresi (token)": "128.000",
  "Cevabın en fazla uzunluğu (token)": "4096",
  "Düşünme ayarı": "unset",
  "Okuma ücreti (giriş)": "3,5",
  "Yazma ücreti (çıkış)": "15",
};

const input = (label: string) => screen.getByLabelText<HTMLInputElement>(label);
const save = () => fireEvent.click(screen.getByRole("button", { name: "Ekle" }));

function fill(changes: Partial<Record<keyof typeof VALID, string>> = {}) {
  render(<AddModel />);
  for (const [label, value] of Object.entries({ ...VALID, ...changes })) {
    fireEvent.change(input(label), { target: { value } });
  }
}

function errorOf(label: string) {
  const ids = input(label).getAttribute("aria-describedby")?.split(" ") ?? [];
  const error = ids.map((id) => document.getElementById(id)).find((e) => e?.dataset.error);
  return error?.textContent ?? null;
}

const problem = (status: number, code: string, errors?: object[]) =>
  Response.json({ code, errors }, { status });

test("alanlar konularına göre bölümlere ayrılır", () => {
  render(<AddModel />);

  const sections = screen.getAllByRole("heading", { level: 2 });
  expect(sections.map((heading) => heading.textContent)).toEqual([
    "Kimlik",
    "Sınırlar ve yetenekler",
    "Fiyat",
  ]);
});

test("model bütün bilgileriyle eklenir ve kendi sayfası açılır", async () => {
  send.mockResolvedValue(Response.json(model({ id: "m9" }), { status: 201 }));
  fill();
  fireEvent.click(screen.getByRole("checkbox", { name: "Araç kullanma (tools)" }));
  save();

  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/modeller/m9"));
  expect(router.refresh).toHaveBeenCalled();
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("POST");
  expect(new URL(request.url).pathname).toBe("/api/v1/admin/models");
  expect(await request.json()).toEqual({
    code: "yeni-model",
    display_name: "Yeni model",
    provider: "anthropic",
    gateway: "litellm",
    gateway_model_name: "fake-new",
    kind: "text",
    capabilities: ["tools"],
    context_window: 128_000,
    max_output_tokens: 4096,
    reasoning_effort: null,
    price: {
      input_per_mtok: 350_000_000,
      output_per_mtok: 1_500_000_000,
      cache_read_per_mtok: null,
      cache_write_per_mtok: null,
      web_search_per_call: null,
      unit: null,
      unit_price: null,
    },
  });
});

test("boş formda her zorunlu alanın hatası yazar, odak ilk alana gider", () => {
  render(<AddModel />);
  save();

  for (const label of Object.keys(VALID)) expect(errorOf(label), label).not.toBeNull();
  expect(errorOf("Önbellekten okuma")).toBeNull();
  expect(document.activeElement).toBe(input("Kullanıcının göreceği ad"));
  expect(send).not.toHaveBeenCalled();
});

test.each(["Yeni", "yeni model", "-yeni", "yeni_model", "çok"])(
  "'%s' kod olarak kabul edilmez",
  (code) => {
    fill({ "Sistemdeki sabit adı": code });
    save();

    expect(errorOf("Sistemdeki sabit adı")).toMatch(/küçük harf, rakam ve tire/);
    expect(send).not.toHaveBeenCalled();
  },
);

// fal metin modeli sunmuyor. Görseli de görsel başına ücretlendiriyor, form onu eklemiyor.
test("sağlayıcılar arasında fal.ai yoktur", () => {
  render(<AddModel />);

  const names = [...screen.getByLabelText<HTMLSelectElement>("Sağlayıcı").options];
  expect(names.map((option) => option.text)).toEqual([
    "Seç",
    "Anthropic",
    "OpenAI",
    "Google",
    "DeepSeek",
  ]);
});

test.each([
  // Önceki denemenin cevabı kaybolduysa model zaten eklenmiş olabilir.
  [409, "model_code_taken", undefined, "Sistemdeki sabit adı", /önce model listesine bak/],
  [409, "gateway_model_taken", undefined, "Sağlayıcıdaki model adı", /başka bir model kullanıyor/],
  [
    422,
    "validation_failed",
    [{ field: "code", code: "x" }],
    "Sistemdeki sabit adı",
    /kabul etmedi/,
  ],
  [
    422,
    "validation_failed",
    [{ field: "price.input_per_mtok", code: "x" }],
    "Okuma ücreti (giriş)",
    /kabul etmedi/,
  ],
])("servisin %d %s hatası alanında yazar", async (status, code, errors, label, text) => {
  send.mockResolvedValue(problem(status, code, errors));
  fill();
  save();

  await waitFor(() => expect(errorOf(label)).toMatch(text));
  await waitFor(() => expect(document.activeElement).toBe(input(label)));
  expect(input("Sağlayıcı").value).toBe("anthropic");
  expect(router.push).not.toHaveBeenCalled();
});

test.each([
  [401, "unauthenticated", /Yazdıkların duruyor/],
  [422, "kind_mismatch", /kabul etmedi/],
  [502, "service_unavailable", /eklenmiş olabilir/],
])("%d %s formun altında yazar, yazılanlar durur", async (status, code, text) => {
  send.mockResolvedValue(problem(status, code));
  fill();
  save();

  expect((await screen.findByRole("alert")).textContent).toMatch(text);
  expect(input("Sistemdeki sabit adı").value).toBe("yeni-model");
  // İstek kendiliğinden tekrarlanmaz.
  expect(send).toHaveBeenCalledTimes(1);
});

test("eklerken ve sayfa açılırken ikinci istek gitmez", async () => {
  let answer!: (response: Response) => void;
  send.mockReturnValue(new Promise((resolve) => (answer = resolve)));
  fill();
  const button = screen.getByRole("button", { name: "Ekle" });
  fireEvent.click(button);
  fireEvent.click(button);
  await act(async () => answer(Response.json(model(), { status: 201 })));
  fireEvent.click(button);

  expect(send).toHaveBeenCalledTimes(1);
});

test("bağlantı koptuktan sonra yeniden denenebilir", async () => {
  send.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  fill();
  save();
  expect((await screen.findByRole("alert")).textContent).toMatch(/eklenmiş olabilir/);

  send.mockResolvedValueOnce(Response.json(model({ id: "m9" }), { status: 201 }));
  save();
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/modeller/m9"));
  expect(screen.queryByRole("alert")).toBeNull();
});

// Ayar kendiliğinden Belirtilmedi gelseydi gözden kaçar, model firmanın varsayılanıyla düşünürdü.
test("düşünme ayarı seçilmeden model eklenmez, Belirtilmedi de bilerek seçilir", () => {
  fill({ "Düşünme ayarı": "" });
  const select = screen.getByLabelText<HTMLSelectElement>("Düşünme ayarı");
  expect([...select.options].map((option) => option.text)).toEqual([
    "Seç",
    "Belirtilmedi",
    "Düşünmesin",
    "Kısa",
    "Orta",
  ]);
  save();

  expect(errorOf("Düşünme ayarı")).not.toBeNull();
  expect(send).not.toHaveBeenCalled();
});

// Yeni model test durumunda eklenir, yanlış ayar kullanıcıları etkilemez.
test("düşünme ayarı denenmeden eklenir, form sonra denemeyi söyler", async () => {
  send.mockResolvedValue(Response.json(model({ id: "m9" }), { status: 201 }));
  fill();
  fireEvent.change(input("Düşünme ayarı"), { target: { value: "low" } });
  expect(screen.getByText(/açmadan önce.*Dene/)).toBeDefined();
  save();

  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/modeller/m9"));
  expect(send).toHaveBeenCalledTimes(1);
  expect(await send.mock.calls[0]![0].json()).toMatchObject({ reasoning_effort: "low" });
});

const pickImage = () => fireEvent.click(screen.getByRole("radio", { name: "Görsel" }));

const IMAGE = {
  "Sistemdeki sabit adı": "yeni-gorsel",
  "Kullanıcının göreceği ad": "Yeni görsel",
  "Sağlayıcıdaki model adı": "openai/gpt-image-2.6-flare",
  "Okuma ücreti (giriş)": "5",
  "Yazma ücreti (çıkış)": "30",
};

function fillImage(changes: Partial<Record<keyof typeof IMAGE, string>> = {}) {
  render(<AddModel />);
  pickImage();
  for (const [label, value] of Object.entries({ ...IMAGE, ...changes })) {
    fireEvent.change(input(label), { target: { value } });
  }
}

test("form metin modeliyle açılır, görsel seçilince metne özgü alanlar gider", () => {
  render(<AddModel />);
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Metin" }).checked).toBe(true);
  pickImage();

  const sections = screen.getAllByRole("heading", { level: 2 });
  expect(sections.map((heading) => heading.textContent)).toEqual(["Kimlik", "Fiyat"]);
  for (const label of ["Bağlam penceresi (token)", "Düşünme ayarı", "Önbellekten okuma"]) {
    expect(screen.queryByLabelText(label), label).toBeNull();
  }
  expect(screen.queryByRole("checkbox")).toBeNull();
  const providers = [...screen.getByLabelText<HTMLSelectElement>("Sağlayıcı").options];
  expect(providers.map((option) => option.text)).toEqual(["OpenAI"]);
  expect(screen.getByText(/boyut tablosunu doldur/)).toBeDefined();
  expect(screen.getByText(/openai\/gpt-image-2\.6-flare/)).toBeDefined();
});

test("görsel modeli token sınırı ve düşünme ayarı olmadan eklenir", async () => {
  send.mockResolvedValue(Response.json(model({ id: "m9" }), { status: 201 }));
  fillImage();
  expect(screen.getByRole("status").textContent?.replaceAll("\u00a0", " ")).toBe(
    "Okuma ücreti 5,00 $, yazma ücreti 30,00 $ (1 milyon token).",
  );
  save();

  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/modeller/m9"));
  expect(await send.mock.calls[0]![0].json()).toEqual({
    code: "yeni-gorsel",
    display_name: "Yeni görsel",
    provider: "openai",
    gateway: "litellm",
    gateway_model_name: "openai/gpt-image-2.6-flare",
    kind: "image",
    capabilities: [],
    context_window: null,
    max_output_tokens: null,
    reasoning_effort: null,
    price: {
      input_per_mtok: 500_000_000,
      output_per_mtok: 3_000_000_000,
      cache_read_per_mtok: null,
      cache_write_per_mtok: null,
      web_search_per_call: null,
      unit: null,
      unit_price: null,
    },
  });
});

test("boş görsel formunda yalnızca görselin alanları hata verir", () => {
  render(<AddModel />);
  pickImage();
  save();

  for (const label of Object.keys(IMAGE)) expect(errorOf(label), label).not.toBeNull();
  expect(errorOf("Sağlayıcı")).toBeNull();
  expect(send).not.toHaveBeenCalled();
});

test("metne dönünce sağlayıcı yeniden seçilir, yazılan ad ve fiyat durur", () => {
  fillImage();
  fireEvent.click(screen.getByRole("radio", { name: "Metin" }));

  expect(input("Sağlayıcı").value).toBe("");
  expect(input("Sistemdeki sabit adı").value).toBe("yeni-gorsel");
  expect(input("Yazma ücreti (çıkış)").value).toBe("30");
  expect(input("Önbellekten okuma").value).toBe("");
});
