// Model ekleme formunun testleri. Panelin sunucusuna giden istek taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { knownModel, model } from "@/test/models";

import { AddModel } from "./add-model";

const router = vi.hoisted(() => ({ push: vi.fn(), refresh: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const send = vi.fn<(request: Request) => Promise<Response>>();
// İkinci kaynağın cevabı. Ayrı durur, testler böylece send'de yalnızca kaydetme isteğini görür.
const secondPrice = vi.fn<(request: Request) => Promise<Response>>();
const isSecondPrice = (request: Request) => request.url.includes("/second-price?");

beforeEach(() => {
  vi.clearAllMocks();
  send.mockReset();
  secondPrice.mockReset();
  secondPrice.mockImplementation(async () => Response.json({ price: null }));
  vi.stubGlobal("fetch", (request: Request) =>
    isSecondPrice(request) ? secondPrice(request) : send(request),
  );
});
afterEach(cleanup);

const VALID = {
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
  render(<AddModel known={null} connected={null} />);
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
  render(<AddModel known={null} connected={null} />);

  const sections = screen.getAllByRole("heading", { level: 2 });
  expect(sections.map((heading) => heading.textContent)).toEqual([
    "Sağlayıcı ve model",
    "Kullanıcı nasıl görecek",
    "Fiyat",
    "Sınırlar ve yetenekler",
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
    code: "fake-new",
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
  render(<AddModel known={null} connected={null} />);
  save();

  for (const label of Object.keys(VALID)) expect(errorOf(label), label).not.toBeNull();
  expect(errorOf("Önbellekten okuma")).toBeNull();
  expect(document.activeElement).toBe(input("Sağlayıcı"));
  expect(send).not.toHaveBeenCalled();
});

test("adı çakışan modele numaralı bir sabit ad verilir", async () => {
  send
    .mockResolvedValueOnce(problem(409, "model_code_taken"))
    .mockResolvedValueOnce(Response.json(model({ id: "m9" }), { status: 201 }));
  fill();
  save();

  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/modeller/m9"));
  const codes = await Promise.all(send.mock.calls.map(async ([sent]) => (await sent.json()).code));
  expect(codes).toEqual(["fake-new", "fake-new-2"]);
});

test("içinde harf ya da rakam olmayan ad kabul edilmez", () => {
  fill({ "Sağlayıcıdaki model adı": "???" });
  save();

  expect(errorOf("Sağlayıcıdaki model adı")).toMatch(/sağlayıcıdaki gibi yaz/);
  expect(send).not.toHaveBeenCalled();
});

// fal metin modeli sunmuyor. Görseli de görsel başına ücretlendiriyor, form onu eklemiyor.
test("sağlayıcılar arasında fal.ai yoktur", () => {
  render(<AddModel known={null} connected={null} />);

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
  [409, "gateway_model_taken", undefined, "Sağlayıcıdaki model adı", /model listesine bak/],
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
  expect(input("Sağlayıcıdaki model adı").value).toBe("fake-new");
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
  "Kullanıcının göreceği ad": "Yeni görsel",
  "Sağlayıcıdaki model adı": "openai/gpt-image-2.6-flare",
  "Okuma ücreti (giriş)": "5",
  "Yazma ücreti (çıkış)": "30",
};

function fillImage(changes: Partial<Record<keyof typeof IMAGE, string>> = {}) {
  render(<AddModel known={null} connected={null} />);
  pickImage();
  for (const [label, value] of Object.entries({ ...IMAGE, ...changes })) {
    fireEvent.change(input(label), { target: { value } });
  }
}

test("form metin modeliyle açılır, görsel seçilince metne özgü alanlar gider", () => {
  render(<AddModel known={null} connected={null} />);
  expect(screen.getByRole<HTMLInputElement>("radio", { name: "Metin" }).checked).toBe(true);
  pickImage();

  const sections = screen.getAllByRole("heading", { level: 2 });
  expect(sections.map((heading) => heading.textContent)).toEqual([
    "Sağlayıcı ve model",
    "Kullanıcı nasıl görecek",
    "Fiyat",
  ]);
  for (const label of ["Bağlam penceresi (token)", "Düşünme ayarı", "Önbellekten okuma"]) {
    expect(screen.queryByLabelText(label), label).toBeNull();
  }
  expect(screen.queryByRole("checkbox")).toBeNull();
  const providers = [...screen.getByLabelText<HTMLSelectElement>("Sağlayıcı").options];
  expect(providers.map((option) => option.text)).toEqual(["Seç", "OpenAI"]);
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
    code: "gpt-image-2-6-flare",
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
  render(<AddModel known={null} connected={null} />);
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
  expect(input("Kullanıcının göreceği ad").value).toBe("Yeni görsel");
  expect(input("Yazma ücreti (çıkış)").value).toBe("30");
  expect(input("Önbellekten okuma").value).toBe("");
});

const OPUS = knownModel();
const FLARE = knownModel({
  provider: "openai",
  gateway_model_name: "openai/gpt-image-2.6-flare",
  kind: "image",
  capabilities: [],
  max_input_tokens: null,
  max_output_tokens: null,
});

function typeName(name: string, known = [OPUS, FLARE]) {
  render(<AddModel known={known} connected={null} />);
  fireEvent.change(input("Sağlayıcıdaki model adı"), { target: { value: name } });
}
const PRICE_CHECK = "Fiyatı resmi sayfayla karşılaştırdım";

test("bilinen modelin adı yazılınca form dolar, fiyat karşılaştırılmadan kaydedilmez", async () => {
  send.mockResolvedValue(Response.json(model({ id: "m9" }), { status: 201 }));
  typeName("Claude Opus 5.6");

  expect(screen.getByText(/Anthropic metin modeli tanındı/)).toBeDefined();
  expect(screen.getByText(/üst sınırı 1\.000\.000/)).toBeDefined();
  fireEvent.change(input("Düşünme ayarı"), { target: { value: "low" } });
  await screen.findByLabelText(PRICE_CHECK);
  save();
  expect(screen.getByText(/bu kutuyu işaretle/)).toBeDefined();
  expect(document.activeElement).toBe(input(PRICE_CHECK));
  expect(send).not.toHaveBeenCalled();

  fireEvent.click(input(PRICE_CHECK));
  save();
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/modeller/m9"));
  expect(await send.mock.calls[0]![0].json()).toEqual({
    code: "claude-opus-5-6",
    display_name: "Claude Opus 5.6",
    provider: "anthropic",
    gateway: "litellm",
    gateway_model_name: "anthropic/claude-opus-5-6",
    kind: "text",
    capabilities: ["vision", "tools"],
    // Sağlayıcının sınırları değil, bizim kullandığımız değerler yazılır.
    context_window: 280_000,
    max_output_tokens: 16_000,
    reasoning_effort: "low",
    price: {
      input_per_mtok: 400_000_000,
      output_per_mtok: 2_000_000_000,
      cache_read_per_mtok: 20_000_000,
      cache_write_per_mtok: 500_000_000,
      web_search_per_call: null,
      unit: null,
      unit_price: null,
    },
  });
});

const priceAnswer = (changes: object = {}) =>
  secondPrice.mockImplementation(async () =>
    Response.json({ price: { ...OPUS.price, ...changes } }),
  );

test("fiyat iki kaynakta aynıysa kutu çıkmaz ve model kaydedilir", async () => {
  priceAnswer();
  send.mockResolvedValue(Response.json(model({ id: "m9" }), { status: 201 }));
  typeName("claude-opus-5-6");
  fireEvent.change(input("Düşünme ayarı"), { target: { value: "low" } });
  save();
  // Karşılaştırma bitmeden kaydedilmez.
  expect(screen.getByText(/Birkaç saniye sonra yeniden kaydet/)).toBeDefined();

  expect(await screen.findByText(/Fiyat iki kaynakta aynı/)).toBeDefined();
  const { searchParams } = new URL(secondPrice.mock.calls[0]![0].url);
  expect(Object.fromEntries(searchParams)).toEqual({
    gateway_model_name: "anthropic/claude-opus-5-6",
    kind: "text",
  });
  expect(screen.queryByLabelText(PRICE_CHECK)).toBeNull();
  save();
  await waitFor(() => expect(router.push).toHaveBeenCalledWith("/modeller/m9"));
});

test("fiyat elle değiştirilince kutu çıkar, eski haline dönünce kalkar", async () => {
  priceAnswer();
  typeName("claude-opus-5-6");
  await screen.findByText(/Fiyat iki kaynakta aynı/);

  fireEvent.change(input("Okuma ücreti (giriş)"), { target: { value: "5" } });
  expect(input(PRICE_CHECK)).toBeDefined();
  expect(screen.getByText(/Fiyatı değiştirdin/)).toBeDefined();
  fireEvent.change(input("Okuma ücreti (giriş)"), { target: { value: "4,00" } });
  expect(screen.queryByLabelText(PRICE_CHECK)).toBeNull();
});

test("kaynaklar farklıysa yalnızca farklı ücretler yan yana görünür", async () => {
  priceAnswer({ input_per_mtok: 500_000_000, cache_write_per_mtok: null });
  typeName("claude-opus-5-6");

  expect(await screen.findByLabelText(PRICE_CHECK)).toBeDefined();
  const rows = within(screen.getByRole("table")).getAllByRole("row").slice(1);
  expect(rows.map((row) => row.textContent!.replaceAll("\u00a0", " "))).toEqual([
    "Okuma ücreti (giriş)4,00 $5,00 $",
    "Önbelleğe yazma5,00 $yok",
  ]);
});

test("ikinci kaynakta fiyat yoksa ya da kaynağa ulaşılamazsa kutu nedeniyle çıkar", async () => {
  typeName("claude-opus-5-6");
  expect(await screen.findByText(/ikinci kaynakta \(OpenRouter\) yok/)).toBeDefined();
  expect(input(PRICE_CHECK)).toBeDefined();
  cleanup();

  secondPrice.mockImplementation(async () => problem(503, "service_unavailable"));
  typeName("claude-opus-5-6");
  expect(await screen.findByText(/OpenRouter\) şu an ulaşılamıyor/)).toBeDefined();
  expect(input(PRICE_CHECK)).toBeDefined();
});

test("alandan çıkınca adın tamamı yazar, ad değişince önceki modelin fiyatı kalmaz", () => {
  typeName("claude-opus-5-6");
  const name = input("Sağlayıcıdaki model adı");
  fireEvent.blur(name);
  expect(name.value).toBe("anthropic/claude-opus-5-6");
  expect(input("Okuma ücreti (giriş)").value).toBe("4,00");

  fireEvent.change(name, { target: { value: "anthropic/claude-opus-5-6-x" } });
  expect(input("Okuma ücreti (giriş)").value).toBe("");
  expect(screen.queryByLabelText(PRICE_CHECK)).toBeNull();
});

test("görsel modelinin adı yazılınca tür kendiliğinden görsel olur", () => {
  typeName("gpt-image-2.6-flare");

  expect(screen.getByText(/OpenAI görsel modeli tanındı.*boyut tablosunu doldur/)).toBeDefined();
  expect(screen.queryByRole("radio")).toBeNull();
  expect(screen.queryByLabelText("Bağlam penceresi (token)")).toBeNull();
  expect(input("Kullanıcının göreceği ad").value).toBe("GPT Image 2.6 Flare");
  expect(input("Sağlayıcı").value).toBe("openai");
});

test("katalogdaki modelin adı yazılınca uyarı ve bağlantı çıkar", () => {
  typeName("claude-opus-5-6", [knownModel({ catalog_model_id: "m1" })]);

  expect(screen.getByText(/katalogda zaten var/)).toBeDefined();
  const link = screen.getByRole("link", { name: "Modelin sayfasını aç" });
  expect(link.getAttribute("href")).toBe("/modeller/m1");
});

test("çalıştırılamayan modelin bilgileri doldurulmaz", () => {
  typeName("claude-opus-5-6", [knownModel({ is_supported: false })]);

  expect(screen.getByText(/henüz çalıştıramıyor/)).toBeDefined();
  expect(input("Okuma ücreti (giriş)").value).toBe("");
});

test("erişemediğimiz, indirimi ve fiyat değişikliği olan model bunları yazar", () => {
  const changes = { price_changes_at: "2027-01-01T08:00:00Z", has_off_peak_price: true };
  typeName("claude-opus-5-6", [knownModel({ is_available: false, ...changes })]);

  const note = screen.getAllByRole("status")[0]!.textContent;
  expect(note).toMatch(/hesabımızın bu modele erişimi yok/);
  expect(note).toMatch(/1 Ocak 2027 tarihinde değiştirecek/);
  expect(note).toMatch(/tam fiyat yazıldı/);
});

test("sağlayıcının sayfasından gelince yalnızca onun modelleri önerilir", () => {
  render(<AddModel known={[OPUS, FLARE]} connected={null} provider="anthropic" />);
  fireEvent.click(input("Sağlayıcıdaki model adı"));

  const options = within(screen.getByRole("listbox")).getAllByRole("option");
  expect(options).toHaveLength(1);
  expect(options[0]!.textContent).toContain("anthropic/claude-opus-5-6");
  expect(input("Sağlayıcı").value).toBe("anthropic");
  expect(screen.getByRole("link", { name: "Vazgeç" }).getAttribute("href")).toBe(
    "/saglayicilar/anthropic",
  );
});

const HAIKU = knownModel({ gateway_model_name: "anthropic/claude-haiku-5-5" });
const NAMES = ["anthropic/claude-opus-5-6", "anthropic/claude-haiku-5-5"];
const names = () =>
  screen.getAllByRole("option", { name: /claude/ }).map((option) => option.textContent);

test("alan doluyken açılan listede bütün modeller var, seçili olan işaretli", () => {
  typeName("anthropic/claude-opus-5-6", [OPUS, HAIKU]);
  expect(names()).toHaveLength(1);
  const name = input("Sağlayıcıdaki model adı");
  fireEvent.blur(name);
  expect(screen.queryByRole("option", { name: /claude/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Model listesini aç" }));

  expect(names()).toHaveLength(NAMES.length);
  const chosen = screen.getByRole("option", { name: /claude/, selected: true });
  expect(chosen.textContent).toContain(NAMES[0]);
});

test("metin modelleri ve yeni sürümler listenin başında durur", () => {
  const model = (version: string) =>
    knownModel({ provider: "openai", gateway_model_name: `openai/gpt-${version}` });
  render(
    <AddModel known={[FLARE, model("4.1"), model("6.2-sol"), model("10")]} connected={null} />,
  );
  fireEvent.click(input("Sağlayıcıdaki model adı"));

  const options = within(screen.getByRole("listbox")).getAllByRole("option");
  expect(options.map((option) => option.textContent!.slice(0, 12))).toEqual([
    "openai/gpt-1",
    "openai/gpt-6",
    "openai/gpt-4",
    "openai/gpt-i",
  ]);
});

test("listeden klavyeyle seçilir, Enter formu göndermez", () => {
  render(<AddModel known={[OPUS, HAIKU]} connected={null} />);
  const name = input("Sağlayıcıdaki model adı");
  for (const key of ["ArrowDown", "ArrowDown", "ArrowDown", "Enter"]) {
    fireEvent.keyDown(name, { key });
  }

  expect(name.value).toBe(NAMES[1]);
  expect(input("Sağlayıcı").value).toBe("anthropic");
  expect(name.getAttribute("aria-expanded")).toBe("false");
});

test("sağlayıcı değişince öteki sağlayıcının modeli yazılı kalmaz", () => {
  typeName("claude-opus-5-6");
  fireEvent.change(input("Sağlayıcı"), { target: { value: "openai" } });

  expect(input("Sağlayıcıdaki model adı").value).toBe("");
  expect(input("Sağlayıcı").value).toBe("openai");
  expect(input("Okuma ücreti (giriş)").value).toBe("");
});

test("kapanmış model listede yoktur, adı yazılınca kapandığı ve yerine geçen yazar", () => {
  const closed = knownModel({ closes_at: "2026-07-23", successor: NAMES[1] });
  render(<AddModel known={[closed, HAIKU]} connected={null} />);
  fireEvent.click(input("Sağlayıcıdaki model adı"));
  expect(names()).toHaveLength(1);

  fireEvent.change(input("Sağlayıcıdaki model adı"), { target: { value: "claude-opus-5-6" } });
  expect(screen.getByText(/23 Temmuz 2026 tarihinde kapattı.*claude-haiku-5-5/)).toBeDefined();
  expect(input("Okuma ücreti (giriş)").value).toBe("");
});

test("kapanacağı duyurulan model dolar ve tarihi yazar", () => {
  typeName("claude-opus-5-6", [knownModel({ closes_at: "2099-01-22" })]);

  expect(screen.getByText(/22 Ocak 2099 tarihinde kapatacak/)).toBeDefined();
  expect(input("Okuma ücreti (giriş)").value).toBe("4,00");
});

test("bağlı sağlayıcının erişemediğimiz modeli kendi başlığının altında, sonda durur", () => {
  render(<AddModel known={[{ ...OPUS, is_available: false }, HAIKU]} connected={null} />);
  fireEvent.click(input("Sağlayıcıdaki model adı"));

  expect(names()[0]).toContain(NAMES[1]);
  expect(names()[1]).toContain(NAMES[0]);
  const closed = screen.getByRole("group", { name: "Hesabımıza açık olmayanlar" });
  expect(within(closed).getAllByRole("option")).toHaveLength(1);
  expect(screen.getByRole("group", { name: "Kullanabileceklerin" })).toBeDefined();
  fireEvent.click(screen.getByRole("option", { name: /claude-opus/ }));
  expect(screen.getByText(/hesabımızın bu modele erişimi yok/)).toBeDefined();
});

test("modelin tarihli kopyası listede çıkmaz, tarihsiz adı yoksa çıkar", () => {
  const openai = (name: string, changes = {}) =>
    knownModel({ provider: "openai", gateway_model_name: `openai/${name}`, ...changes });
  const known = [
    openai("gpt-4o"),
    openai("gpt-4o-2024-08-06"),
    openai("gpt-4-0613"),
    // Tarihsiz adı kapanmış.
    openai("gpt-5", { closes_at: "2026-01-01" }),
    openai("gpt-5-2025-08-07"),
    // Hesabımız yalnızca tarihlisini açıyor.
    openai("o3", { is_available: false }),
    openai("o3-2025-04-16"),
    // Tarihsiz adı zaten katalogda.
    openai("o4-mini", { catalog_model_id: "m1" }),
    openai("o4-mini-2025-04-16"),
  ];
  render(<AddModel known={known} connected={null} />);
  fireEvent.click(input("Sağlayıcıdaki model adı"));

  const rows = within(screen.getByRole("listbox")).getAllByRole("option");
  const shown = rows.map((row) => row.querySelector("span > span"));
  expect(shown.map((name) => name?.textContent).sort()).toEqual([
    "openai/gpt-4-0613",
    "openai/gpt-4o",
    "openai/gpt-5-2025-08-07",
    "openai/o3",
    "openai/o3-2025-04-16",
  ]);
});

test("yakında kapanacak modelin satırında tarihi yazar", () => {
  const inDays = (days: number) =>
    new Date(Date.now() + days * 86_400_000).toISOString().slice(0, 10);
  const known = [
    { ...OPUS, closes_at: inDays(30) },
    { ...HAIKU, closes_at: inDays(200) },
  ];
  render(<AddModel known={known} connected={null} />);
  fireEvent.click(input("Sağlayıcıdaki model adı"));

  const closing = names().filter((text) => text?.includes("kapanıyor"));
  expect(closing).toHaveLength(1);
  expect(closing[0]).toContain(NAMES[0]);
});

test("yalnızca anahtarı girilmiş sağlayıcılar seçilir ve modelleri önerilir", () => {
  render(<AddModel known={[OPUS, FLARE]} connected={["openai"]} provider="anthropic" />);

  const select = screen.getByLabelText<HTMLSelectElement>("Sağlayıcı");
  expect([...select.options].map((option) => [option.text, option.disabled])).toEqual([
    ["Seç", true],
    ["OpenAI", false],
  ]);
  expect(select.value).toBe("");
  expect(screen.getByRole("link", { name: "Sağlayıcı ekle" }).getAttribute("href")).toBe(
    "/saglayicilar",
  );
  fireEvent.click(input("Sağlayıcıdaki model adı"));
  expect(within(screen.getByRole("listbox")).getAllByRole("option")).toHaveLength(1);
});

test("bağlı olmayan sağlayıcının modeli yazılınca form dolmaz, nedeni yazar", () => {
  render(<AddModel known={[OPUS]} connected={["openai"]} />);
  fireEvent.change(input("Sağlayıcıdaki model adı"), { target: { value: "claude-opus-5-6" } });

  expect(screen.getByText(/Anthropic henüz bağlı değil/)).toBeDefined();
  expect(input("Okuma ücreti (giriş)").value).toBe("");
});

test("hiç bağlı sağlayıcı yoksa önce anahtar istenir", () => {
  render(<AddModel known={[OPUS]} connected={[]} />);

  expect(screen.getByText(/önce bir sağlayıcının anahtarını gir/)).toBeDefined();
});

test("tanınan modelde yalnızca kabul ettiği düşünme ayarları görünür", () => {
  const efforts = () =>
    [...screen.getByLabelText<HTMLSelectElement>("Düşünme ayarı").options].map(({ text }) => text);
  typeName("claude-opus-5-6", [knownModel({ reasoning_efforts: ["low", "medium"] })]);
  expect(efforts()).toEqual(["Seç", "Belirtilmedi", "Kısa", "Orta"]);
  cleanup();

  // Seçecek bir şey yoksa Belirtilmedi seçili gelir.
  typeName("claude-opus-5-6", [knownModel({ reasoning_efforts: [] })]);
  expect(efforts()).toEqual(["Belirtilmedi"]);
  expect(screen.getByText(/düşünme ayarlarını kabul etmiyor/)).toBeDefined();
});
