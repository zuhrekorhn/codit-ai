// Modeli açma ve kapama testleri. Panelin sunucusuna giden istek taklit edilir.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { model } from "@/test/models";

import { ModelScreen } from "./model-screen";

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

// Kapatma düğmesi "⋯" menüsünün içinde durur.
const openMenu = () => fireEvent.keyDown(button("Diğer işlemler"), { key: "Enter" });

function ask(name: string) {
  if (name === "Modeli kapat") {
    button("Diğer işlemler").focus();
    openMenu();
    fireEvent.click(screen.getByRole("menuitem", { name }));
  } else {
    button(name).focus();
    fireEvent.click(button(name));
  }
}

function open(changes: Parameters<typeof model>[0], name: string) {
  render(<ModelScreen model={model(changes)} />);
  ask(name);
}

async function confirm(name: string) {
  fireEvent.click(within(dialog()).getByRole("button", { name }));
  await waitFor(() => expect(send).toHaveBeenCalled());
}

test("açmadan önce fiyat gösterilir ve onay istenir", async () => {
  open({ status: "test" }, "Modeli aç");

  expect(dialog().textContent).toMatch(/"Sahte model" kullanıcılara hemen açılır/);
  expect(dialog().textContent).toMatch(/Okuma ücreti 3,00.*yazma ücreti 15,00/);
  expect(dialog().textContent).toMatch(/Bu sayfada denemedin/);
  expect(send).not.toHaveBeenCalled();

  fireEvent.click(within(dialog()).getByRole("button", { name: "Vazgeç" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(send).not.toHaveBeenCalled();
  await waitFor(() => expect(document.activeElement).toBe(button("Modeli aç")));
});

test("kapatmaktan vazgeçince klavye menü düğmesine döner", async () => {
  open({ status: "test" }, "Modeli kapat");
  expect(dialog().textContent).toMatch(/artık seçilemez/);

  fireEvent.click(within(dialog()).getByRole("button", { name: "Vazgeç" }));
  await waitFor(() => expect(document.activeElement).toBe(button("Diğer işlemler")));
  expect(send).not.toHaveBeenCalled();
});

test("işlem bitince yazı denemenin sonucunun yerini alır, yeni deneme de onu siler", async () => {
  send.mockResolvedValueOnce(
    Response.json({ error: null, answer: "Merhaba", latency_ms: 5, usage: null, cost: 0 }),
  );
  render(<ModelScreen model={model({ status: "test" })} />);
  fireEvent.click(button("Dene"));
  await screen.findByText("Merhaba");

  send.mockResolvedValueOnce(Response.json(model()));
  ask("Modeli aç");
  fireEvent.click(within(dialog()).getByRole("button", { name: "Aç" }));
  await waitFor(() => expect(screen.getByRole("status").textContent).toBe("Model açıldı."));

  send.mockReturnValueOnce(new Promise(() => {}));
  fireEvent.click(button("Dene"));
  expect(screen.getByRole("status").textContent).toMatch(/bekleniyor/);
});

test.each([
  [{ error: null, answer: "Merhaba" }, /Son deneme.*Model cevap verdi/],
  [{ error: null, answer: "" }, /Son deneme.*bağlandı ama metin yazmadı/],
  [{ error: "auth_failed", answer: null }, /Son deneme.*API anahtarını kabul etmedi/],
])("açma penceresi son denemenin sonucunu yazar: %o", async (result, text) => {
  send.mockResolvedValue(Response.json({ ...result, latency_ms: 5, usage: null, cost: 0 }));
  render(<ModelScreen model={model({ status: "inactive" })} />);
  fireEvent.click(button("Dene"));
  await waitFor(() => expect(button("Dene")).toBeDefined());

  fireEvent.click(button("Modeli aç"));
  expect(dialog().textContent).toMatch(text);
});

test("süren deneme 'denemedin' diye yazılmaz", () => {
  send.mockReturnValue(new Promise(() => {}));
  render(<ModelScreen model={model({ status: "test" })} />);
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
  expect(screen.getByRole("status").textContent).toBe(done);
  expect(refresh).toHaveBeenCalledTimes(1);
  // Basılan düğme sayfa yenilenince kaybolur, klavye sonuca geçer.
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("status")));
});

test("açık model yeniden açılamaz, kapalı model yeniden kapatılamaz", () => {
  render(<ModelScreen model={model()} />);
  expect(screen.queryByRole("button", { name: "Modeli aç" })).toBeNull();
  cleanup();
  render(<ModelScreen model={model({ status: "inactive" })} />);
  expect(screen.queryByRole("button", { name: "Diğer işlemler" })).toBeNull();
});

test("kuralda kullanılan modelde kapatma menüsü çıkmaz", () => {
  render(<ModelScreen model={model({ used_in_rules: ["default", "trial"] })} />);

  expect(screen.queryByRole("button", { name: "Diğer işlemler" })).toBeNull();
});

// Sayfa açıldıktan sonra başka bir admin modeli kurala eklemiş olabilir.
test("servis kapatmaya izin vermezse kurallar pencerede yazar", async () => {
  const body = { code: "model_in_use", used_in_rules: ["default"] };
  send.mockResolvedValue(Response.json(body, { status: 409 }));
  open({}, "Modeli kapat");
  await confirm("Kapat");

  const alert = await within(dialog()).findByRole("alert");
  expect(alert.textContent).toMatch(/şu kurallarda kullanılıyor: Otomatik seçim\./);
  expect(refresh).not.toHaveBeenCalled();
});

// Görselin tutarı boyut tablosundan hesaplanır, açık modelde tahmin olamaz.
test("boyut tablosu hazır değilse eksik satırlar pencerede yazar", async () => {
  const rows = [
    { aspect: "landscape", quality: "low" },
    { aspect: "portrait", quality: "medium" },
  ];
  send.mockResolvedValue(
    Response.json({ code: "image_options_incomplete", rows }, { status: 422 }),
  );
  open({ kind: "image", status: "test" }, "Modeli aç");
  await confirm("Aç");

  const alert = await within(dialog()).findByRole("alert");
  expect(alert.textContent).toMatch(
    /Eksik ya da ölçülmemiş satırlar: Yatay, düşük kalite; Dikey, orta kalite\. Önce tabloyu tamamla\./,
  );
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
  ask("Modeli kapat");
  expect(screen.queryByText("Model açıldı.")).toBeNull();
});

// fal henüz bağlı değil, servis onun modelini denemiyor.
test("fal'daki görsel modelinde deneme yoktur, açma penceresi bunu söyler", () => {
  open({ kind: "image", provider: "fal", gateway: "fal", status: "test" }, "Modeli aç");

  expect(dialog().textContent).toMatch(/Bu tür denenemiyor/);
  expect(screen.queryByText("Dene")).toBeNull();
});
