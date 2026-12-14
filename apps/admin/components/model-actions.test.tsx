// Modeli açma ve kapama testleri. Panelin sunucusuna giden istek taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { model } from "@/test/models";

import { ModelActions } from "./model-actions";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  send.mockReset();
  refresh.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const button = (name: string) => screen.getByRole("button", { name });
const dialog = () => screen.getByRole("alertdialog");

function open(changes: Parameters<typeof model>[0], name: string) {
  render(<ModelActions model={model(changes)} />);
  button(name).focus();
  fireEvent.click(button(name));
}

async function confirm(name: string) {
  fireEvent.click(within(dialog()).getByRole("button", { name }));
  await waitFor(() => expect(send).toHaveBeenCalled());
}

test("açmadan önce fiyat gösterilir ve onay istenir", () => {
  open({ status: "test" }, "Modeli aç");

  expect(dialog().textContent).toMatch(/"Sahte model" kullanıcılara hemen açılır/);
  expect(dialog().textContent).toMatch(/Giriş 3,00.*çıkış 15,00/);
  expect(dialog().textContent).toMatch(/Bu sayfada denemedin/);
  expect(send).not.toHaveBeenCalled();

  fireEvent.click(within(dialog()).getByRole("button", { name: "Vazgeç" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(send).not.toHaveBeenCalled();
});

test.each([
  [{ error: null, answer: "Merhaba" }, /Son deneme.*Model cevap verdi/],
  [{ error: null, answer: "" }, /Son deneme.*bağlandı ama metin yazmadı/],
  [{ error: "auth_failed", answer: null }, /Son deneme.*API anahtarını kabul etmedi/],
])("açma penceresi son denemenin sonucunu yazar: %o", async (result, text) => {
  send.mockResolvedValue(Response.json({ ...result, latency_ms: 5 }));
  render(<ModelActions model={model({ status: "inactive" })} />);
  fireEvent.click(button("Dene"));
  await waitFor(() => expect(button("Dene")).toBeDefined());

  fireEvent.click(button("Modeli aç"));
  expect(dialog().textContent).toMatch(text);
});

test("süren deneme 'denemedin' diye yazılmaz", () => {
  send.mockReturnValue(new Promise(() => {}));
  render(<ModelActions model={model({ status: "test" })} />);
  fireEvent.click(button("Dene"));
  fireEvent.click(button("Modeli aç"));

  expect(dialog().textContent).toMatch(/Son deneme.*Sürüyor/);
});

test.each([
  ["test", "Modeli aç", "Aç", "activate", "Model açıldı."],
  ["inactive", "Modeli aç", "Aç", "activate", "Model açıldı."],
  ["active", "Modeli kapat", "Kapat", "deactivate", "Model kapatıldı."],
  ["test", "Modeli kapat", "Kapat", "deactivate", "Model kapatıldı."],
] as const)("%s modelde '%s' çalışır", async (status, opener, name, action, done) => {
  send.mockResolvedValue(Response.json(model()));
  open({ status }, opener);
  await confirm(name);

  await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("POST");
  expect(new URL(request.url).pathname).toBe(`/api/v1/admin/models/${model().id}/${action}`);
  expect(screen.getByText(done).getAttribute("role")).toBe("status");
  expect(refresh).toHaveBeenCalledTimes(1);
  // İkinci düğme sayfa yenilenince kaybolabilir, ilk düğme her durumda kalır.
  expect(document.activeElement).toBe(screen.getAllByRole("button", { name: /^Modeli / })[0]);
});

test("açık model yeniden açılamaz, kapalı model yeniden kapatılamaz", () => {
  render(<ModelActions model={model()} />);
  expect(screen.queryByRole("button", { name: "Modeli aç" })).toBeNull();
  cleanup();
  render(<ModelActions model={model({ status: "inactive" })} />);
  expect(screen.queryByRole("button", { name: "Modeli kapat" })).toBeNull();
});

test("kuralda kullanılan modelin kuralları baştan yazılır, kapatma düğmesi çıkmaz", () => {
  render(<ModelActions model={model({ used_in_rules: ["default", "trial"] })} />);

  expect(screen.getByText(/şu kurallarda kullanılıyor: default, trial/)).toBeDefined();
  expect(screen.queryByRole("button", { name: "Modeli kapat" })).toBeNull();
});

// Sayfa açıldıktan sonra başka bir admin modeli kurala eklemiş olabilir.
test("servis kapatmaya izin vermezse kurallar pencerede yazar", async () => {
  const body = { code: "model_in_use", used_in_rules: ["default"] };
  send.mockResolvedValue(Response.json(body, { status: 409 }));
  open({}, "Modeli kapat");
  await confirm("Kapat");

  const alert = await within(dialog()).findByRole("alert");
  expect(alert.textContent).toMatch(/şu kurallarda kullanılıyor: default\./);
  expect(refresh).not.toHaveBeenCalled();
});

test.each([
  [401, /Oturumun bitmiş/],
  [403, /yetkisi yok/],
  [404, /Model bulunamadı/],
  // İşlem yapılmış ama cevabı yolda kaybolmuş olabilir.
  [502, /Sayfayı yenileyip/],
])("istek %d ile dönerse pencere açık kalır ve nedeni yazar", async (status, text) => {
  send.mockResolvedValue(Response.json({ code: "kod" }, { status }));
  open({ status: "test" }, "Modeli aç");
  await confirm("Aç");

  expect((await within(dialog()).findByRole("alert")).textContent).toMatch(text);
  expect(within(dialog()).queryAllByRole("link")).toHaveLength(status === 401 ? 1 : 0);
});

test("bağlantı koparsa sayfa çökmez", async () => {
  send.mockRejectedValue(new TypeError("Failed to fetch"));
  open({ status: "test" }, "Modeli aç");
  await confirm("Aç");

  expect((await within(dialog()).findByRole("alert")).textContent).toMatch(/Sayfayı yenileyip/);
});

test("işlem sürerken ikinci istek gitmez ve pencere kapanmaz", async () => {
  let answer!: (response: Response) => void;
  send.mockReturnValue(new Promise((resolve) => (answer = resolve)));
  open({ status: "test" }, "Modeli aç");
  await confirm("Aç");

  fireEvent.click(within(dialog()).getByRole("button", { name: "Aç" }));
  fireEvent.keyDown(dialog(), { key: "Escape" });

  expect(send).toHaveBeenCalledTimes(1);
  expect(dialog()).toBeDefined();
  await act(async () => answer(Response.json(model())));
  expect(screen.queryByRole("alertdialog")).toBeNull();
});

test("pencere yeniden açılınca önceki sonuç silinir", async () => {
  send.mockResolvedValueOnce(Response.json({}, { status: 404 }));
  open({ status: "test" }, "Modeli aç");
  await confirm("Aç");
  await within(dialog()).findByRole("alert");
  fireEvent.click(within(dialog()).getByRole("button", { name: "Vazgeç" }));

  fireEvent.click(button("Modeli aç"));
  expect(within(dialog()).queryByRole("alert")).toBeNull();

  send.mockResolvedValueOnce(Response.json(model()));
  fireEvent.click(within(dialog()).getByRole("button", { name: "Aç" }));
  await screen.findByText("Model açıldı.");
  fireEvent.click(button("Modeli kapat"));
  expect(screen.queryByText("Model açıldı.")).toBeNull();
});

test("görsel modelinde deneme yoktur, açma penceresi bunu söyler", () => {
  open({ kind: "image", status: "test" }, "Modeli aç");

  expect(dialog().textContent).toMatch(/Bu tür denenemiyor/);
  expect(screen.queryByText("Modeli dene")).toBeNull();
});
