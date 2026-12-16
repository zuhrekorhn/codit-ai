// Düzenleme formunun testleri. Panelin sunucusuna giden istek taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { model } from "@/test/models";

import { EditModel } from "./edit-model";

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
