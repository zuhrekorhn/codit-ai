// Düzenleme formunun testleri. Panelin sunucusuna giden istek taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { model, price } from "@/test/models";

import { EditModel } from "./edit-model";
import { ModelScreen } from "./model-screen";

const router = vi.hoisted(() => ({ push: vi.fn(), refresh: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  vi.clearAllMocks();
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const NAME = "Kullanıcının göreceği ad";
const GATEWAY = "Sağlayıcıdaki model adı";
const WINDOW = "Bağlam penceresi (token)";
const OUTPUT = "Cevabın en fazla uzunluğu (token)";

const input = (label: string) => screen.getByLabelText<HTMLInputElement>(label);
const write = (label: string, value: string) =>
  fireEvent.change(input(label), { target: { value } });
const save = () => fireEvent.click(screen.getByRole("button", { name: "Kaydet" }));

// Alanın altında yazan hata, aria-describedby ile alana bağlıdır.
function errorOf(label: string) {
  const ids = input(label).getAttribute("aria-describedby")?.split(" ") ?? [];
  const error = ids.map((id) => document.getElementById(id)).find((e) => e?.dataset.error);
  return error?.textContent ?? null;
}

const problem = (status: number, code: string, errors?: object[]) =>
  Response.json({ code, errors }, { status });

async function sentChanges() {
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1));
  return send.mock.calls[0]![0].json();
}

test("yalnızca değişen alanlar gönderilir ve model sayfasına dönülür", async () => {
  send.mockResolvedValue(Response.json(model()));
  render(<EditModel model={model()} />);
  expect(input(WINDOW).value).toBe("128.000");
  expect(screen.getByRole("heading", { name: "Sınırlar ve yetenekler" })).toBeDefined();
  write(NAME, "  Yeni ad ");
  write(OUTPUT, "8.192");
  save();

  expect(await sentChanges()).toEqual({ display_name: "Yeni ad", max_output_tokens: 8192 });
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PATCH");
  expect(new URL(request.url).pathname).toBe(`/api/v1/admin/models/${model().id}`);
  await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/modeller/${model().id}`));
  // Model sayfası tarayıcıda saklı olabilir, yenilenmezse eski bilgiyi gösterir.
  expect(router.refresh).toHaveBeenCalled();
});

test("hiçbir şey değişmediyse istek gitmez", () => {
  // 128000 ile 128.000 aynı sayı.
  render(<EditModel model={model()} />);
  write(WINDOW, "128000");
  save();

  expect(router.push).toHaveBeenCalledWith(`/modeller/${model().id}`);
  expect(send).not.toHaveBeenCalled();
});

test.each([
  ["openai", null, /önce modelin fiyatına arama ücretini gir/],
  ["deepseek", 1_000_000, /yalnızca OpenAI modellerinde/],
] as const)("%s modelinde arama ücreti %s iken arama açılamaz", (provider, perCall, text) => {
  const current_price = price({ web_search_per_call: perCall });
  render(<EditModel model={model({ provider, current_price })} />);
  fireEvent.click(screen.getByRole("checkbox", { name: "İnternette arama (web_search)" }));
  save();

  expect(screen.getByText(text)).toBeDefined();
  expect(send).not.toHaveBeenCalled();
});

test("arama ücreti girilmiş OpenAI modelinde arama açılır", async () => {
  send.mockResolvedValue(Response.json(model()));
  render(
    <EditModel
      model={model({
        provider: "openai",
        current_price: price({ web_search_per_call: 1_000_000 }),
      })}
    />,
  );
  fireEvent.click(screen.getByRole("checkbox", { name: "İnternette arama (web_search)" }));
  save();

  expect(await sentChanges()).toEqual({ capabilities: ["web_search"] });
});

test("yetenekler seçilir, panelin tanımadığı yetenek kaybolmaz", async () => {
  send.mockResolvedValue(Response.json(model()));
  render(<EditModel model={model({ capabilities: ["tools", "ozel"] })} />);
  expect(screen.getByText(/ozel/)).toBeDefined();
  fireEvent.click(screen.getByRole("checkbox", { name: "Araç kullanma (tools)" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Görsel okuma (vision)" }));
  save();

  expect(await sentChanges()).toEqual({ capabilities: ["vision", "ozel"] });
});

test.each([
  [NAME, " ", "Bu alanı boş bırakma."],
  [GATEWAY, "", "Bu alanı boş bırakma."],
  [WINDOW, "", /Tam sayı yaz/],
  [WINDOW, "0", /Tam sayı yaz/],
  [WINDOW, "12,5", /Tam sayı yaz/],
  // 12.5 bin ayırıcı değildir, 125 diye okunmaz.
  [WINDOW, "12.5", /Tam sayı yaz/],
  [WINDOW, "2147483648", /Tam sayı yaz/],
  [OUTPUT, "128000", /Bağlam penceresinden küçük olmalı/],
])("%s alanına '%s' yazılırsa istek gitmez, odak alana gider", (label, value, text) => {
  render(<EditModel model={model({ status: "test" })} />);
  write(label, value);
  save();

  expect(errorOf(label)).toMatch(text);
  expect(input(label).getAttribute("aria-invalid")).toBe("true");
  expect(document.activeElement).toBe(input(label));
  expect(send).not.toHaveBeenCalled();
  expect(router.push).not.toHaveBeenCalled();
});

test("geçit adı yalnızca test durumunda değişir", async () => {
  send.mockResolvedValue(Response.json(model()));
  render(<EditModel model={model({ status: "active" })} />);
  expect(screen.queryByLabelText(GATEWAY)).toBeNull();
  expect(screen.getByText(/Sağlayıcıdaki model adı artık değişmez/)).toBeDefined();
  cleanup();

  render(<EditModel model={model({ status: "test" })} />);
  write(GATEWAY, "yeni-ad");
  save();
  expect(await sentChanges()).toEqual({ gateway_model_name: "yeni-ad" });
});

test("görsel modelinde token alanları çıkmaz", async () => {
  send.mockResolvedValue(Response.json(model()));
  const image = model({ kind: "image", context_window: null, max_output_tokens: null });
  render(<EditModel model={image} />);
  expect(screen.queryByLabelText(WINDOW)).toBeNull();
  expect(screen.getByRole("heading", { name: "Yetenekler" })).toBeDefined();
  write(NAME, "Yeni");
  save();

  expect(await sentChanges()).toEqual({ display_name: "Yeni" });
});

test.each([
  [409, "gateway_model_taken", undefined, GATEWAY, /başka bir model kullanıyor/],
  [
    422,
    "validation_failed",
    [{ field: "display_name", code: "x" }],
    NAME,
    /Servis bu değeri kabul etmedi/,
  ],
])("servisin %d %s hatası alanın altında yazar", async (status, code, errors, label, text) => {
  send.mockResolvedValue(problem(status, code, errors));
  render(<EditModel model={model({ status: "test" })} />);
  write(NAME, "Yazdığım ad");
  save();

  await waitFor(() => expect(errorOf(label)).toMatch(text));
  await waitFor(() => expect(document.activeElement).toBe(input(label)));
  expect(input(NAME).value).toBe("Yazdığım ad");
});

test.each([
  [401, "unauthenticated", undefined, /Yazdıkların duruyor/],
  [403, "forbidden", undefined, /yetkisi yok/],
  [404, "not_found", undefined, /Model bulunamadı/],
  [422, "field_locked", undefined, /Sayfayı yenile/],
  // Formda olmayan bir alanın hatası da kaybolmaz.
  [422, "validation_failed", [{ field: "baska", code: "x" }], /kabul etmedi/],
  [502, "service_unavailable", undefined, /kaydedilmiş olabilir/],
])("%d %s formun altında yazar, yazılanlar durur", async (status, code, errors, text) => {
  send.mockResolvedValue(problem(status, code, errors));
  render(<EditModel model={model()} />);
  write(NAME, "Yazdığım ad");
  save();

  expect((await screen.findByRole("alert")).textContent).toMatch(text);
  expect(input(NAME).value).toBe("Yazdığım ad");
  expect(router.push).not.toHaveBeenCalled();
  const login = screen.queryByRole("link", { name: "Yeniden giriş yap" });
  // Aynı sekmede açılsaydı yazılanlar silinirdi.
  expect(login?.getAttribute("target")).toBe(status === 401 ? "_blank" : undefined);
});

test("bağlantı koparsa yazılanlar durur", async () => {
  send.mockRejectedValue(new TypeError("Failed to fetch"));
  render(<EditModel model={model()} />);
  write(NAME, "Yazdığım ad");
  save();

  expect((await screen.findByRole("alert")).textContent).toMatch(/kaydedilmiş olabilir/);
  expect(input(NAME).value).toBe("Yazdığım ad");
});

test("kaydederken ikinci istek gitmez", async () => {
  let answer!: (response: Response) => void;
  send.mockReturnValue(new Promise((resolve) => (answer = resolve)));
  render(<EditModel model={model()} />);
  write(NAME, "Yeni");
  const button = screen.getByRole("button", { name: "Kaydet" });
  fireEvent.click(button);
  fireEvent.click(button);

  expect(send).toHaveBeenCalledTimes(1);
  await act(async () => answer(Response.json(model())));
});

test("yalnızca kaldırılan yetenek de değişiklik sayılır, sıra sayılmaz", async () => {
  send.mockResolvedValue(Response.json(model()));
  const mixed = model({ capabilities: ["ozel", "tools", "vision"] });
  render(<EditModel model={mixed} />);
  save();
  expect(send).not.toHaveBeenCalled();
  cleanup();

  render(<EditModel model={mixed} />);
  fireEvent.click(screen.getByRole("checkbox", { name: "Araç kullanma (tools)" }));
  save();
  expect(await sentChanges()).toEqual({ capabilities: ["vision", "ozel"] });
});

const EFFORT = "Düşünme ayarı";
const answered = (body: object = {}) =>
  Response.json({
    error: null,
    answer: "Merhaba!",
    latency_ms: 900,
    usage: {
      input_tokens: 20,
      output_tokens: 50,
      reasoning_tokens: 40,
      counted_by_gateway: false,
      estimated_from_catalog: false,
      web_search_calls: 0,
    },
    cost: 81_000,
    image: null,
    ...body,
  });
// Giden isteklerin sırası: "POST …/try" denemedir, "PATCH …" kaydetmedir.
const sent = () =>
  send.mock.calls.map(([request]) => `${request.method} ${request.url.split("/admin/models/")[1]}`);
const TRY = `POST ${model().id}/try`;
const SAVE = `PATCH ${model().id}`;

test("düşünme ayarının seçenekleri ve boş bırakmanın anlamı yazar", () => {
  render(<EditModel model={model({ reasoning_effort: "low" })} />);

  const select = screen.getByLabelText<HTMLSelectElement>(EFFORT);
  expect([...select.options].map((option) => option.text)).toEqual([
    "Belirtilmedi",
    "Düşünmesin",
    "Kısa",
    "Orta",
  ]);
  expect(select.value).toBe("low");
  const hint = document.getElementById(select.getAttribute("aria-describedby")!)!.textContent;
  expect(hint).toMatch(/firmanın varsayılanı/);
  expect(hint).not.toMatch(/LiteLLM/);
  expect(hint).toMatch(/ücretlidir/);
});

test.each([
  [null, "none", "none"],
  ["low", "medium", "medium"],
  ["low", "", null],
] as const)(
  "ayar %s iken '%s' seçilirse önce denenir, sonra kaydedilir",
  async (from, to, value) => {
    send.mockResolvedValueOnce(answered()).mockResolvedValueOnce(Response.json(model()));
    render(<EditModel model={model({ reasoning_effort: from })} />);
    write(EFFORT, to);
    save();

    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/modeller/${model().id}`));
    expect(sent()).toEqual([TRY, SAVE]);
    expect(await send.mock.calls[0]![0].json()).toEqual({ reasoning_effort: value });
    expect(await send.mock.calls[1]![0].json()).toEqual({ reasoning_effort: value });
  },
);

