// Boyut tablosu formunun testleri. Panelin sunucusuna giden istek taklit edilir.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { IMAGE_OPTIONS, imageModel } from "@/test/models";

import { EditImageOptions } from "./edit-image-options";

const router = vi.hoisted(() => ({ push: vi.fn(), refresh: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const send = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  vi.clearAllMocks();
  send.mockReset();
  vi.stubGlobal("fetch", send);
});
afterEach(cleanup);

const row = (name: string) => within(screen.getByRole("group", { name }));
const save = () => fireEvent.click(screen.getByRole("button", { name: "Tabloyu kaydet" }));
const saved = imageModel({ status: "test", image_options: IMAGE_OPTIONS });

function errorOf(element: HTMLElement) {
  const ids = element.getAttribute("aria-describedby")?.split(" ") ?? [];
  return ids.map((id) => document.getElementById(id)).find((e) => e?.dataset.error)?.textContent;
}

test("kayıtlı tablo doldurulmuş gelir, değişen satırla bütün tablo gönderilir", async () => {
  send.mockResolvedValue(Response.json(saved));
  render(<EditImageOptions model={saved} />);
  const square = row("Kare, orta kalite");
  expect(square.getByLabelText<HTMLInputElement>("Görsel token'ı").value).toBe("1.056");
  fireEvent.change(square.getByLabelText("Görsel token'ı"), { target: { value: "1.449" } });
  fireEvent.click(square.getByRole("checkbox", { name: "Gerçek modelle ölçüldü" }));
  save();

  await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/modeller/${saved.id}`));
  expect(router.refresh).toHaveBeenCalled();
  const request = send.mock.calls[0]![0];
  expect(request.method).toBe("PUT");
  expect(new URL(request.url).pathname).toBe(`/api/v1/admin/models/${saved.id}/image-options`);
  const changed = { ...IMAGE_OPTIONS[1]!, expected_output_tokens: 1449, measured: false };
  expect(await request.json()).toEqual({
    image_options: [IMAGE_OPTIONS[0], changed, ...IMAGE_OPTIONS.slice(2)],
  });
});

test("gpt-image-2.6-flare'nin boş tablosunda #350'nin ölçümü önerilir", () => {
  render(
    <EditImageOptions model={imageModel({ gateway_model_name: "openai/gpt-image-2.6-flare" })} />,
  );

  expect(screen.getByText(/ölçümden \(#350\) geldi/)).toBeDefined();
  const low = row("Yatay, düşük kalite");
  expect(low.getByLabelText<HTMLInputElement>("Genişlik (piksel)").value).toBe("1536");
  expect(low.getByLabelText<HTMLInputElement>("Görsel token'ı").value).toBe("");
  expect(low.getByRole<HTMLInputElement>("checkbox").checked).toBe(false);
  expect(row("Kare, düşük kalite").getByLabelText<HTMLInputElement>("Görsel token'ı").value).toBe(
    "824",
  );
});

test("boş tablo gönderilmez, odak ilk hatalı alana gider", () => {
  render(<EditImageOptions model={imageModel()} />);
  expect(screen.queryByText(/#350/)).toBeNull();
  save();

  const width = row("Kare, düşük kalite").getByLabelText("Genişlik (piksel)");
  expect(errorOf(width)).toMatch(/tam sayı/);
  expect(document.activeElement).toBe(width);
  expect(send).not.toHaveBeenCalled();
});

test("açık modelde ölçülmemiş satır işaretin altında yazar", () => {
  render(<EditImageOptions model={{ ...saved, status: "active" }} />);
  const portrait = row("Dikey, orta kalite");
  fireEvent.click(portrait.getByRole("checkbox"));
  save();

  expect(errorOf(portrait.getByRole("checkbox"))).toMatch(/Önce modeli kapat ya da ölç/);
  expect(send).not.toHaveBeenCalled();
});

const problem = (status: number, body: object) => Response.json(body, { status });

// Model formu açıkken başka bir sekmede açılmış olabilir.
test("servisin ölçülmemiş satır hatası o satırda yazar", async () => {
  send.mockResolvedValue(
    problem(422, {
      code: "image_options_incomplete",
      rows: [{ aspect: "landscape", quality: "low" }],
    }),
  );
  render(<EditImageOptions model={saved} />);
  save();

  const checkbox = row("Yatay, düşük kalite").getByRole("checkbox");
  await waitFor(() => expect(errorOf(checkbox)).toMatch(/Model açık/));
  expect(router.push).not.toHaveBeenCalled();
});

test("servisin alan hatası satırın sırasından bulunur", async () => {
  send.mockResolvedValue(
    problem(422, {
      code: "validation_failed",
      errors: [
        { field: "image_options[3]", code: "invalid" },
        { field: "image_options[4].width", code: "invalid" },
      ],
    }),
  );
  render(<EditImageOptions model={saved} />);
  save();

  const landscape = row("Yatay, orta kalite").getByLabelText("Yükseklik (piksel)");
  await waitFor(() => expect(errorOf(landscape)).toMatch(/kabul etmedi/));
  expect(errorOf(row("Dikey, düşük kalite").getByLabelText("Genişlik (piksel)"))).toMatch(
    /kabul etmedi/,
  );
});

test.each([
  [401, { code: "unauthenticated" }, /Yazdıkların duruyor/],
  [422, { code: "kind_mismatch" }, /panelden yazılmıyor/],
  [502, { code: "service_unavailable" }, /kaydedilmiş olabilir/],
])("%d formun altında yazar", async (status, body, text) => {
  send.mockResolvedValue(problem(status, body));
  render(<EditImageOptions model={saved} />);
  save();

  expect((await screen.findByRole("alert")).textContent).toMatch(text);
});