test("model ayarı reddederse hiçbir değişiklik kaydedilmez, nedeni alanında yazar", async () => {
  send.mockResolvedValue(answered({ error: "rejected", answer: null }));
  render(<EditModel model={model()} />);
  write(NAME, "Yazdığım ad");
  write(EFFORT, "none");
  save();

  await waitFor(() => expect(errorOf(EFFORT)).toMatch(/kabul etmedi.*kaydedilmedi/));
  expect(sent()).toEqual([TRY]);
  expect(input(EFFORT).value).toBe("none");
  expect(input(NAME).value).toBe("Yazdığım ad");
  expect(router.push).not.toHaveBeenCalled();
});

test.each([
  ["zaman aşımı", () => answered({ error: "timeout", answer: null }), /zamanında cevap vermedi/],
  ["boş cevap", () => answered({ answer: " " }), /metin yazmadı/],
  ["LiteLLM kapalı", () => problem(503, "service_unavailable"), /LiteLLM'e ulaşılamıyor/],
  ["oturum bitmiş", () => problem(401, "unauthenticated"), /Oturumun bitmiş/],
  ["bağlantı koptu", () => Promise.reject(new TypeError("Failed to fetch")), /gitmiş olabilir/],
])("deneme sonuç vermezse kaydedilmez: %s", async (_, answer, text) => {
  send.mockImplementation(async () => answer());
  render(<EditModel model={model()} />);
  write(EFFORT, "medium");
  save();

  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toMatch(/Değişiklikler kaydedilmedi/);
  expect(alert.textContent).toMatch(text);
  expect(sent()).toEqual([TRY]);
  expect(router.push).not.toHaveBeenCalled();
});

// Her deneme ücretlidir. Deneme başarılı olup kaydetme başarısız olduysa yalnızca kaydetme tekrarlanır.
test("cevap alınan ayar ikinci kez denenmez, başka ayar denenir", async () => {
  send
    .mockResolvedValueOnce(answered())
    .mockResolvedValueOnce(problem(502, "service_unavailable"))
    .mockResolvedValueOnce(problem(502, "service_unavailable"))
    .mockResolvedValueOnce(answered())
    .mockResolvedValueOnce(Response.json(model()));
  render(<EditModel model={model()} />);
  write(EFFORT, "low");
  save();
  await screen.findByRole("alert");
  save();
  await waitFor(() => expect(sent()).toEqual([TRY, SAVE, SAVE]));
  await screen.findByRole("alert");
  write(EFFORT, "medium");
  save();

  await waitFor(() => expect(router.push).toHaveBeenCalled());
  expect(sent()).toEqual([TRY, SAVE, SAVE, TRY, SAVE]);
});

test("kaydederken yapılan denemenin tutarı model sayfasında bir kez görünür", async () => {
  send.mockResolvedValueOnce(answered()).mockResolvedValueOnce(Response.json(model()));
  render(<EditModel model={model()} />);
  write(EFFORT, "low");
  save();
  await waitFor(() => expect(router.push).toHaveBeenCalled());
  cleanup();

  render(<ModelScreen model={model()} />);
  expect(screen.getByRole("status").textContent).toMatch(/0,00081\s\$ tuttu/);
  cleanup();
  render(<ModelScreen model={model()} />);
  expect(screen.getByRole("status").textContent).toBe("");
});

test.each([
  ["deneme boş döndü", [() => answered({ answer: " " })], /metin yazmadı.*0,00081/],
  [
    "deneme hata verdi",
    [() => answered({ error: "timeout", answer: null, usage: null, cost: null })],
    /tutarı bilinmiyor/,
  ],
  ["kaydetme başarısız", [answered, () => problem(502, "service_unavailable")], /0,00081/],
])("kaydedilemeyen değişiklikte denemenin tutarı yazar: %s", async (_, answers, text) => {
  for (const answer of answers) send.mockImplementationOnce(async () => answer());
  render(<EditModel model={model()} />);
  write(EFFORT, "low");
  save();

  expect((await screen.findByRole("alert")).textContent).toMatch(text);
});

// "Dene" modelin kayıtlı adını kullanır, yazılan yeni adı deneyemez.
test("geçit adı da değiştiyse önce onun kaydedilmesi istenir", () => {
  render(<EditModel model={model({ status: "test" })} />);
  write(GATEWAY, "yeni-ad");
  write(EFFORT, "low");
  save();

  expect(errorOf(EFFORT)).toMatch(/Önce .*kaydet/);
  expect(send).not.toHaveBeenCalled();
});

test("deneme sürerken düğme denendiğini söyler, ikinci istek gitmez", async () => {
  let answer!: (response: Response) => void;
  send.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));
  send.mockResolvedValueOnce(Response.json(model()));
  render(<EditModel model={model()} />);
  write(EFFORT, "low");
  save();
  fireEvent.click(await screen.findByRole("button", { name: "Model deneniyor…" }));
  expect(send).toHaveBeenCalledTimes(1);

  await act(async () => answer(answered()));
  await waitFor(() => expect(sent()).toEqual([TRY, SAVE]));
});

test("görsel modelinde düşünme ayarı çıkmaz", () => {
  render(
    <EditModel model={model({ kind: "image", context_window: null, max_output_tokens: null })} />,
  );
  expect(screen.queryByLabelText(EFFORT)).toBeNull();
});
